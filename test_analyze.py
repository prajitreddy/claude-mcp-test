"""Smoke test: synthetic HDFC-format statements through the real pipeline + this driver.

Uses hand-built statement text in HDFC's exact layout (including a date-prefixed
continuation line and a mid-table page header, the two quirks the README calls out) so
the parser, the six validation checks, inter-account netting and the CSV writer are all
exercised against a known-correct expected answer, without needing real statements.
"""
import csv, os, sys, tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze

HDFC_PATH = '/workspace/prajitreddy/test-repo/hdfc'
pipe = analyze.load_pipeline(HDFC_PATH)
pdf_text, sort_key, parse_text, validate, classify, mark_internal, consolidated_totals = pipe

A, B = '16281000011680', '50100227929992'

STMT_A = """HDFC BANK LIMITED
Account Number : %s
Txn Date Narration Withdrawals Deposits Closing Balance
01/03/2025 NEFT Cr-SBIN012-ACME LABS LIMITED-PRASHANTHI M-SBIN0001
Value Dt 01/03/2025 Ref 900112
0.00 10,000.00 30,000.00
Page 1 of 2
HDFC BANK LIMITED, ROAD NO 12, HYDERABAD
Txn Date Narration Withdrawals Deposits Closing Balance
05/03/2025 %s-TPT-transfer-PRAJIT REDDY
5,000.00 0.00 25,000.00
SUMMARY
25,000.00
10,000.00
5,000.00
20,000.00
Closing Balance
Credit Amount
Debit Amount
Opening Balance
*** End of Statement ***
""" % (A, B)

STMT_B = """HDFC BANK LIMITED
Account Number : %s
Txn Date Narration Withdrawals Deposits Closing Balance
05/03/2025 %s-TPT-transfer-PRASHANTHI M
Value Dt 05/03/2025 Ref 900113
0.00 5,000.00 6,000.00
10/03/2025 POS 4321 SWIGGY BANGALORE
2,000.00 0.00 4,000.00
SUMMARY
4,000.00
5,000.00
2,000.00
1,000.00
Closing Balance
Credit Amount
Debit Amount
Opening Balance
*** End of Statement ***
""" % (B, A)


def check(label, got, want):
    ok = got == want
    print('%-46s %-22s %s' % (label, got, 'OK' if ok else 'FAIL expected %s' % (want,)))
    return ok


passed = True

# --- parse + validate both statements
ledgers = {}
for acct_expected, text in ((A, STMT_A), (B, STMT_B)):
    txns, summ, acct = parse_text(text)
    passed &= check('account parsed', acct, acct_expected)
    checks = validate(txns, summ)
    passed &= check('all six checks pass (%s)' % acct_expected[-4:],
                    sorted(k for k, v in checks.items() if not v) or 'all pass', 'all pass')
    for t in txns:
        t['account'], t['owner'], t['source'] = acct, 'test', 'synthetic'
    ledgers[acct] = txns

passed &= check('txn count A', len(ledgers[A]), 2)
passed &= check('txn count B', len(ledgers[B]), 2)

# quirk 1: the date-prefixed "Value Dt" continuation must not open a new transaction
passed &= check('continuation line absorbed, not split',
                'Value Dt' in ledgers[A][0]['narration'], True)
# quirk 2: the repeated page header must not land inside a narration
passed &= check('page header excluded from narration',
                any('ROAD NO 12' in t['narration'] for t in ledgers[A]), False)

# --- consolidation
analyze.add_datetimes([t for r in ledgers.values() for t in r])
result, all_rows = analyze.analyse(ledgers, {A: A, B: B}, pipe, [])

c = result['consolidated']
passed &= check('external in', c['external_in'], 10000.0)
passed &= check('external out', c['external_out'], 2000.0)
passed &= check('external net', c['external_net'], 8000.0)
passed &= check('internal movement (halved)', c['internal_movement'], 5000.0)
passed &= check('internal legs detected', result['internal_transfer_count'], 2)
passed &= check('detected via full account number',
                result['internal_detector_stats'].get('full'), 2)
passed &= check('external txns kept', result['external_transaction_count'], 2)

labels = {cp['label'] for cp in result['counterparties']}
passed &= check('external counterparties only', len(result['counterparties']), 2)
passed &= check('business counterparty classified',
                any(cp['entity'] == 'business' for cp in result['counterparties']), True)

# --- ledger CSV
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, 'ledger.csv')
    analyze.write_ledger(all_rows, path)
    rows = list(csv.DictReader(open(path)))
    passed &= check('csv rows', len(rows), 4)
    passed &= check('csv marks internal legs',
                    sum(1 for r in rows if r['internal'] == 'yes'), 2)
    passed &= check('csv header', rows[0].keys() >= {'date', 'counterparty', 'internal_via'}, True)

print('\n%s' % ('ALL CHECKS PASSED' if passed else 'FAILURES PRESENT'))
sys.exit(0 if passed else 1)
