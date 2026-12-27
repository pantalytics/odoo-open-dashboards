#!/usr/bin/env python3
"""Write the management dashboards to pan_dashboards/data/dashboards/.

The JSON files are generated: change this file, run it, commit both.
`pan_dashboards/tests/test_dashboard_files.py` checks every model, field and
measure the files name against a real registry, and that the committed files
are what this script writes.

    python3 tools/build_dashboards.py          # write the files
    python3 tools/build_dashboards.py --check  # fail if a file is stale
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from finance_dashboards import contracts, finance  # noqa: E402
from helpdesk_dashboard import helpdesk  # noqa: E402
from operations_dashboards import (  # noqa: E402
    manufacturing,
    marketing,
    planning,
    rental,
    timesheets,
)
from sheet import HALF_WIDTH, Dashboard, ratio  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "pan_dashboards" / "data" / "dashboards"

CONFIRMED_SALES = [["state", "=", "sale"]]
OPEN_QUOTATIONS = [["state", "in", ["draft", "sent"]]]
CUSTOMER_INVOICES = [
    ["state", "=", "posted"],
    ["move_type", "in", ["out_invoice", "out_refund"]],
]
OVERDUE = [["age_bucket", "!=", "not_due"], ["amount_residual", ">", 0]]
# The bank, and the payments registered but not yet on a bank statement
# (Outstanding Receipts and Payments): without them the cash card drops on
# the day a customer pays.
CASH = [
    ["parent_state", "=", "posted"],
    "|",
    ["account_id.account_type", "=", "asset_cash"],
    ["account_id.pan_in_transit", "=", True],
]
OPEN_OPPORTUNITIES = [["type", "=", "opportunity"], ["won_status", "=", "pending"]]
WON = [["type", "=", "opportunity"], ["won_status", "=", "won"]]


def sales():
    d = Dashboard("sales")
    orders = d.pivot(
        "Revenue",
        "sale.report",
        CONFIRMED_SALES,
        [("price_subtotal", "Revenue"), ("order_reference", "Orders")],
        period="date",
        period_type="datetime",
    )
    quotes = d.pivot(
        "Open quotations",
        "sale.order",
        OPEN_QUOTATIONS,
        [("amount_untaxed", None), ("__count", None)],
    )
    revenue, rev = d.kpi("Revenue", f'=PIVOT.VALUE({orders},"price_subtotal")')
    count, cnt = d.kpi("Orders", f'=PIVOT.VALUE({orders},"order_reference")')
    average, _ = d.kpi("Average order", ratio(rev, cnt))
    open_amount, _ = d.kpi(
        "Open quotations", f'=PIVOT.VALUE({quotes},"amount_untaxed")'
    )
    open_count, _ = d.kpi(
        "Open quotations (count)", f'=PIVOT.VALUE({quotes},"__count")'
    )
    d.card("Revenue", revenue)
    d.card("Orders", count)
    d.card("Average order", average)
    d.card("Open quotations", open_amount, "quotations", open_count)

    d.title(
        "A2",
        "Revenue by month",
        (
            "sale.report",
            "graph",
            CONFIRMED_SALES,
            {"group_by": ["date:month"]},
        ),
    )
    d.chart(
        "Revenue by month",
        "line",
        "sale.report",
        "price_subtotal",
        "date:month",
        CONFIRMED_SALES,
        col=0,
        row=2,
        period="date",
        period_type="datetime",
        menu="sale.menu_reporting_sales",
    )
    top = d.pivot(
        "Top customers",
        "sale.report",
        CONFIRMED_SALES + [["partner_id", "!=", False]],
        [("price_subtotal", "Revenue"), ("order_reference", "Orders")],
        rows=["partner_id"],
        sort="price_subtotal",
        period="date",
        period_type="datetime",
    )
    products = d.pivot(
        "Top products",
        "sale.report",
        CONFIRMED_SALES + [["product_id", "!=", False]],
        [("price_subtotal", "Revenue"), ("product_uom_qty", None)],
        rows=["product_id"],
        sort="price_subtotal",
        period="date",
        period_type="datetime",
    )
    d.title("A18", "Top customers")
    d.pivot_table("A19", top)
    d.title("E18", "Top products")
    d.pivot_table("E19", products)
    quotations = d.list(
        "Open quotations",
        "sale.order",
        OPEN_QUOTATIONS,
        ["name", "partner_id", "user_id", "validity_date", "amount_untaxed"],
        [("amount_untaxed", False)],
    )
    d.title(
        "A32",
        "Open quotations",
        ("sale.order", "list", OPEN_QUOTATIONS, {}),
    )
    d.list_table(
        "A33",
        quotations,
        ["name", "partner_id", "user_id", "validity_date", "amount_untaxed"],
        {"amount_untaxed": "Untaxed"},
    )
    return d


def receivables():
    d = Dashboard("receivables")
    cash = d.pivot("Cash and bank", "account.move.line", CASH, [("balance", None)])
    dso = d.pivot(
        "DSO",
        "pan.dashboards.dso",
        [],
        [
            ("open_receivable", None),
            ("invoiced_last_90_days", None),
        ],
    )
    open_ = d.pivot(
        "Open receivables",
        "pan.dashboards.receivable",
        [],
        [("amount_residual", "Open"), ("amount_overdue", "Overdue")],
    )
    open_cell, owed = d.kpi(
        "Open receivables", f'=PIVOT.VALUE({open_},"amount_residual")'
    )
    # Who may read orders but no receivables gets no error on journal items but
    # nothing: an error here too, not 0 as if the bank is empty.
    _, balance = d.kpi("Cash", f'=PIVOT.VALUE({cash},"balance")')
    cash_cell, _ = d.kpi("Cash and bank", f"=IFERROR({balance}+0*{owed}, {owed})")
    overdue_cell, _ = d.kpi("Overdue", f'=PIVOT.VALUE({open_},"amount_overdue")')
    # Each in a cell of its own, so that the card opens them.
    _, owed_now = d.kpi(
        "Receivable of the DSO", f'=PIVOT.VALUE({dso},"open_receivable")'
    )
    _, invoiced = d.kpi(
        "Invoiced, last 90 days", f'=PIVOT.VALUE({dso},"invoiced_last_90_days")'
    )
    days = ratio(owed_now, invoiced, "=ROUND({}*90)")
    dso_cell, dso_raw = d.kpi("DSO (days)", days)
    d.data_cells[dso_cell.split("!")[1]] = f'=CONCATENATE({dso_raw}, _t(" days"))'
    d.card("Cash and bank", cash_cell)
    d.card("Open receivables", open_cell)
    d.card("Overdue", overdue_cell)
    d.card("DSO", dso_cell)

    d.title(
        "A2",
        "Receivables by age",
        (
            "pan.dashboards.receivable",
            "pivot",
            [],
            {"group_by": ["age_bucket"]},
        ),
    )
    d.chart(
        "Open receivables by age",
        "bar",
        "pan.dashboards.receivable",
        "amount_residual",
        "age_bucket",
        [],
        col=0,
        row=2,
        width=HALF_WIDTH,
    )
    debtors = d.pivot(
        "Top debtors",
        "pan.dashboards.receivable",
        [],
        [("amount_residual", "Open"), ("amount_overdue", "Overdue")],
        rows=["partner_id"],
        sort="amount_residual",
    )
    d.title("E2", "Top debtors")
    d.pivot_table("E3", debtors)
    d.title(
        "A18",
        "Invoiced by month",
        (
            "account.invoice.report",
            "graph",
            CUSTOMER_INVOICES,
            {"group_by": ["invoice_date:month"]},
        ),
    )
    d.chart(
        "Invoiced by month",
        "line",
        "account.invoice.report",
        "price_subtotal",
        "invoice_date:month",
        CUSTOMER_INVOICES,
        col=0,
        row=18,
        period="invoice_date",
        menu="account.menu_action_account_invoice_report_all",
    )
    overdue = d.list(
        "Overdue invoices",
        "pan.dashboards.receivable",
        OVERDUE,
        ["move_id", "partner_id", "date_due", "days_overdue", "amount_residual"],
        [("days_overdue", False)],
    )
    d.title(
        "A34",
        "Overdue invoices",
        ("pan.dashboards.receivable", "list", OVERDUE, {}),
    )
    d.list_table(
        "A35",
        overdue,
        ["move_id", "partner_id", "date_due", "days_overdue", "amount_residual"],
        {"move_id": "Invoice", "days_overdue": "Days late", "amount_residual": "Open"},
    )
    return d


def crm():
    d = Dashboard("crm")
    pipe = d.pivot(
        "Pipeline",
        "crm.lead",
        OPEN_OPPORTUNITIES,
        [
            ("expected_revenue", "Expected"),
            ("prorated_revenue", "Weighted pipeline"),
            ("__count", None),
        ],
    )
    won = d.pivot(
        "Won",
        "crm.lead",
        WON,
        [("expected_revenue", "Won"), ("__count", None)],
        period="date_closed",
        period_type="datetime",
    )
    expected, _ = d.kpi("Pipeline", f'=PIVOT.VALUE({pipe},"expected_revenue")')
    weighted, _ = d.kpi("Weighted pipeline", f'=PIVOT.VALUE({pipe},"prorated_revenue")')
    count, _ = d.kpi("Open opportunities", f'=PIVOT.VALUE({pipe},"__count")')
    won_cell, _ = d.kpi("Won", f'=PIVOT.VALUE({won},"expected_revenue")')
    won_count, _ = d.kpi("Won deals", f'=PIVOT.VALUE({won},"__count")')
    d.card("Pipeline", expected)
    d.card("Weighted pipeline", weighted)
    d.card("Open opportunities", count)
    d.card("Won", won_cell, "deals won", won_count)

    d.title(
        "A2",
        "Pipeline by stage",
        (
            "crm.lead",
            "pivot",
            OPEN_OPPORTUNITIES,
            {"group_by": ["stage_id"]},
        ),
    )
    d.chart(
        "Expected revenue by stage",
        "bar",
        "crm.lead",
        "expected_revenue",
        "stage_id",
        OPEN_OPPORTUNITIES,
        col=0,
        row=2,
        width=HALF_WIDTH,
        menu="crm.menu_crm_opportunities",
    )
    stages = d.pivot(
        "Stages",
        "crm.lead",
        OPEN_OPPORTUNITIES,
        [
            ("expected_revenue", "Expected"),
            ("prorated_revenue", "Weighted pipeline"),
            ("__count", None),
        ],
        rows=["stage_id"],
    )
    d.title("E2", "Stages")
    d.pivot_table("E3", stages)
    sellers = d.pivot(
        "Salespeople",
        "crm.lead",
        OPEN_OPPORTUNITIES,
        [("expected_revenue", "Expected"), ("prorated_revenue", "Weighted pipeline")],
        rows=["user_id"],
        sort="expected_revenue",
    )
    d.title("E12", "Salespeople")
    d.pivot_table("E13", sellers, rows=6)
    d.title(
        "A20",
        "Won by month",
        (
            "crm.lead",
            "graph",
            WON,
            {"group_by": ["date_closed:month"]},
        ),
    )
    d.chart(
        "Won revenue by month",
        "line",
        "crm.lead",
        "expected_revenue",
        "date_closed:month",
        WON,
        col=0,
        row=20,
        period="date_closed",
        period_type="datetime",
    )
    biggest = d.list(
        "Biggest open opportunities",
        "crm.lead",
        OPEN_OPPORTUNITIES,
        ["name", "partner_id", "stage_id", "user_id", "expected_revenue"],
        [("expected_revenue", False)],
    )
    d.title(
        "A36",
        "Biggest open opportunities",
        ("crm.lead", "list", OPEN_OPPORTUNITIES, {}),
    )
    d.list_table(
        "A37",
        biggest,
        ["name", "partner_id", "stage_id", "user_id", "expected_revenue"],
        {"name": "Opportunity", "expected_revenue": "Expected"},
    )
    return d


FILES = {
    "sales_dashboard.json": sales,
    "receivables_dashboard.json": receivables,
    "crm_dashboard.json": crm,
    "finance_dashboard.json": finance,
    "contracts_dashboard.json": contracts,
    "rental_dashboard.json": rental,
    "helpdesk_dashboard.json": lambda: helpdesk(False),
    "helpdesk_sla_dashboard.json": lambda: helpdesk(True),
    "manufacturing_dashboard.json": lambda: manufacturing(False),
    "manufacturing_quality_dashboard.json": lambda: manufacturing(True),
    "planning_dashboard.json": planning,
    "timesheets_dashboard.json": timesheets,
    "marketing_dashboard.json": marketing,
}


def main(argv):
    check = "--check" in argv
    OUT.mkdir(parents=True, exist_ok=True)
    stale = []
    for name, build in FILES.items():
        text = build().json()
        path = OUT / name
        if check:
            if not path.exists() or path.read_text() != text:
                stale.append(name)
        else:
            path.write_text(text)
    if stale:
        print(
            "Stale dashboard files, run tools/build_dashboards.py: " + ", ".join(stale)
        )
        return 1
    print("Dashboards " + ("up to date" if check else f"written to {OUT}"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
