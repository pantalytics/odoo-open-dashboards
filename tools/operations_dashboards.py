"""Rental, manufacturing (with quality), planning, timesheets and marketing campaigns."""

from sheet import HALF_WIDTH, Dashboard

RENTED = [["state", "=", "sale"]]
RENTALS = [["pan_is_rental", "=", True]]
AWAY = RENTALS + [["pan_rental_status", "in", ["pickup", "return"]]]

TO_MAKE = [["state", "in", ["confirmed", "progress", "to_close"]]]
MADE = [["state", "=", "done"]]
CHECKED = [["state", "in", ["pass", "fail"]]]
FAILED = [["state", "=", "fail"]]
OPEN_ALERTS = [["is_closed", "=", False]]

OPEN_SHIFTS = [["resource_id", "=", False]]
WORK = [["resource_type", "!=", "material"]]

TIMESHEETS = [["project_id", "!=", False], ["pan_approval_state", "!=", "time_off"]]
TO_APPROVE = [["project_id", "!=", False], ["pan_approval_state", "=", "open"]]
APPROVED = [["project_id", "!=", False], ["pan_approval_state", "=", "approved"]]

IN_CAMPAIGN = [["state", "=", "run"], ["is_test", "=", False]]
SENT = [
    ["step_type", "in", ["mailing", "mail"]],
    ["state", "=", "done"],
    ["is_test", "=", False],
]


def rental():
    d = Dashboard("rental")
    report, order = "pan.rental.report", "sale.order"
    d.figure("Rental revenue", report, RENTED, "price", "Revenue", period="date")
    for title, status in (("Reserved", "pickup"), ("Picked-up", "return")):
        d.figure(title, order, RENTALS + [["pan_rental_status", "=", status]])
    d.figure("Late", order, RENTALS + [["pan_is_late", "=", True]])
    d.figure(
        "Open quotations",
        order,
        RENTALS + [["pan_rental_status", "in", ["draft", "sent"]]],
    )
    title = "Rental revenue by month"
    d.title("A2", title, (report, "graph", RENTED, {"group_by": ["date:month"]}))
    d.chart(
        title,
        "line",
        report,
        "price",
        "date:month",
        RENTED,
        col=0,
        row=2,
        period="date",
        menu="pan_rental.menu_report",
    )
    measures = [("price", "Revenue"), ("quantity", None)]
    products = d.pivot(
        "Top products",
        report,
        RENTED,
        measures,
        rows=["product_id"],
        sort="price",
        period="date",
    )
    customers = d.pivot(
        "Top customers",
        report,
        RENTED,
        measures,
        rows=["partner_id"],
        sort="price",
        period="date",
    )
    d.title("A18", "Top products")
    d.pivot_table("A19", products)
    d.title("E18", "Top customers")
    d.pivot_table("E19", customers)
    columns = [
        "name",
        "partner_id",
        "pan_rental_status",
        "pan_next_action_date",
        "user_id",
    ]
    away = d.list(
        "Next pick-ups and returns",
        order,
        AWAY,
        columns,
        [("pan_next_action_date", True)],
    )
    d.title("A32", "Next pick-ups and returns", (order, "list", AWAY, {}))
    d.list_table("A33", away, columns, {"pan_next_action_date": "Planned"})
    return d


def manufacturing(with_quality):
    d = Dashboard("manufacturing_quality" if with_quality else "manufacturing")
    order, check = "mrp.production", "pan.quality.check"
    done = {"period": "date_finished", "period_type": "datetime"}
    checked = {"period": "control_date", "period_type": "datetime"}
    d.figure("Orders to make", order, TO_MAKE)
    if not with_quality:
        d.figure("In progress", order, [["state", "in", ["progress", "to_close"]]])
    d.figure("Late", order, [["is_delayed", "=", True]])
    d.figure("Orders done", order, MADE, **done)
    if with_quality:
        total = d.pivot("Checks", check, CHECKED, [("__count", None)], **checked)
        failed = d.pivot("Failed checks", check, FAILED, [("__count", None)], **checked)
        key, _ = d.kpi("Failed checks", f'=PIVOT.VALUE({failed},"__count")')
        note, _ = d.kpi("Checks", f'=PIVOT.VALUE({total},"__count")')
        d.card("Failed checks", key, "checks", note)
        d.figure("Open quality alerts", "pan.quality.alert", OPEN_ALERTS)

    title = "Orders to make by status"
    d.title("A2", title, (order, "pivot", TO_MAKE, {"group_by": ["state"]}))
    d.chart(
        title,
        "bar",
        order,
        "__count",
        "state",
        TO_MAKE,
        col=0,
        row=2,
        width=HALF_WIDTH,
        menu="mrp.menu_mrp_production_action",
    )
    products = d.pivot(
        "To make",
        order,
        TO_MAKE,
        [("__count", "Orders"), ("product_uom_qty", "Quantity")],
        rows=["product_id"],
        sort="__count",
    )
    d.title("E2", "To make")
    d.pivot_table("E3", products, rows=5 if with_quality else 10)
    if with_quality:
        failures = d.pivot(
            "Failed checks",
            check,
            FAILED,
            [("__count", None)],
            rows=["product_id"],
            sort="__count",
            **checked,
        )
        d.title("E10", "Failed checks", (check, "list", FAILED, {}))
        d.pivot_table("E11", failures, rows=5)
    title = "Orders done by month"
    d.title("A18", title, (order, "graph", MADE, {"group_by": ["date_finished:month"]}))
    d.chart(
        title,
        "line",
        order,
        "__count",
        "date_finished:month",
        MADE,
        col=0,
        row=18,
        **done,
    )
    columns = ["name", "product_id", "product_qty", "state", "date_deadline", "user_id"]
    first = d.list("Orders to make", order, TO_MAKE, columns, [("date_deadline", True)])
    d.title("A34", "Orders to make", (order, "list", TO_MAKE, {}))
    d.list_table("A35", first, columns, {})
    return d


def planning():
    d = Dashboard("planning", period_default="this_month")
    shift, hours = "pan.planning.shift", "pan.planning.hours.report"
    start = {"period": "start", "period_type": "datetime"}
    total = d.pivot(
        "Planned hours",
        hours,
        [],
        [("planned_hours", None), ("contract_hours", None)],
        period="week",
    )
    planned, _ = d.kpi("Planned hours", f'=PIVOT.VALUE({total},"planned_hours")')
    contract, _ = d.kpi("Contract hours", f'=PIVOT.VALUE({total},"contract_hours")')
    d.card("Planned hours", planned)
    d.card("Contract hours", contract)
    d.figure("Open shifts", shift, OPEN_SHIFTS, **start)
    d.figure("Shifts not published", shift, [["state", "=", "draft"]], **start)

    title = "Shift hours by role"
    d.title("A2", title, (shift, "pivot", WORK, {"group_by": ["role_id"]}))
    d.chart(
        title,
        "bar",
        shift,
        "allocated_hours",
        "role_id",
        WORK,
        col=0,
        row=2,
        width=HALF_WIDTH,
        **start,
    )
    people = d.pivot(
        "By employee",
        hours,
        [],
        [("planned_hours", None), ("contract_hours", None), ("difference", None)],
        rows=["employee_id"],
        sort="planned_hours",
        period="week",
    )
    d.title("E2", "By employee")
    d.pivot_table("E3", people)
    title = "Shift hours by day"
    d.title("A18", title, (shift, "graph", WORK, {"group_by": ["start:day"]}))
    d.chart(
        title,
        "line",
        shift,
        "allocated_hours",
        "start:day",
        WORK,
        col=0,
        row=18,
        menu="pan_planning.menu_report_shifts",
        **start,
    )
    columns = ["start", "stop", "role_id", "allocated_hours", "state"]
    open_ = d.list(
        "Open shifts", shift, OPEN_SHIFTS, columns, [("start", True)], **start
    )
    d.title("A34", "Open shifts", (shift, "list", OPEN_SHIFTS, {}))
    d.list_table("A35", open_, columns, {})
    return d


def timesheets():
    d = Dashboard("timesheets")
    line = "account.analytic.line"
    hours = d.pivot(
        "Hours",
        line,
        TIMESHEETS,
        [("unit_amount", "Hours"), ("employee_id", "Employees")],
        period="date",
    )
    total, _ = d.kpi("Hours", f'=PIVOT.VALUE({hours},"unit_amount")')
    people, _ = d.kpi("Employees", f'=PIVOT.VALUE({hours},"employee_id")')
    d.card("Hours", total)
    d.figure("Approved", line, APPROVED, "unit_amount", "Hours", period="date")
    d.figure("To approve", line, TO_APPROVE, "unit_amount", "Hours", period="date")
    d.card("Employees", people)

    title = "Hours by month"
    d.title("A2", title, (line, "graph", TIMESHEETS, {"group_by": ["date:month"]}))
    d.chart(
        title,
        "line",
        line,
        "unit_amount",
        "date:month",
        TIMESHEETS,
        col=0,
        row=2,
        period="date",
        menu="hr_timesheet.timesheet_menu_report_timesheet_by_project",
    )
    for cell, table, title, field in (
        ("A18", "A19", "By project", "project_id"),
        ("E18", "E19", "By employee", "employee_id"),
    ):
        pid = d.pivot(
            title,
            line,
            TIMESHEETS,
            [("unit_amount", "Hours")],
            rows=[field],
            sort="unit_amount",
            period="date",
        )
        d.title(cell, title)
        d.pivot_table(table, pid)
    columns = ["date", "employee_id", "project_id", "unit_amount", "name"]
    oldest = d.list(
        "To approve",
        line,
        TO_APPROVE,
        columns,
        [("date", True), ("id", True)],
        period="date",
    )
    d.title("A32", "To approve", (line, "list", TO_APPROVE, {}))
    d.list_table("A33", oldest, columns, {"unit_amount": "Hours"})
    return d


def marketing():
    d = Dashboard("marketing")
    step = "automation.record.step"
    sent_in = {"period": "processed_on", "period_type": "datetime"}
    measures = [
        ("__count", "Sent"),
        ("mail_opened_on:count", "Opened"),
        ("mail_clicked_on:count", "Clicked"),
    ]
    d.figure(
        "Running campaigns", "automation.configuration", [["state", "=", "periodic"]]
    )
    d.figure("Participants in progress", "automation.record", IN_CAMPAIGN)
    total = d.pivot("Mails sent", step, SENT, measures, **sent_in)
    shown, sent = d.kpi("Mails sent", f'=PIVOT.VALUE({total},"__count")')
    d.card("Mails sent", shown)
    for title, field in (("Opened", "mail_opened_on"), ("Clicked", "mail_clicked_on")):
        pid = d.pivot(
            title, step, SENT + [[field, "!=", False]], [("__count", None)], **sent_in
        )
        _, count = d.kpi(title, f'=PIVOT.VALUE({pid},"__count")')
        d.share(title, f"{title} (%)", count, sent)

    title = "Mails sent by month"
    d.title("A2", title, (step, "graph", SENT, {"group_by": ["processed_on:month"]}))
    d.chart(
        title,
        "line",
        step,
        "__count",
        "processed_on:month",
        SENT,
        col=0,
        row=2,
        menu="pan_marketing_automation.menu_activities",
        **sent_in,
    )
    for cell, table, title, field in (
        ("A18", "A19", "By campaign", "configuration_id"),
        ("E18", "E19", "By mail", "configuration_step_id"),
    ):
        pid = d.pivot(
            title, step, SENT, measures, rows=[field], sort="__count", **sent_in
        )
        d.title(cell, title)
        d.pivot_table(table, pid)
    columns = ["name", "pan_user_id", "model_id", "company_id"]
    running = d.list(
        "Running campaigns",
        "automation.configuration",
        [["state", "=", "periodic"]],
        columns,
        [("id", False)],
    )
    d.title(
        "A32",
        "Running campaigns",
        ("automation.configuration", "list", [["state", "=", "periodic"]], {}),
    )
    d.list_table("A33", running, columns, {})
    return d
