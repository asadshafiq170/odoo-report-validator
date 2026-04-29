# Odoo Report Validator — Demo

A working Django + Python demo of the automated Odoo report validation
framework proposed for DWP Group. One project, one command, three
toggleable modes.

## What's inside

```
odoo_validator/
├── manage.py
├── requirements.txt
├── validator_project/        # Django settings
├── validator/                # Single Django app
│   ├── engine/               # Validation engine (decoupled from Django)
│   │   ├── comparator.py     # Pandas-based diff + Excel artifact
│   │   ├── mock_data.py      # Realistic mock data with seeded discrepancies
│   │   ├── odoo_client.py    # XML-RPC connector for live mode
│   │   └── pipeline.py       # Orchestrator (background thread)
│   ├── models.py             # ValidationRun + RunStep
│   ├── views.py              # Dashboard + run + status + artifact
│   ├── urls.py
│   └── templates/validator/  # Dashboard + run detail (live progress)
├── configs/                  # One JSON per report — config-driven
│   ├── sales_summary.json
│   ├── aged_receivables.json
│   ├── stock_movements.json
│   ├── tax_summary.json
│   └── partner_balance.json
└── artifacts/                # Generated mismatch .xlsx files (gitignored)
```

## Running it

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000

## Demo flow

1. **Pick a report** from the list on the left of the dashboard.
2. **Choose a mode** on the right:
   - **Mock** — generates realistic data with seeded discrepancies.
   - **CSV upload** — upload a CSV (use the "Sample CSV" button on any
     row to grab one quickly), validated against a mock Odoo dataset.
   - **Live Odoo** — enter URL, DB, username, password to validate
     against a real Odoo instance via XML-RPC.
3. **Click "Run validation →"** — you'll be redirected to the run page.
4. Watch the **7 steps execute live** (the page polls every ~600 ms).
5. When the run finishes, see the **pass/fail summary**, a sample of
   mismatches, and a button to **download the colour-coded mismatch
   workbook** (.xlsx).
6. Go back to the dashboard to see the run in **history**.

## Adding a new report

No code changes needed — just drop a new JSON config in `configs/`.
For mock-mode demos of brand-new reports, add a generator function in
`validator/engine/mock_data.py` (this is only needed for the demo —
in real use, the report comes from Playwright and the source-of-truth
comes from XML-RPC).

## Validation types supported

- `exact_match` — row × column comparison keyed on `key_columns`,
  with per-column `tolerances`.
- `aggregated` — totals/sums across `aggregate_columns`.

(Filter-based and edge-case patterns are described in the proposal
and would be added the same way.)
