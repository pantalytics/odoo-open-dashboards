# pan_dashboards

Management dashboards for Odoo 19 Community, the module `pan_dashboards`
("Dashboards Pro"), on OCA's `spreadsheet_dashboard_oca` and `mis_builder`.
One of the gap apps (odoo-mcp-pro-admin `docs/plans/gap-apps.md`): depend on
the OCA, never copy it; never open Odoo Enterprise's code
(below). Future public repository: `pantalytics/odoo-open-dashboards`.

## Checks

```bash
tools/ci_test.sh                                  # Docker: official odoo:19.0 image
OCA_DIR=/path/to/oca19 ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python tools/ci_test.sh   # no Docker
python3 tools/build_dashboards.py --check         # the committed JSON is what the script writes
BASE_REF=origin/main tools/ci_version_bump.sh
ruff check . && ruff format --check .
ODOO_URL=http://127.0.0.1:8069 ODOO_RESTART="docker restart odoo" node tools/browser_test.cjs   # by hand: after a change to static/ or spreadsheet_abstract.py
ODOO_URL=... ODOO_PSQL="docker exec -i db psql -U odoo mydb -At" ODOO_SHELL="..." ODOO_RESTART="..." tools/e2e/run.sh   # by hand, about 25 minutes, on a database to throw away (tools/e2e/lib.cjs)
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
- A figure that needs today (age, "last 90 days") goes in a model with a query (`_table_query`)
  (`models/receivable.py`), not in a spreadsheet domain: a domain cannot say
  "older than 30 days", and a model is something a person's AI can read too.
- A change to the JSON reaches new installs only. For the others: a migration
  that calls `_pan_update_untouched` with the sha256 of the files shipped before
  (see `migrations/19.0.1.3.0`).
- A new thing people can do gets a line in `docs/SCENARIOS.md` and a test.
- MIS templates select accounts by `account_type`, never by code.
- Fields we add to Odoo or OCA models carry the `pan_` prefix.
- Bump `version` in `pan_dashboards/__manifest__.py` on every change to the
  module.
- English for code, commits and docs. No em-dashes in user-facing text.
  Public repository: no customer names.

## Odoo Enterprise's code

Odoo Enterprise's code is confidential: never open, search, copy, quote or
summarize it, even if you can reach it. That covers `odoo/enterprise`, `+e`
source archives, the files of an Enterprise database or container, and pieces
of it in a chat, issue or search result. The same goes for another vendor's
app for the same job.

Work from Odoo's public documentation (note the page and the date in
`docs/PARITY.md`), Community's code, OCA code within its licence and with
credit, and what users say they need. Names and types of fields in a database
that is migrated are for the migration only.

If you did see some of it: stop, change nothing in this repository, and report
what you saw. Never remove a `Claude-Session` line from a commit.
