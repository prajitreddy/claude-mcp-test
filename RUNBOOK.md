# Runbook — consolidated HDFC household view

Everything needed to produce the consolidated analysis. Written so a fresh session can
pick this up without rediscovering anything.

## Inputs

Three savings accounts, one household, Feb 2025 – Jul 2026.

| Drive folder | Folder ID | Password | Contents |
|---|---|---|---|
| `hdfc statements` | `1ZdMpGs44IFKfgGcfl764ep3b41q4Qckd` | `53218351` | 18 PDFs, M Prashanthi a/c ····6584 |
| `prajit hdfc statements` | `1vzIYIUF10G34YXIwzcdjjE38iN4ZgsZr` | `47320611` | 10 PDFs, two accounts ····1680 + ····9992 |

Expected account numbers for the second folder are `16281000011680` and `50100227929992`
— these are the counterparty accounts appearing in Prashanthi's TPT narrations. The
driver parses the account number out of each statement rather than trusting this, so a
mismatch surfaces instead of silently mis-grouping.

Note the second folder holds **10 files, not 2** — 7 for ····1680, 3 for ····9992 — and
at least two are byte-identical duplicates (both 442,254 bytes, a `(1)` copy). The driver
hashes them out; do not de-duplicate by filename.

## Setup

```bash
GIT_LFS_SKIP_SMUDGE=1 git clone --depth 1 \
  --branch claude/financial-statement-analysis-85bnxl \
  https://github.com/prajitreddy/test-repo /workspace/prajitreddy/test-repo

python3 -m venv .venv
.venv/bin/pip install pypdf cryptography python-dateutil
```

The virtualenv is not optional. The system `cryptography` in this image is a broken build
— `pypdf` import dies with `pyo3_runtime.PanicException: Python API call failed` via
`_cffi_backend`. A clean venv fixes it, as `hdfc/README.md` warns.

## Run

Download both folders' PDFs to disk, then:

```bash
.venv/bin/python analyze.py \
  --pdfs "prashanthi=<dir with 18 PDFs>:53218351" \
  --pdfs "prajit=<dir with 10 PDFs>:47320611" \
  --out out/
```

Produces `out/ledger.csv` (every transaction, internal transfers flagged) and
`out/analysis.json` (external totals, counterparty rollups, entity split, monthly trend,
recurrence, loan trace).

Verify the plumbing first with `.venv/bin/python test_analyze.py` — 20 checks on
synthetic statements in HDFC's exact layout, no real data needed.

## Reading the output

**Validation is a hard gate.** All six checks must pass per statement, including
statement-to-statement balance continuity. A failure aborts the run naming the file and
the failed checks. Do not relax this to get a run to complete — a continuity failure
means a statement is missing, and the totals would be wrong rather than merely incomplete.

**Treat the `pair` detector separately.** Internal transfers are found three ways, in
descending confidence: `full` (counterparty's full account number in the narration),
`last4` (masked IMPS account), `pair` (unmatched debit and credit of equal amount across
two accounts within three days). Only `pair` can produce false positives, and ····6584 is
a high-churn pass-through account where equal-amount coincidences are more likely than
usual. `internal_detector_stats` breaks the counts out by detector — report how much of
the netted total rests on `pair` rather than folding it into the headline figure.

**Expect external totals well below the per-account gross.** ····6584 alone ran ~761
transactions, ~₹2.12 Cr in / ₹2.15 Cr out, closing at ₹4,573, and ~₹57.8 lakh of that
moved between the three household accounts. Eliminating it is the point of the exercise,
not data loss.

## Open question

HDFC Business Loan `109BL38024982` was disbursed ₹3,31,641 on 07 May 2025 into
Prashanthi's ····6584, with zero repayments there over the following 14 months. Does it
repay through either of the other two accounts?

`analysis.json → loan_trace` answers this directly:

- `exact_matches` — the loan number appears in the narration
- `fragment_matches` — a trailing fragment appears, for narrations that abbreviate it
- `other_emi_debits` — every EMI/ACH-out debit in the group, so an EMI that never names
  the loan is still available for manual review
- `repayments_found` — true only on an exact match

If all three lists come back empty, that is itself the finding: the loan is serviced from
outside these three accounts entirely, and the report should say so plainly rather than
leaving it open.

## Deliverables

An HTML artifact plus the ledger CSV. The artifact covers external money in and out, by
source and destination, split individual vs business, with recurrence patterns and trends
over time. Prior single-account report, for continuity of framing:
https://claude.ai/code/artifact/e8a878d5-48be-4fb3-b02e-920610e26a43
