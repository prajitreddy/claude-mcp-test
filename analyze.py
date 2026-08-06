"""Consolidate the three household HDFC accounts into an external-only view.

Reuses the parsing/validation/classification/consolidation pipeline from
prajitreddy/test-repo @ claude/financial-statement-analysis-85bnxl (hdfc/). Clone it:

    GIT_LFS_SKIP_SMUDGE=1 git clone --depth 1 \
      --branch claude/financial-statement-analysis-85bnxl \
      https://github.com/prajitreddy/test-repo /workspace/prajitreddy/test-repo

Then, with statement PDFs on disk (folder name -> password):

    .venv/bin/python analyze.py \
      --pdfs "prashanthi=/path/hdfc statements:53218351" \
      --pdfs "prajit=/path/prajit hdfc statements:47320611" \
      --out out/

Emits out/ledger.csv (every transaction, internal flag included) and out/analysis.json
(external totals, counterparty rollups, monthly trends, recurrence, loan-EMI trace).

The six validation checks are hard gates: a statement that fails any of them aborts the
run rather than silently reporting wrong totals.
"""
import argparse, csv, hashlib, json, os, re, sys
from collections import defaultdict
from datetime import datetime
from statistics import median

# Business loan named in the brief: disbursed into Prashanthi's account, no repayments
# visible there. We trace it across every account in the group.
LOAN_OF_INTEREST = '109BL38024982'


def load_pipeline(hdfc_path):
    root = os.path.dirname(os.path.abspath(hdfc_path.rstrip('/')))
    if root not in sys.path:
        sys.path.insert(0, root)
    from hdfc.extract import pdf_text, statement_sort_key
    from hdfc.parse import parse_text, validate
    from hdfc.classify import classify
    from hdfc.consolidate import mark_internal, consolidated_totals
    return pdf_text, statement_sort_key, parse_text, validate, classify, mark_internal, consolidated_totals


def dedupe_pdfs(directory):
    """-> sorted [path]. Drive folders carry byte-identical "(1)" copies; hash them out."""
    by_hash, dupes = {}, []
    for name in sorted(os.listdir(directory)):
        if not name.lower().endswith('.pdf'):
            continue
        path = os.path.join(directory, name)
        h = hashlib.sha256(open(path, 'rb').read()).hexdigest()
        if h in by_hash:
            dupes.append((name, os.path.basename(by_hash[h])))
        else:
            by_hash[h] = path
    return sorted(by_hash.values()), dupes


def parse_account_group(spec):
    """'label=/path/to/dir:password' -> (label, dir, password)"""
    label, rest = spec.split('=', 1)
    directory, password = rest.rsplit(':', 1)
    return label.strip(), os.path.expanduser(directory.strip()), password.strip()


def load_statements(label, directory, password, pipe, report):
    """Parse every PDF in a folder, split by account number, validate each account chain.

    Returns {account_number: [txn, ...]}. A folder may hold more than one account
    (the 'prajit' folder holds two), so statements are bucketed by the account number
    parsed out of the statement itself rather than trusted from the filename.
    """
    pdf_text, sort_key, parse_text, validate, *_ = pipe
    paths, dupes = dedupe_pdfs(directory)
    for name, original in dupes:
        report.append(('duplicate-skipped', label, name, 'identical bytes to %s' % original))

    parsed = []
    for path in sorted(paths, key=sort_key):
        txns, summ, acct = parse_text(pdf_text(path, password))
        if not acct:
            raise SystemExit('no account number parsed from %s' % path)
        if summ is None:
            raise SystemExit('no summary block parsed from %s' % path)
        parsed.append({'path': path, 'name': os.path.basename(path),
                       'txns': txns, 'summ': summ, 'acct': acct})

    by_acct = defaultdict(list)
    for st in parsed:
        by_acct[st['acct']].append(st)

    ledgers = {}
    for acct, statements in by_acct.items():
        # order by opening balance chain, not filename: Drive's "(N)" suffixes do not
        # track statement period, so the filename sort alone can interleave accounts.
        statements.sort(key=lambda s: sort_key(s['name']))
        prev_close, rows = None, []
        for st in statements:
            checks = validate(st['txns'], st['summ'], prev_close)
            failed = [k for k, v in checks.items() if not v]
            if failed:
                raise SystemExit(
                    'validation failed for %s (account %s): %s\n'
                    '  parsed %d txns, declared debit %.2f credit %.2f closing %.2f' % (
                        st['name'], acct, ', '.join(failed), len(st['txns']),
                        st['summ']['debit'], st['summ']['credit'], st['summ']['closing']))
            report.append(('validated', label, st['name'],
                           'account %s, %d txns, all six checks pass' % (acct, len(st['txns']))))
            prev_close = st['summ']['closing']
            for t in st['txns']:
                t['account'] = acct
                t['owner'] = label
                t['source'] = st['name']
            rows += st['txns']
        ledgers[acct] = rows
    return ledgers


def add_datetimes(rows):
    for t in rows:
        t['dt'] = datetime.strptime(t['date'], '%d/%m/%Y')


def recurrence(dates, amounts):
    """Label a counterparty's cadence from its date spacing and amount stability."""
    if len(dates) < 3:
        return 'one-off' if len(dates) == 1 else 'occasional'
    ordered = sorted(dates)
    gaps = [(b - a).days for a, b in zip(ordered, ordered[1:])]
    gap = median(gaps)
    steady = len({round(a, 0) for a in amounts}) == 1
    if 26 <= gap <= 35:
        return 'monthly (fixed amount)' if steady else 'monthly'
    if 12 <= gap <= 18:
        return 'fortnightly'
    if 5 <= gap <= 9:
        return 'weekly'
    if 84 <= gap <= 100:
        return 'quarterly'
    if gap < 5:
        return 'frequent/irregular'
    return 'irregular'


def analyse(ledgers, accounts, pipe, report):
    _, _, _, _, classify, mark_internal, consolidated_totals = pipe

    all_rows = [t for rows in ledgers.values() for t in rows]
    add_datetimes(all_rows)
    classify(all_rows)
    stats = mark_internal(ledgers, accounts)
    totals = consolidated_totals(ledgers)

    external = [t for t in all_rows if not t.get('internal')]
    internal = [t for t in all_rows if t.get('internal')]

    # counterparty rollup, external only
    agg = defaultdict(lambda: {'label': '', 'entity': None, 'domains': set(), 'channels': set(),
                               'in': 0.0, 'out': 0.0, 'n_in': 0, 'n_out': 0,
                               'dates': [], 'amounts': [], 'accounts': set()})
    for t in external:
        a = agg[t['cp_key']]
        if len(t['counterparty']) > len(a['label']):
            a['label'] = t['counterparty']
        a['entity'] = t.get('entity') or a['entity']
        a['domains'].add(t['domain'])
        a['channels'].add(t['channel'])
        a['accounts'].add(t['account'])
        a['dates'].append(t['dt'])
        a['amounts'].append(t['deposit'] or t['withdrawal'])
        if t['deposit'] > 0:
            a['in'] += t['deposit']; a['n_in'] += 1
        if t['withdrawal'] > 0:
            a['out'] += t['withdrawal']; a['n_out'] += 1

    counterparties = []
    for key, a in agg.items():
        counterparties.append({
            'key': key, 'label': a['label'], 'entity': a['entity'],
            'domains': sorted(a['domains']), 'channels': sorted(a['channels']),
            'accounts': sorted(a['accounts']),
            'in': round(a['in'], 2), 'out': round(a['out'], 2),
            'net': round(a['in'] - a['out'], 2),
            'n_in': a['n_in'], 'n_out': a['n_out'],
            'first': min(a['dates']).strftime('%d/%m/%Y'),
            'last': max(a['dates']).strftime('%d/%m/%Y'),
            'months_active': len({d.strftime('%Y-%m') for d in a['dates']}),
            'recurrence': recurrence(a['dates'], a['amounts']),
        })
    counterparties.sort(key=lambda c: c['in'] + c['out'], reverse=True)

    # monthly external trend
    monthly = defaultdict(lambda: {'in': 0.0, 'out': 0.0, 'n': 0})
    for t in external:
        m = monthly[t['dt'].strftime('%Y-%m')]
        m['in'] += t['deposit']; m['out'] += t['withdrawal']; m['n'] += 1
    trend = [{'month': k, 'in': round(v['in'], 2), 'out': round(v['out'], 2),
              'net': round(v['in'] - v['out'], 2), 'n': v['n']}
             for k, v in sorted(monthly.items())]

    # individual vs business split
    split = defaultdict(lambda: {'in': 0.0, 'out': 0.0, 'n': 0})
    for t in external:
        s = split[t.get('entity') or 'unknown']
        s['in'] += t['deposit']; s['out'] += t['withdrawal']; s['n'] += 1

    # per-account context (gross, before netting)
    per_account = {}
    for acct, rows in ledgers.items():
        per_account[acct] = {
            'owner': rows[0]['owner'] if rows else None,
            'transactions': len(rows),
            'gross_in': round(sum(t['deposit'] for t in rows), 2),
            'gross_out': round(sum(t['withdrawal'] for t in rows), 2),
            'closing_balance': rows[-1]['balance'] if rows else None,
            'internal_txns': sum(1 for t in rows if t.get('internal')),
            'first': min(t['dt'] for t in rows).strftime('%d/%m/%Y') if rows else None,
            'last': max(t['dt'] for t in rows).strftime('%d/%m/%Y') if rows else None,
        }

    loan = trace_loan(all_rows)
    return {
        'accounts': per_account,
        'consolidated': {k: round(v, 2) for k, v in totals.items()},
        'internal_detector_stats': stats,
        'internal_transfer_count': len(internal),
        'external_transaction_count': len(external),
        'entity_split': {k: {'in': round(v['in'], 2), 'out': round(v['out'], 2), 'n': v['n']}
                         for k, v in split.items()},
        'monthly_trend': trend,
        'counterparties': counterparties,
        'loan_trace': loan,
        'notes': [dict(zip(('kind', 'scope', 'item', 'detail'), r)) for r in report],
    }, all_rows


def trace_loan(rows):
    """Answer the open question: does 109BL38024982 repay through any group account?

    Matches the loan number in any spacing/masking form, plus generic EMI-rail debits,
    so an EMI that names the loan only by a fragment is still surfaced for review.
    """
    tail = LOAN_OF_INTEREST[-6:]
    exact, fragment, emi_like = [], [], []
    for t in rows:
        squashed = re.sub(r'\s+', '', t['narration']).upper()
        row = {'date': t['date'], 'account': t['account'], 'owner': t['owner'],
               'narration': t['narration'], 'withdrawal': t['withdrawal'],
               'deposit': t['deposit'], 'counterparty': t.get('counterparty'),
               'channel': t.get('channel'), 'internal': bool(t.get('internal'))}
        if LOAN_OF_INTEREST in squashed:
            exact.append(row)
        elif tail in squashed:
            fragment.append(row)
        elif t.get('channel') in ('EMI', 'ACH-out') and t['withdrawal'] > 0:
            emi_like.append(row)
    return {'loan': LOAN_OF_INTEREST,
            'exact_matches': exact,
            'fragment_matches': fragment,
            'other_emi_debits': sorted(emi_like, key=lambda r: r['date']),
            'repayments_found': len(exact) > 0}


LEDGER_FIELDS = ['date', 'owner', 'account', 'narration', 'counterparty', 'entity',
                 'domain', 'channel', 'withdrawal', 'deposit', 'balance',
                 'internal', 'internal_via', 'source']


def write_ledger(rows, path):
    with open(path, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=LEDGER_FIELDS, extrasaction='ignore')
        w.writeheader()
        for t in sorted(rows, key=lambda r: (r['dt'], r['account'])):
            r = dict(t)
            via = r.get('internal_via')
            r['internal_via'] = '%s:%s' % via if via else ''
            r['internal'] = 'yes' if r.get('internal') else 'no'
            w.writerow(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pdfs', action='append', required=True,
                    help="label=/path/to/folder:password (repeatable)")
    ap.add_argument('--hdfc-path', default='/workspace/prajitreddy/test-repo/hdfc')
    ap.add_argument('--out', default='out')
    args = ap.parse_args()

    pipe = load_pipeline(args.hdfc_path)
    os.makedirs(args.out, exist_ok=True)

    report, ledgers = [], {}
    for spec in args.pdfs:
        label, directory, password = parse_account_group(spec)
        if not os.path.isdir(directory):
            raise SystemExit('not a directory: %s' % directory)
        for acct, rows in load_statements(label, directory, password, pipe, report).items():
            if acct in ledgers:
                raise SystemExit('account %s appears in two folders' % acct)
            ledgers[acct] = rows

    accounts = {acct: acct for acct in ledgers}
    result, all_rows = analyse(ledgers, accounts, pipe, report)

    write_ledger(all_rows, os.path.join(args.out, 'ledger.csv'))
    with open(os.path.join(args.out, 'analysis.json'), 'w') as fh:
        json.dump(result, fh, indent=2, default=str)

    c = result['consolidated']
    print('accounts: %s' % ', '.join(sorted(ledgers)))
    print('transactions: %d (%d external, %d internal)' % (
        len(all_rows), result['external_transaction_count'], result['internal_transfer_count']))
    print('external in  %15.2f' % c['external_in'])
    print('external out %15.2f' % c['external_out'])
    print('external net %15.2f' % c['external_net'])
    print('internal movement eliminated %.2f  %s' % (
        c['internal_movement'], dict(result['internal_detector_stats'])))
    print('loan %s repayments found: %s' % (LOAN_OF_INTEREST, result['loan_trace']['repayments_found']))


if __name__ == '__main__':
    main()
