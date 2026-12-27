# Dashboards Pro for Odoo Community

Management dashboards for Odoo 19 Community, the module `pan_dashboards`.
A company on Community gets what it would otherwise buy Enterprise or a
dashboard app for: a Management set of dashboards, one for each app it has,
that people can edit like a spreadsheet, and a monthly management P&L. Every figure is read from the Odoo itself,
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
  | Finance | [Open Accounting](https://github.com/pantalytics/odoo-open-accounting) is installed | Income, expenses, result, bills to pay and how much of it is overdue, transactions to match | Income and expenses, the largest expenses, bills by due date, the bills to pay |
  | Pipeline | CRM is installed | Pipeline, weighted pipeline, open opportunities, won | Pipeline by stage and by salesperson, won by month, the biggest open opportunities |
  | Contracts | OCA `contract` is installed | Revenue per month and per year, running contracts, ending within 30 days, invoice late | Revenue per month over the last 12 months, top customers, top products, the contracts that end |
  | Rental | [Open Rental](https://github.com/pantalytics/odoo-open-rental) is installed | Rental revenue, reserved, picked-up, late, open quotations | Rental revenue by month, top products, top customers, the pick-ups and returns, the late ones first |
  | Helpdesk | OCA `helpdesk_mgmt` is installed | Open, unassigned, new and closed tickets, and SLA breaches when `helpdesk_mgmt_sla` (or Helpdesk Pro) is there | Open tickets by stage, team and priority, new tickets by month, the oldest open tickets or those past their SLA |
  | Manufacturing | Manufacturing is installed | Orders to make, late, done, in progress; with Open Quality ([Open Manufacturing](https://github.com/pantalytics/odoo-open-manufacturing)) failed checks and open quality alerts | Orders by status, what to make and the failed checks by product, orders done by month, the orders to make |
  | Planning | [Open Planning](https://github.com/pantalytics/odoo-open-planning) is installed | Planned hours, employees, open shifts and shifts not published from today on | Hours by role, by employee and by day, the hours of each week beside those of the contracts, the open shifts |
  | Timesheets | [Open Timesheets](https://github.com/pantalytics/odoo-open-timesheets) is installed | Hours, approved, employees, and all that is still to approve | Hours by month, by project and by employee, what to approve |
  | Marketing campaigns | [Open Marketing Automation](https://github.com/pantalytics/odoo-open-marketing-automation) is installed | Running campaigns, participants in progress, mails sent, opened, clicked | Mails by month, by campaign, the running campaigns |

  Each dashboard opens on this year so far, Planning on this month; the Period
  filter changes it. Contracts is always as of today. The figure on a card, a figure
  in a table and a title open the records behind them.

  Odoo Community has dashboards of its own for Point of Sale, Inventory, Project,
  Expenses, Events and eCommerce: we made none beside those.
- **Editable.** The dashboards are made with an external id that an upgrade
  does not overwrite, which is what `spreadsheet_dashboard_oca` reads as
  "may be edited". Change a card, add a sheet; the next upgrade keeps it.
  Whoever has the right Dashboard, Admin edits and copies them.
- **What was typed is there at once.** Every change is stored when it is made.
  Readers of a dashboard, copies and a dashboard made from a spreadsheet have
  them all, also when the editor closed the browser. Two people can type at
  the same moment: a change that does not follow the last one is sent again
  after it. When the last editor leaves, the changes become part of the
  spreadsheet, and from then on they cannot be undone one by one. Only people
  who may open a spreadsheet can read its changes.
- **A change that cannot be stored is not lost in silence.** Without a
  connection, or while the server restarts, a message stays on the screen and
  the change is sent again every few seconds until the server has it, once.
  What colleagues did in the meantime is put in first. When the server refuses
  a change (signed out, no longer allowed to edit) the message says why, and
  Try again sends it. Leaving the spreadsheet or closing the browser before all
  is stored asks first: stay, or leave without those changes. The one case where
  a change cannot be added any more is when the content was replaced in the
  meantime, or colleagues opened and left the spreadsheet twice or more: the
  message says so, and what was typed stays on the screen to copy.
  Undo needs the server: until it answers, the spreadsheet takes no new typing.
- **One currency.** Amounts in another currency, of an order or of a second
  company, are converted to that of the company in front, at Odoo's own rates.
- **Texts stay texts.** A reference 00123, 12E5 or 10-12, or a name that starts with
  =, is the same in a shared copy, in an xlsx and in an uploaded Excel file, also
  when another program wrote it.
- **A dashboard prints on two pages** of A4 on its side (Ctrl+P).
- **A shared copy is for who made it.** Dashboards lists the copies you shared, and
  the administrator sees and stops those of everybody. Who has the link sees the copy.
- **Shared spreadsheets are in the list.** Spreadsheets opens on everything
  you may see, not on My Sheets only.
- **Only for apps you have.** A dashboard is made only when its app is
  installed and every model and field it reads is there. Install CRM later
  and the Pipeline dashboard appears on the next restart. A dashboard you
  delete stays deleted; Settings, General Settings, Management dashboards,
  **Refresh dashboards** puts back the missing ones without touching the
  others. Uninstall an app and its dashboard is unpublished until the app
  is back. Manufacturing and Helpdesk follow the apps beside them: without
  Quality or SLAs they go on without those figures, unless you changed them.
- **An upgrade keeps what you did.** The dashboards, the Management group, the
  MIS reports and the menu Receivables by age are yours: changed, renamed,
  hidden or deleted, an upgrade leaves them so. It does put back the module's
  own screens (`ir.ui.view`) and access rights, and a new version of a dashboard
  goes only to dashboards nobody changed. Spreadsheets loses its filter
  My Sheets again when an update of its own module put it back.
- **Uninstalling removes the Management dashboards**, the ones you edited too.
  Copy a dashboard first to keep it: a copy stays.
- **Receivables by age** (Invoicing, Reporting, Management, Receivables by age): every
  open receivable with its due date, days late and age bucket, counted
  against today where the reader is, as a list and a pivot. A payment that Odoo
  registers without a journal entry is taken off at once. Until its bank line is
  matched, an early payment discount or an exchange difference may stay open, and
  so may what is left when several payments cover the same invoices in part. The Cash and receivables dashboard
  reads it, and so can anyone with Invoicing access.
- **Two MIS reports** (Invoicing, Reporting, MIS Reporting, MIS Reports), built on
  account types rather than account codes, so they work on any chart of
  accounts. They show the company in front, with those of its branches that are on.
  Installed before 19.0.1.4.1 they stay with one company: empty Allowed company in
  the settings of the report, tab Filters, to have them follow.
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
    pays. The Cash and bank card on the dashboard counts it the same way. When the
    payment methods of the bank journal have no outstanding account, Odoo books
    nothing until the bank statement: the invoice leaves the dashboard's receivables
    when it is paid, and cash follows with the statement. Instance: *Cash and receivables, last 6
    months*.

In Dutch and English: each reader sees the titles, dates and amounts in their own
language. A dashboard somebody makes or copies keeps the texts it was made with, and in
the editor the head of a pivot shows its name as it is stored.

![Cash and receivables](docs/screenshots/dashboard-receivables.png)
![Finance](docs/screenshots/dashboard-finance.png)
![Pipeline](docs/screenshots/dashboard-crm.png)
![Contracts](docs/screenshots/dashboard-contracts.png)
![Rental](docs/screenshots/dashboard-rental.png)
![Helpdesk](docs/screenshots/dashboard-helpdesk.png)
![Manufacturing](docs/screenshots/dashboard-manufacturing.png)
![Planning](docs/screenshots/dashboard-planning.png)
![Timesheets](docs/screenshots/dashboard-timesheets.png)
![Marketing campaigns](docs/screenshots/dashboard-marketing.png)
![Management P&L](docs/screenshots/mis-management-pl.png)
![Cash and receivables, MIS](docs/screenshots/mis-cash-receivables.png)

## Not there yet

- A bank statement line that is not matched yet with a payment registered before
  counts twice in Cash and bank and in the net position, until it is matched.
- A dashboard that is open does not follow somebody who is editing it: the
  reader sees the changes after opening it again.
- No comments in cells and no named versions of a spreadsheet to go back to.
- No thumbnail of a spreadsheet in the list of the Spreadsheets app.
- No Management dashboards for Purchase, Field Service, Sign and Documents. OCA has
  two for Purchase (`spreadsheet_dashboard_purchase_oca`,
  `spreadsheet_dashboard_purchase_stock_oca`).
- Contracts shows what the contracts are worth now, looked back over 12 months. A
  price somebody changed counts in the months before too, and a line that was
  cancelled is in none of them.
- Contract hours in Planning are those of the weeks somebody has a shift in, and of
  whole weeks: a week counts in the month its Monday is in.
- Spreadsheets do not live in folders: they have tags, an owner, contributors
  and readers.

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
- So are `pan.dashboards.payable` (one row per open bill), `pan.dashboards.profit`
  (one row per journal item of the result: income and expenses, both without a
  minus) and `pan.dashboards.recurring` (one row per contract line for today and for
  the end of each of the eleven months before).
- The MIS instances compute with `mis.report.instance.compute()`.

## How the dashboards are made

The spreadsheets are JSON files in `pan_dashboards/data/dashboards/`,
written by `tools/build_dashboards.py` from a short description of each
dashboard (`tools/sheet.py` writes the o-spreadsheet format Odoo 19's own
dashboards use). Change the description, run the script, commit both.
Helpdesk (`helpdesk_sla_dashboard.json`, `helpdesk_dashboard.json`) and Manufacturing
(`manufacturing_quality_dashboard.json`, `manufacturing_dashboard.json`) have two
versions; the first one whose fields exist is used.

No app is a dependency. A dashboard reads an app's own models, so it is made when
they are there. Contracts needs a figure per month that OCA's app does not have: the
small module `pan_dashboards_contract` has it, and installs itself when both are there.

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
| `pan_dashboards_contract/` | The recurring revenue of OCA's contracts; installs itself |
| `pan_dashboards/data/dashboards/` | The dashboards, generated |
| `tools/build_dashboards.py`, `tools/*_dashboard*.py`, `tools/sheet.py` | Write the dashboards; `--check` fails on a stale file |
| `tools/ci_test.sh` | Installs the module with every app it has a dashboard for in a fresh database with demo data and runs its tests. Docker by default; `ODOO_SRC=` for a local Odoo |
| `tools/browser_test.cjs` | Types in Chromium while the connection fails, answers get lost and the server restarts (Playwright, against a running Odoo; by hand, not in CI) |
| `tools/e2e/` | Checks every figure against SQL, and rights, sharing, editing, export, printing and installing, in a browser. `run.sh` runs all of it, by hand, on a database to throw away |
| `docs/SCENARIOS.md` | What people do, what must happen, and which test runs it |
| `tools/ci_version_bump.sh` | Fails when the module changed and its version did not go up |
| `docs/screenshots/` | Each dashboard and both MIS reports, from a demo database |

## Dependencies

From OCA, branch 19.0, on the addons path (tested against these commits):

- [OCA/spreadsheet](https://github.com/OCA/spreadsheet) `e9206c9`:
  `spreadsheet_dashboard_oca`, `spreadsheet_oca`
- [OCA/mis-builder](https://github.com/OCA/mis-builder) `ed6414a`: `mis_builder`
- [OCA/server-ux](https://github.com/OCA/server-ux) `c3fa728`: `date_range`
- [OCA/reporting-engine](https://github.com/OCA/reporting-engine) `8f62a3d`: `report_xlsx`

`base_sparse_field`, `spreadsheet`, `spreadsheet_dashboard` and `account`
come with Community. Sales, CRM, Manufacturing, [OCA/helpdesk](https://github.com/OCA/helpdesk),
[OCA/contract](https://github.com/OCA/contract) and our open apps in the table are
optional: each brings its dashboard.

## Branches

`main` is the source. `19.0` is the release branch for Odoo 19 and is what
servers install from. A release is a PR from `main` into `19.0`.

## License

The code in this repository is LGPL-3.0 (`LICENSE`). It contains no code
from OCA or from Odoo Enterprise. The dashboards were written from scratch
in the format of Odoo Community's own (LGPL) dashboard files. The OCA
modules it depends on are AGPL-3.0, so an installation that runs them
together runs AGPL code; that is the OCA's licence, not ours.

Written by Rutger's AI agent (Pantalytics), not reviewed by a human.
