"""The Helpdesk dashboard, with and without the SLA cards (OCA helpdesk_mgmt_sla)."""

from sheet import HALF_WIDTH, Dashboard

OPEN_TICKETS = [["stage_id.closed", "=", False]]
CLOSED_TICKETS = [["stage_id.closed", "=", True]]


def helpdesk(with_sla):
    d = Dashboard("helpdesk_sla" if with_sla else "helpdesk")
    open_ = d.pivot(
        "Open tickets", "helpdesk.ticket", OPEN_TICKETS, [("__count", "Open")]
    )
    unassigned = d.pivot(
        "Unassigned",
        "helpdesk.ticket",
        OPEN_TICKETS + [["user_id", "=", False]],
        [("__count", "Unassigned")],
    )
    new = d.pivot(
        "New tickets",
        "helpdesk.ticket",
        [],
        [("__count", "New")],
        period="create_date",
        period_type="datetime",
    )
    closed = d.pivot(
        "Closed tickets",
        "helpdesk.ticket",
        CLOSED_TICKETS,
        [("__count", "Closed")],
        period="closed_date",
        period_type="datetime",
    )
    open_cell, _ = d.kpi("Open tickets", f'=PIVOT.VALUE({open_},"__count")')
    un_cell, _ = d.kpi("Unassigned", f'=PIVOT.VALUE({unassigned},"__count")')
    new_cell, _ = d.kpi("New in period", f'=PIVOT.VALUE({new},"__count")')
    closed_cell, _ = d.kpi("Closed in period", f'=PIVOT.VALUE({closed},"__count")')
    d.card("Open tickets", open_cell, "not closed")
    d.card("Unassigned", un_cell, "open, nobody on it")
    if with_sla:
        late = d.pivot(
            "SLA breached",
            "helpdesk.ticket",
            OPEN_TICKETS + [["sla_expired", "=", True]],
            [("__count", "Breached")],
        )
        late_cell, _ = d.kpi("SLA breached", f'=PIVOT.VALUE({late},"__count")')
        d.card("SLA breached", late_cell, "open and past the SLA")
    d.card("New in period", new_cell, "created")
    d.card("Closed in period", closed_cell, "closed")

    d.title(
        "A2",
        "Open tickets by stage",
        (
            "helpdesk.ticket",
            "pivot",
            OPEN_TICKETS,
            {"group_by": ["stage_id"]},
            "Tickets",
        ),
    )
    d.chart(
        "Open tickets by stage",
        "bar",
        "helpdesk.ticket",
        "__count",
        "stage_id",
        OPEN_TICKETS,
        col=0,
        row=2,
        width=HALF_WIDTH,
    )
    teams = d.pivot(
        "Open tickets by team",
        "helpdesk.ticket",
        OPEN_TICKETS,
        [("__count", "Open")],
        rows=["team_id"],
        sort="__count",
    )
    d.title("E2", "By team")
    d.pivot_table("E3", teams, rows=6)
    priority = d.pivot(
        "Open tickets by priority",
        "helpdesk.ticket",
        OPEN_TICKETS,
        [("__count", "Open")],
        rows=["priority"],
    )
    d.title("E11", "By priority")
    d.pivot_table("E12", priority, rows=4)
    d.title(
        "A18",
        "New tickets by month",
        (
            "helpdesk.ticket",
            "graph",
            [],
            {"group_by": ["create_date:month"]},
            "Tickets",
        ),
    )
    d.chart(
        "New tickets by month",
        "line",
        "helpdesk.ticket",
        "__count",
        "create_date:month",
        [],
        col=0,
        row=18,
        period="create_date",
        period_type="datetime",
        menu="helpdesk_mgmt.helpdesk_ticket_main_menu",
    )
    oldest_domain = OPEN_TICKETS + ([["sla_expired", "=", True]] if with_sla else [])
    title = "Open tickets past their SLA" if with_sla else "Oldest open tickets"
    columns = ["number", "name", "partner_id", "team_id", "user_id", "create_date"]
    oldest = d.list(
        title, "helpdesk.ticket", oldest_domain, columns, [("create_date", True)]
    )
    d.title("A34", title, ("helpdesk.ticket", "list", oldest_domain, {}, "Tickets"))
    d.list_table("A35", oldest, columns, {"number": "Ticket", "create_date": "Opened"})
    return d
