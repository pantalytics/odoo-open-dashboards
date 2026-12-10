# Dashboards Pro for Odoo Community

Management dashboards for Odoo 19 Community, the module `pan_dashboards`.
A company on Community gets what it would otherwise buy Enterprise or a
dashboard app for: a Management set of dashboards (sales, cash and
receivables, pipeline, helpdesk) that people can edit like a spreadsheet,
and a monthly management P&L. Every figure is read from the Odoo itself,
so a person's AI connected to the same Odoo finds the same numbers.

It builds on two OCA projects, branch 19.0: `spreadsheet_dashboard_oca`
(OCA/spreadsheet) for editable spreadsheet dashboards, and `mis_builder`
(OCA/mis-builder) for the P&L.

![Sales](docs/screenshots/dashboard-sales.png)

## What you get

From OCA and Odoo, as is:

- Odoo Community's dashboards app (`spreadsheet_dashboard`), and Odoo's own
  Sales and Invoicing dashboards when those apps are installed
- Editing a dashboard as a spreadsheet, sharing it by link, making a new one
  from a spreadsheet (`spreadsheet_dashboard_oca`, `spreadsheet_oca`)
- MIS reports: KPI templates, periods, comparisons, drill-down to journal
  items, PDF and Excel export (`mis_builder`)

Added here:

- **A Management group** in Dashboards, with one dashboard for each app
  that is installed:

  | Dashboard | Shown when | Cards | Below the cards |
  |---|---|---|---|
  | Sales | Sales is installed | Revenue, orders, average order, open quotations | Revenue by month, top customers, top products, the open quotations |
  | Cash and receivables | always (Invoicing) | Cash and bank, open receivables, overdue, DSO | Receivables by age (not due, 1-30, 31-60, 61-90, over 90 days late), top debtors, invoiced by month, the overdue invoices |
  | Pipeline | CRM is installed | Pipeline, weighted pipeline, open opportunities, won | Pipeline by stage and by salesperson, won by month, the biggest open opportunities |
  | Helpdesk | OCA `helpdesk_mgmt` is installed | Open, unassigned, new and closed tickets, and SLA breaches when `helpdesk_mgmt_sla` (or Helpdesk Pro) is there | Open tickets by stage, team and priority, new tickets by month, the oldest open tickets or those past their SLA |

  Each dashboard opens on this year so far; the Period filter changes it.
  Titles link to the list or report behind them.
- **Editable.** The dashboards are made with an external id that an upgrade
  does not overwrite, which is what `spreadsheet_dashboard_oca` reads as
  "may be edited". Change a card, add a sheet; the next upgrade keeps it.
- **Only for apps you have.** A dashboard is made only when its app is
  installed and every model and field it reads is there. Install CRM later
  and the Pipeline dashboard appears on the next restart. A dashboard you
  delete stays deleted; Settings, General Settings, Management dashboards,
  **Refresh dashboards** puts back the missing ones without touching the
  others. Uninstall an app and its dashboard is unpublished until the app
  is back.
- **Receivables by age** (Invoicing, Reporting, Management, Receivables by age): every
  open receivable with its due date, days late and age bucket, counted
  against today, as a list and a pivot. The Cash and receivables dashboard
  reads it, and so can anyone with Invoicing access.
- **Two MIS reports** (Invoicing, Reporting, MIS Reporting, MIS Reports), built on
  account types rather than account codes, so they work on any chart of
  accounts:
  - *Management P&L (monthly)*: revenue, cost of revenue, gross profit and
    margin, operating expenses, EBITDA, depreciation, other income and
    expenses, net profit and margin. The instance *Management P&L, last 12
    months* shows each month and the 12-month total. Each line opens per
    account.
  - *Cash and receivables*: cash and bank, payments not yet on a bank
    statement (Outstanding Receipts and Payments, where Odoo books a
    registered payment until it is matched), receivable, payable, credit
    cards and the net position at each month end, and the money in and out
    of the bank in the month. Registering a payment moves it from receivable
    to in transit, so the net position does not drop on the day a customer
    pays. The Cash and bank card on the dashboard counts it the same way. Instance: *Cash and receivables, last 6
    months*.

![Cash and receivables](docs/screenshots/dashboard-receivables.png)
![Pipeline](docs/screenshots/dashboard-crm.png)
![Helpdesk](docs/screenshots/dashboard-helpdesk.png)
![Management P&L](docs/screenshots/mis-management-pl.png)
![Cash and receivables, MIS](docs/screenshots/mis-cash-receivables.png)

## For a person's AI

Nothing here needs a screen. Over Odoo's API (and so over an MCP server
such as odoo-mcp-pro):

- `spreadsheet.dashboard.pan_refresh_dashboards()` makes the missing
  Management dashboards (administrators only) and says which it made.
- `pan.dashboards.receivable` (one row per open receivable: customer, due
  date, days late, age bucket, open and overdue amount) and
  `pan.dashboards.dso` (per company: open receivable, invoiced in the last
  90 days, DSO in days) are ordinary read-only models: search and group
  them like any other.
- The MIS instances compute with `mis.report.instance.compute()`.

## How the dashboards are made

The spreadsheets are JSON files in `pan_dashboards/data/dashboards/`,
written by `tools/build_dashboards.py` from a short description of each
dashboard (`tools/sheet.py` writes the o-spreadsheet format Odoo 19's own
dashboards use). Change the description, run the script, commit both.
`helpdesk_sla.json` and `helpdesk.json` are the two versions of the
Helpdesk dashboard; the first one whose fields exist is used.

The guard is `pan_dashboards/dashboard_check.py`, run by the tests against a
database with every app installed: every pivot, list, chart, link, filter
and formula must name a model and fields that exist, measures that can be
summed, group-bys on stored fields and selection values the field has. An
Odoo or OCA upgrade that renames a field fails CI instead of leaving an
empty card.

## Layout

| Path | What it is |
|---|---|
| `pan_dashboards/` | The Odoo module (technical name `pan_dashboards`) |
| `pan_dashboards/data/dashboards/` | The dashboards, generated |
| `tools/build_dashboards.py`, `tools/helpdesk_dashboard.py`, `tools/sheet.py` | Write the dashboards; `--check` fails on a stale file |
| `tools/ci_test.sh` | Installs the module with Sales, CRM, Invoicing and the OCA helpdesk in a fresh database with demo data and runs its tests. Docker by default; `ODOO_SRC=` for a local Odoo |
| `tools/ci_version_bump.sh` | Fails when the module changed and its version did not go up |
| `docs/screenshots/` | Each dashboard and both MIS reports, from a demo database |

## Dependencies

From OCA, branch 19.0, on the addons path (tested against these commits):

- [OCA/spreadsheet](https://github.com/OCA/spreadsheet) `e9206c9`:
  `spreadsheet_dashboard_oca`, `spreadsheet_oca`
- [OCA/mis-builder](https://github.com/OCA/mis-builder) `e8e7e92`: `mis_builder`
- [OCA/server-ux](https://github.com/OCA/server-ux) `853b478`: `date_range`
- [OCA/reporting-engine](https://github.com/OCA/reporting-engine) `8f62a3d`: `report_xlsx`

`base_sparse_field`, `spreadsheet`, `spreadsheet_dashboard` and `account`
come with Community. Sales, CRM and [OCA/helpdesk](https://github.com/OCA/helpdesk)
are optional: each brings its dashboard.

## Branches

`main` is the source. `19.0` is the release branch for Odoo 19 and is what
servers install from. A release is a PR from `main` into `19.0`.

## License

The code in this repository is LGPL-3.0 (`LICENSE`). It contains no code
from OCA or from Odoo Enterprise. The dashboards were written from scratch
in the format of Odoo Community's own (LGPL) dashboard files. The OCA
modules it depends on are AGPL-3.0, so an installation that runs them
together runs AGPL code; that is the OCA's licence, not ours.
