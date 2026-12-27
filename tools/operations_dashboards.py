"""Rental, manufacturing (with quality), planning, timesheets and marketing campaigns."""

from sheet import DAY, HALF_WIDTH, MINUTE, Dashboard

RENTED = [["state", "=", "sale"]]
RENTALS = [["pan_is_rental", "=", True]]
# Not what a visitor of the website is still choosing, as in the orders of Rental.
QUOTATIONS = RENTALS + [
    ["pan_rental_status", "in", ["draft", "sent"]],
    ["pan_is_cart", "=", False],
]
AWAY = RENTALS + [["pan_rental_status", "in", ["pickup", "return"]]]

TO_MAKE = [["state", "in", ["confirmed", "progress", "to_close"]]]
MADE = [["state", "=", "done"]]
CHECKED = [["state", "in", ["pass", "fail"]]]
FAILED = [["state", "=", "fail"]]
OPEN_ALERTS = [["is_closed", "=", False]]

# From today on: nobody can take a shift of last week any more.
COMING = [["start", ">=", "today"]]
OPEN_SHIFTS = [["resource_id", "=", False]] + COMING
NOT_PUBLISHED = [["state", "=", "draft"]] + COMING
PLANNED = [["resource_type", "=", "user"]]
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
    measures = [("price", "Revenue"), ("order_id:count_distinct", "Orders")]
    rented = {"sort": "price", "period": "date"}
    products = d.pivot(
        "Product", report, RENTED, measures, rows=["product_id"], **rented
    )
    customers = d.pivot(
        "Customer", report, RENTED, measures, rows=["partner_id"], **rented
    )
    # The total of the products, and no question of its own: every one goes through
    # each day of each rental.
    revenue, _ = d.kpi("Rental revenue", f'=PIVOT.VALUE({products},"price")')
    d.card("Rental revenue", revenue)
    for title, status in (("Reserved", "pickup"), ("Picked-up", "return")):
        d.figure(title, order, RENTALS + [["pan_rental_status", "=", status]])
    d.figure("Late", order, RENTALS + [["pan_is_late", "=", True]])
    d.figure("Open quotations", order, QUOTATIONS)
    title = "Rental revenue by month"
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
    d.title("A18", "Top products")
    d.pivot_table("A19", products)
    d.title("E18", "Top customers")
    d.pivot_table("E19", customers)
    # A time needs the first column, the widest.
    columns = [
        "pan_next_action_date",
        "name",
        "partner_id",
        "pan_rental_status",
        "user_id",
    ]
    # The late ones come first by their time.
    away = d.list(
        "Pick-ups and returns",
        order,
        AWAY,
        columns,
        [("pan_next_action_date", True)],
    )
    d.title("A32", "Pick-ups and returns", (order, "list", AWAY, {}))
    d.list_table(
        "A33",
        away,
        columns,
        {"pan_next_action_date": "Planned"},
        formats={"pan_next_action_date": MINUTE},
    )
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
        "Product",
        order,
        TO_MAKE,
        [("__count", "Orders"), ("product_uom_qty", None)],
        rows=["product_id"],
        sort="__count",
    )
    d.title("E2", "To make")
    d.pivot_table("E3", products, rows=5 if with_quality else 10)
    if with_quality:
        failures = d.pivot(
            "Product",
            check,
            FAILED,
            [("__count", "Checks")],
            rows=["product_id"],
            sort="__count",
            **checked,
        )
        d.title("E10", "Failed checks", (check, "list", FAILED, {}))
        d.pivot_table("E11", failures, rows=5)
    title = "Orders done by month"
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
    d.list_table("A35", first, columns, {}, formats={"date_deadline": DAY})
    return d


def planning():
    d = Dashboard("planning", period_default="this_month")
    shift, hours = "pan.planning.shift", "pan.planning.hours.report"
    start = {"period": "start", "period_type": "datetime"}
    d.figure("Planned hours", shift, PLANNED, "allocated_hours", **start)
    d.figure("Employees", shift, PLANNED, "employee_id", **start)
    d.figure("Open shifts", shift, OPEN_SHIFTS, **start)
    d.figure("Shifts not published", shift, NOT_PUBLISHED, **start)

    title = "Shift hours by role"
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
        "Employee",
        shift,
        PLANNED,
        [("allocated_hours", "Planned hours"), ("__count", "Shifts")],
        rows=["employee_id"],
        sort="allocated_hours",
        **start,
    )
    d.title("E2", "By employee")
    d.pivot_table("E3", people, rows=7)
    # The hours of a contract are per week: beside the whole weeks, not those of a month.
    weeks = d.pivot(
        "Week",
        hours,
        [],
        [("planned_hours", None), ("contract_hours", None), ("difference", None)],
        rows=["week:week"],
        period="week",
    )
    d.title("E11", "By week")
    d.pivot_table("E12", weeks, rows=5)
    title = "Shift hours by day"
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
    columns = ["start", "role_id", "allocated_hours", "state"]
    open_ = d.list(
        "Open shifts", shift, OPEN_SHIFTS, columns, [("start", True)], **start
    )
    d.title("A34", "Open shifts", (shift, "list", OPEN_SHIFTS, {}))
    d.list_table("A35", open_, columns, {}, formats={"start": MINUTE})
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
    d.card("Employees", people)
    # All of it: the hours of December are to approve in January too.
    d.figure("To approve", line, TO_APPROVE, "unit_amount", "Hours")

    title = "Hours by month"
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
    for cell, table, title, name, field in (
        ("A18", "A19", "By project", "Project", "project_id"),
        ("E18", "E19", "By employee", "Employee", "employee_id"),
    ):
        pid = d.pivot(
            name,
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
    shown, sent = d.kpi("Sent", f'=PIVOT.VALUE({total},"__count")')
    d.card("Mails sent", shown)
    for title, field in (("Opened", "mail_opened_on"), ("Clicked", "mail_clicked_on")):
        pid = d.pivot(
            title, step, SENT + [[field, "!=", False]], [("__count", None)], **sent_in
        )
        _, count = d.kpi(title, f'=PIVOT.VALUE({pid},"__count")')
        d.share(title, f"{title} (%)", count, sent)

    title = "Mails sent by month"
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
    campaigns = d.pivot(
        "Campaign",
        step,
        SENT,
        measures,
        rows=["configuration_id"],
        sort="__count",
        **sent_in,
    )
    d.title("A18", "By campaign")
    d.pivot_table("A19", campaigns)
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
