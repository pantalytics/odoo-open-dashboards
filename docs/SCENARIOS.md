# Scenarios

What people do with the dashboards and spreadsheets, and what must happen. The last
column says what runs it:

- `unit`: `pan_dashboards/tests/` (`tools/ci_test.sh`)
- `browser`: `tools/browser_test.cjs` and the scripts in `tools/e2e/`, all of them with
  `tools/e2e/run.sh` against a running Odoo
- by hand: somebody ran it once, no script repeats it
- `✗`: nobody ran it, with the reason

Who: *manager* sees every Management dashboard, *seller* their own documents, *employee*
no app at all, *admin* the administrator, *visitor* is not signed in.

## The figures

| Id | Who | Does | Expected | Runs |
|---|---|---|---|---|
| F1 | manager | opens Sales for five periods | revenue, orders, average, quotations, chart and tables equal SQL | `browser` numbers |
| F2 | manager | opens Cash and receivables for five periods | cash, open, overdue, DSO, ages and debtors equal SQL; credit notes, part payments and payments without an entry taken off | `browser` numbers |
| F3 | manager | opens Pipeline for five periods | expected, weighted, count, won, stages and salespeople equal SQL | `browser` numbers |
| F4 | manager | opens Helpdesk for five periods | open, unassigned, new, closed and late tickets equal SQL | `browser` numbers |
| F5 | manager | switches to a company that keeps its books in euro | the same, in euro | `browser` numbers |
| F6 | manager | selects two companies with other currencies | amounts converted to the company in front, once, never added as they are; purchases too, which Odoo converts itself | `browser` numbers, sheets |
| F7 | manager | swaps which of the two is in front | the same amounts in the other currency | `browser` numbers |
| F8 | manager | has an order in another currency than the company | converted | `browser` numbers |
| F9 | manager | reads receivables by age | not due first, over 90 days last, also when sorted the other way | `unit` |
| F10 | manager | has an invoice due today, 1, 30, 45, 61 and 120 days late | each in its own age | `unit` |
| F11 | manager | invoices a contact of a company | the company is the debtor | `unit` |
| F12 | manager | registers a part payment, then the rest | the open amount drops, then the row goes | `unit` |
| F13 | manager | registers a payment that is booked on an outstanding account | cash plus receivables does not move | `unit` |
| F14 | manager | reads the DSO | open divided by the last 90 days invoiced, times 90 | `unit` |
| F15 | manager | opens the P&L for each month | revenue, costs and expenses equal SQL | `browser` screens |
| F16 | manager | opens the P&L for a year that starts in July | equal to SQL over those twelve months | `browser` screens |
| F17 | manager | computes both MIS reports on demo data | no error in any cell | `unit` |
| F18 | manager | clicks each title of each dashboard | the records behind it, as many as counted | `browser` screens |
| F19 | manager | opens the dashboards in a company without a record | zeros, no error | `browser` apps |
| F20 | manager | works around midnight in another time zone | ages and DSO follow the day of the reader | `unit`, `browser` numbers |
| F21 | manager | opens Odoo's own dashboards | amounts in the currency of the company in front | ✗ no script: Odoo's files, of which we change only how other currencies are added up (`browser` numbers, sheets test that on ours) |
| F22 | manager | registers a payment without an entry (a bank journal without outstanding accounts, with an app that matches payments on the statement) | the invoice leaves the receivables at once, cash follows with the statement | `unit`, `browser` numbers |
| F23 | manager | pays part of an invoice so, or several at once, or in another currency; the bank line comes later | what is left stays, the oldest is paid first, nothing is taken off twice | `unit` |
| F24 | manager | has a bank journal that keeps its suspense accounts (OCA's account_reconcile_oca) | the bank entry takes the place of the payment, nothing is taken off twice; a credit note or miscellaneous entry comes off beside it | `unit` |
| F25 | manager | has thousands of open invoices and payments without an entry | the dashboard opens as fast as without them | `unit`; by hand with 50,000 invoices and 5,000 payments |
| F26 | manager of a second company | opens the P&L and Cash and receivables of MIS | the reports are there, with the figures of the company in front, in its currency | `unit`; by hand against SQL in a dollar, euro, pound, yen and an empty company |
| F27 | manager of a branch | opens them with the branch in front, or the company with its branches on | the branch alone; the company and its branches together | `unit`; by hand against SQL |
| F28 | manager | pays a bill by a credit card journal that books on its own account at once | a debt under Credit cards, taken off once, and not off Cash and bank | `unit`; by hand against SQL |
| F29 | manager | imports a bank statement, and has not matched it with a payment registered before | the money once | ✗ known limit, in the README: in Cash and bank twice until it is matched |
| F30 | manager | has draft, cancelled, credited in full and future invoices, a down payment, an archived customer | only what is posted and open, the order counted once | by hand against SQL, in pound and yen |
| F31 | manager | sets the Period to a fiscal year from July to June | orders and invoices of those twelve months | by hand against SQL |
| F32 | manager | opens the dashboards for a branch, and for a company with its branch | equal SQL, at the rates of the company above it | by hand against SQL |
| F33 | manager | opens two companies in two tabs, changes the period in the first | each tab keeps its own company | by hand |
| F34 | manager | saves the settings of a MIS report without a company | saved, Preview, Print and Export work | `unit`, by hand |
| F35 | manager | has invoices in yen | no decimals, the right sign | by hand |
| F36 | manager | opens Finance for five periods | income, expenses, result, bills to pay, overdue, transactions to match, months and accounts equal SQL | `unit`, `browser` numbers |
| F37 | manager | opens Contracts | revenue per month and year, contracts, ending, invoice late, the 12 months, customers and products equal SQL | `unit`, `browser` numbers |
| F38 | manager | has a contract that is cancelled, archived, not started, over, renewed, or for what we buy | not in the revenue; renewed is not ending | `unit` |
| F39 | manager | opens Rental, Manufacturing, Planning, Timesheets, Marketing campaigns for five periods | each figure, table and chart equals SQL | `browser` numbers |
| F40 | manager | clicks each card of each dashboard | the records its figure counts, as many | `unit`, `browser` screens |
| F41 | manager | opens the heaviest dashboards with 100,000 lines behind them | the last figure within 2 seconds, Rental within 5: its report goes through each day of each rental | by hand |
| F42 | manager | reads the cards of Finance, Rental, Manufacturing, Planning, Timesheets and Marketing campaigns beside a few records counted by hand | drafts, cancelled records and tests left out, credit notes taken off, dollars in euro, half past midnight in the next month, checked twice is two checks | `unit` |
| F43 | manager | opens Timesheets in January | the hours of December are still to approve | `unit` |
| F44 | manager | has late rentals, and shifts of last week nobody took | the late ones are on top; the shifts are no longer open | `unit` |
| F45 | manager with only the group of a dashboard | opens it | every figure, no error | `unit` |
| F46 | manager | loses one request, on a train say | the figure is asked again and comes; after five seconds without a connection it says so | `browser` screens |
| F47 | manager in Dutch or English | reads a deadline, a shift, a pick-up | a day, or a day with hour and minutes, in their notation and time zone | `unit`, `browser` screens |

## Reading a dashboard

| Id | Who | Does | Expected | Runs |
|---|---|---|---|---|
| R1 | manager | reads in Dutch | dates 31-12-2026, amounts with a comma | `browser` screens |
| R2 | manager | reads, edits and shares each dashboard in Dutch | our titles, cards, charts and columns in Dutch; what is stored does not change | `unit`, `browser` screens |
| R3 | manager | opens all of them on a phone of 390 px | figures and charts fit the width | `browser` screens |
| R4 | manager | clicks through four dashboards before they load | the last one clicked is shown | `browser` screens |
| R5 | manager | changes the period without a connection | no old figure under the new period; back after a refresh | `browser` screens |
| R6 | manager | has customers with HTML, emoji, Arabic, 100 characters | shown as text | `browser` numbers, sheets |
| R7 | manager | opens a dashboard a colleague is editing | sees what was typed until now | `unit` |
| R8 | manager | leaves it open while a colleague edits | sees it after opening it again | ✗ known limit, in the README |
| R9 | manager | reads a dashboard with a broken undo | it opens | `unit`, `browser` |
| R10 | manager | adds a filter on salesperson, picks one | the count equals SQL for that person | `browser` sheets |
| R11 | manager | opens a link to a deleted dashboard | a message, the others stay | `browser` apps |
| R12 | manager | opens each dashboard on a screen of 1440 | every column whole, beside the list of dashboards | `browser` screens |
| R13 | manager | typed own words in a dashboard, reads it in Dutch | those words as typed | `unit` |
| R14 | manager | reads a dashboard of their own in Dutch | as it was made | `unit` |
| R15 | manager | copies one of ours in Dutch | the copy is Dutch | `unit` |
| R16 | manager | uses the editor, the lists and the windows of spreadsheet_oca in Dutch | Dutch | `unit` (each text we translate is still there) |
| R17 | manager | goes a year back with the arrow on a phone | the figures of that year | by hand |
| R18 | manager | opens the P&L on a phone of 390 px | the table scrolls sideways, the page does not | by hand |
| R19 | manager | looks for the tables of a dashboard on a phone | - | ✗ Odoo shows cards and charts only on a phone |

## Rights and sharing

| Id | Who | Does | Expected | Runs |
|---|---|---|---|---|
| S1 | employee | asks for the Management dashboards, also by address | none, refused | `browser` rights |
| S2 | employee | reads the receivables or DSO over the API | refused | `browser` rights |
| S3 | employee | is given a dashboard of figures they may not read | not one figure | `browser` rights |
| S4 | seller | is let in to Sales and to Cash and receivables | totals of their own orders only; no figure of the receivables, not a 0 either | `browser` rights |
| S5 | manager | turns a company off | its records are not counted | `unit`, `browser` rights |
| S6 | visitor | opens the link of a shared copy | the figures of that moment, no query left in it | `browser` rights |
| S7 | visitor | guesses the link | refused | `browser` rights |
| S8 | manager | revokes the link | gone | `browser` rights |
| S9 | visitor | opens it after who shared it lost the right | refused | `browser` rights |
| S10 | employee | looks for shared copies of others | none | `browser` rights |
| S11 | manager | clicks Share twice | one copy | `browser` screens |
| S12 | employee | reads, writes, copies, deletes a spreadsheet of somebody else | refused, also its changes | `unit`, `browser` rights |
| S13 | employee | opens a spreadsheet as reader | read only, a change over the API refused | `unit`, `browser` rights |
| S14 | manager | loses the right while typing | a message that says so | `browser` |
| S15 | manager of dashboards | edits and copies a dashboard | may, without being administrator | `unit` |
| S16 | everybody | opens Spreadsheets | shared ones are in the list too | `unit` |
| S17 | manager of dashboards | looks for shared copies of others | only their own, also of a dashboard they may read; the administrator finds all | `unit`, `browser` rights |
| S18 | portal user | opens Dashboards by address, asks for the figures over the API | the portal; refused | by hand |
| S19 | billing clerk | opens Receivables by age, then an invoice | the list and its total | by hand |
| S20 | employee | computes a MIS report over the API | refused | by hand |

## Making a spreadsheet

| Id | Who | Does | Expected | Runs |
|---|---|---|---|---|
| M1 | manager | New, a name with emoji, HTML and Arabic, Edit | opens, stored | `browser` sheets |
| M2 | manager | puts a pivot in a new spreadsheet | the total equals SQL | `browser` sheets |
| M3 | manager | puts a list in one, with a name that starts with = | the name as it is | `browser` sheets |
| M4 | manager | puts a graph in one | one chart | `browser` sheets |
| M5 | manager | refreshes right after that | the same spreadsheet, with it in once | `browser` sheets |
| M6 | manager | opens its address in another tab | the same spreadsheet | `browser` sheets |
| M7 | manager | goes to a record and back by the breadcrumbs | in once, and the name is in the breadcrumbs | `browser` sheets |
| M8 | manager | uploads an Excel file | numbers and formulas; texts as they are, also 00123, =1+1, 12E5, 10-12 and TRUE | `unit`, `browser` sheets |
| M9 | manager | uploads one written by another program, with its texts in the cells | the same | `unit` |
| M10 | manager | uploads an empty, half or other file | "is not an Excel file" | `unit`, `browser` sheets |
| M11 | manager | adds to an existing spreadsheet | on a new sheet, once, what was there stays | `browser` sheets |
| M12 | manager | makes a dashboard of a spreadsheet | with the last changes | `unit` |
| M13 | manager | uploads a file that is too big unpacked | a message | `unit` |

## Editing

| Id | Who | Does | Expected | Runs |
|---|---|---|---|---|
| E1 | two managers | type in the same spreadsheet at once | both have everything | `unit`, `browser` |
| E2 | two managers | type at once while the network fails | the same | `browser` |
| E3 | manager | types while a change does not reach the server | a message, sent again, stored once | `browser` |
| E4 | manager | types and the answer gets lost | stored once | `browser` |
| E5 | manager | types while the server restarts | stored after it | `browser` |
| E6 | manager | gets the connection back after a colleague typed | theirs first, then their own | `unit`, `browser` |
| E7 | manager | gets it back after the content was replaced | a message, the text stays to copy | `browser` |
| E8 | manager | leaves with changes not stored | is asked first | `browser` |
| E9 | manager | closes the browser with changes not stored | is asked first | `browser` |
| E10 | manager | is signed out while typing | a message, Try again works after signing in | `browser` |
| E11 | manager | undoes after saving | no broken spreadsheet | `unit`, `browser` |
| E12 | manager | types 1/0, a circle, an unknown function, a pivot that is not there | an error in that cell, the rest works, the same after opening again | `browser` sheets |
| E13 | manager | types HTML and a link with a script | text; nothing runs | `browser` sheets |
| E14 | manager | types 1234,5 and =SUM(A1;0,5) in Dutch | understood, and right for a colleague in English | `browser` sheets |
| E15 | manager | pastes 40,000 cells | stored; a colleague opens it in seconds | `browser` sheets |
| E16 | manager | refreshes a dashboard being edited | the same dashboard | `browser` sheets |
| E17 | manager | copies a spreadsheet, deletes the first | the copy is whole, no changes left behind | `unit`, `browser` sheets |
| E18 | manager | types in one a colleague deleted | a message | `browser` sheets |
| E19 | manager | types in one a colleague archived | stored, there after restoring | `browser` sheets |
| E20 | manager | edits on a phone | - | ✗ the editor is made for a desk, as in Odoo |

## Out of Odoo

| Id | Who | Does | Expected | Runs |
|---|---|---|---|---|
| X1 | manager | downloads a dashboard as xlsx, opens it | the same figures and tables | `browser` sheets |
| X2 | manager | has names, references and filters such as =1+1 Trading, 00123, 12E5, 3:30 PM and 12/25/2026 | texts in the shared copy and the xlsx, also after LibreOffice computed it again | `browser` sheets |
| X3 | manager | downloads a spreadsheet with a name such as / *? | a file with values and formulas | `browser` sheets |
| X4 | manager | prints each dashboard (Ctrl+P) | exactly two pages of A4 on its side, no menus | `browser` screens |
| X5 | manager | prints with the menu of the browser | the same | ✗ prints what is on the screen, menus too: Odoo prepares only Ctrl+P |

## Installing and upgrading

| Id | Who | Does | Expected | Runs |
|---|---|---|---|---|
| I1 | admin | installs with some apps | a dashboard per app that is there | `unit` |
| I2 | admin | installs an app later | its dashboard comes | `unit`, `browser` apps |
| I3 | admin | uninstalls the helpdesk | its dashboard goes, the others work | `unit`, `browser` apps |
| I4 | admin | installs it again | the dashboard is back, without errors | `browser` apps |
| I5 | admin | has another helpdesk without SLA | the version without that card | `unit` |
| I6 | admin | deletes a dashboard, upgrades | stays deleted | `unit` |
| I7 | admin | clicks Refresh dashboards, twice | the missing ones are back, once | `unit`, `browser` apps |
| I8 | manager | clicks Refresh dashboards over the API | refused | `unit` |
| I9 | admin | upgrades with a dashboard nobody changed | gets the new layout | `unit`, by hand from 19.0.1.2.1 |
| I10 | admin | upgrades with one somebody changed or is changing | left alone | `unit` |
| I11 | admin | upgrades after renaming, hiding or deleting anything | left as it is | `unit` |
| I12 | admin | starts Odoo with a dashboard nobody can read | Odoo starts | `unit` |
| I13 | admin | uninstalls and reinstalls the module itself | the dashboards are made new | `browser` apps |
| I14 | admin | updates Odoo so that a field a dashboard reads is gone | the tests fail, not the card | `unit` |
| I15 | admin | upgrades with Dutch on, after renaming a dashboard or report | the own name also in Dutch, the others get ours | `unit` |
| I16 | admin | installs or upgrades, looks at the home screen | Dashboards has our icon of now, also where an older one of ours was; one they chose or uploaded stays | `unit` |
| I18 | admin | has Invoicing without Open Accounting | no Finance dashboard; it comes with Open Accounting | `unit` |
| I19 | admin | uninstalls Quality, installs it again | Manufacturing goes on without checks, then has them again; one somebody changed is left alone | `unit`, `browser` apps |
| I20 | admin | installs OCA's contract, uninstalls it | Contracts comes by itself and goes | `browser` apps |
| I17 | admin | upgrades to 19.0.1.4.1 | the MIS reports keep the company they were made for; without one they follow the company in front | by hand from 19.0.1.4.0 |
