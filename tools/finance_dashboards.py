"""Finance, for who has Open Accounting, and the contracts that invoice by themselves."""

from sheet import Dashboard

INCOME = [["kind", "=", "income"]]
EXPENSES = [["kind", "=", "expense"]]
TO_MATCH = [["is_reconciled", "=", False], ["move_id.state", "=", "posted"]]

NOW = [["is_now", "=", True], ["is_running", "=", True]]
ENDING = [["is_now", "=", True], ["is_ending", "=", True]]
LATE = [["is_now", "=", True], ["is_late", "=", True]]
BY_MONTH = [["is_running", "=", True]]


def finance():
    d = Dashboard("finance")
    profit, payable = "pan.dashboards.profit", "pan.dashboards.payable"
    d.figure("Income", profit, INCOME, "amount", period="date")
    d.figure("Expenses", profit, EXPENSES, "amount", period="date")
    d.figure("Result", profit, [], "result", period="date")
    bills = d.pivot(
        "Bills to pay",
        payable,
        [],
        [("amount_residual", "To pay"), ("amount_overdue", "Overdue")],
    )
    to_pay, _ = d.kpi("Bills to pay", f'=PIVOT.VALUE({bills},"amount_residual")')
    late, _ = d.kpi("Overdue", f'=PIVOT.VALUE({bills},"amount_overdue")')
    d.card("Bills to pay", to_pay, "overdue", late)
    d.figure("Transactions to match", "account.bank.statement.line", TO_MATCH)

    title = "Income and expenses by month"
    d.title("A2", title, (profit, "graph", [], {"group_by": ["date:month", "kind"]}))
    d.chart(
        title,
        "bar",
        profit,
        "amount",
        ["date:month", "kind"],
        [],
        col=0,
        row=2,
        period="date",
    )
    expenses = d.pivot(
        "Largest expenses",
        profit,
        EXPENSES,
        [("amount", "Expenses")],
        rows=["account_id"],
        sort="amount",
        period="date",
    )
    d.title("A18", "Largest expenses")
    d.pivot_table("A19", expenses)
    due = d.pivot(
        "Bills to pay",
        payable,
        [],
        [("amount_residual", "To pay"), ("__count", None)],
        rows=["due"],
    )
    d.title("E18", "Bills by due date")
    d.pivot_table("E19", due, rows=4)
    columns = ["move_id", "partner_id", "date_due", "amount_residual"]
    first = d.list(
        "Bills to pay", payable, [], columns, [("date_due", True), ("id", True)]
    )
    d.title("A32", "Bills to pay", (payable, "list", [], {}))
    d.list_table(
        "A33", first, columns, {"move_id": "Bill", "amount_residual": "To pay"}
    )
    return d


def contracts():
    d = Dashboard("contracts", period_label=None)
    model = "pan.dashboards.recurring"
    now = d.pivot(
        "Revenue per month",
        model,
        NOW,
        [("amount", "Per month"), ("contract_id", "Contracts")],
    )
    amount, per_month = d.kpi("Revenue per month", f'=PIVOT.VALUE({now},"amount")')
    year, _ = d.kpi("Revenue per year", f'=PIVOT.VALUE({now},"amount")*12')
    running, _ = d.kpi("Running contracts", f'=PIVOT.VALUE({now},"contract_id")')
    d.card("Revenue per month", amount)
    d.card("Revenue per year", year)
    d.card("Running contracts", running)
    d.figure("Ending within 30 days", model, ENDING, "contract_id", "Contracts")
    d.figure("Invoice late", model, LATE, "contract_id", "Contracts")

    title = "Revenue per month, last 12 months"
    d.title("A2", title, (model, "graph", BY_MONTH, {"group_by": ["date:month"]}))
    d.chart(title, "line", model, "amount", "date:month", BY_MONTH, col=0, row=2)
    measures = [("amount", "Per month"), ("contract_id", "Contracts")]
    customers = d.pivot(
        "Top customers", model, NOW, measures, rows=["partner_id"], sort="amount"
    )
    products = d.pivot(
        "Top products", model, NOW, measures, rows=["product_id"], sort="amount"
    )
    d.title("A18", "Top customers")
    d.pivot_table("A19", customers)
    d.title("E18", "Top products")
    d.pivot_table("E19", products)
    columns = ["contract_id", "partner_id", "date_end", "product_id", "amount"]
    ending = d.list(
        "Ending within 30 days",
        model,
        ENDING,
        columns,
        [("date_end", True), ("id", True)],
    )
    d.title("A32", "Ending within 30 days", (model, "list", ENDING, {}))
    d.list_table(
        "A33", ending, columns, {"contract_id": "Contract", "amount": "Per month"}
    )
    return d
