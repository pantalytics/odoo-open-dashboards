# pan_dashboards

Management dashboards for Odoo 19 Community, the module `pan_dashboards`
("Dashboards Pro"), on OCA's `spreadsheet_dashboard_oca` and `mis_builder`.
One of the gap apps (odoo-mcp-pro-admin `docs/plans/gap-apps.md`): depend on
the OCA, never copy it; read Odoo Enterprise if useful, never copy it
(OEEL-1). Future public repository: `pantalytics/odoo-open-dashboards`.

## Checks

```bash
tools/ci_test.sh                                  # Docker: official odoo:19.0 image
OCA_DIR=/path/to/oca19 ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python tools/ci_test.sh   # no Docker
python3 tools/build_dashboards.py --check         # the committed JSON is what the script writes
BASE_REF=origin/main tools/ci_version_bump.sh
ruff check . && ruff format --check .
ODOO_URL=http://127.0.0.1:8069 ODOO_RESTART="docker restart odoo" node tools/browser_test.cjs   # by hand: after a change to static/ or spreadsheet_abstract.py
```

`OCA_DIR` holds checkouts named as on GitHub: `spreadsheet`, `mis-builder`,
`server-ux`, `reporting-engine`, `helpdesk`.

## Rules

- The dashboard JSON is generated. Edit `tools/build_dashboards.py`, run
  it, commit both. Never hand-edit `pan_dashboards/data/dashboards/*.json`.
- A new dashboard is an entry in `DASHBOARDS`
  (`models/spreadsheet_dashboard.py`) and a file; `test_every_dashboard_is_shipped`
  fails until both exist. Add its app to `modules` in `tools/ci_test.sh` so
  the guard checks it.
- Dashboards are made in Python with a `noupdate` external id, never as
  XML records: that is what keeps them editable in spreadsheet_dashboard_oca
  and absent when their app is not installed.
- A figure that needs today (age, "last 90 days") goes in a SQL view model
  (`models/receivable.py`), not in a spreadsheet domain: a domain cannot say
  "older than 30 days", and a model is something a person's AI can read too.
- MIS templates select accounts by `account_type`, never by code.
- Fields we add to Odoo or OCA models carry the `pan_` prefix.
- Bump `version` in `pan_dashboards/__manifest__.py` on every change to the
  module.
- English for code, commits and docs. No em-dashes in user-facing text.
  Public repository: no customer names.
