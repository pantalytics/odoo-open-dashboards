# Runs in an Odoo shell (tools/e2e/lib.cjs). Random records, the same at every
# run, in two companies of its own: E2E Dollar (USD) and E2E Euro (EUR), with
# orders, invoices and quotations in both currencies. Users, password = login:
#   e2e_boss   manages every app that has a dashboard, both companies, Auckland
#   e2e_dutch  the same in Dutch notation, Amsterdam
#   e2e_plain  an employee without any app
#   e2e_keeper manages dashboards and sales, no invoicing
#   e2e_seller sees only their own orders and opportunities
import random
from datetime import datetime, time, timedelta

from odoo import Command, fields

if env["res.users"].search([("login", "=", "e2e_boss")]):
    print("E2E-DATA-READY")
else:
    rnd = random.Random(20261223)
    env = env(context=dict(env.context, tracking_disable=True, mail_notrack=True))
    usd, eur = env.ref("base.USD"), env.ref("base.EUR")
    (usd | eur).active = True
    today = fields.Date.today()

    dollar = env["res.company"].create({"name": "E2E Dollar", "currency_id": usd.id})
    euro = env["res.company"].create({"name": "E2E Euro", "currency_id": eur.id})
    Rate = env["res.currency.rate"]
    for company, currency, rate in ((dollar, eur, 0.8), (euro, usd, 1.25)):
        for back, factor in ((800, 1.0), (200, 1.1), (20, 1.05)):
            Rate.create(
                {
                    "company_id": company.id,
                    "currency_id": currency.id,
                    "name": today - timedelta(days=back),
                    "rate": rate * factor,
                }
            )

    def refs(*names):
        return [g.id for g in map(lambda n: env.ref(n, False), names) if g]

    managers = refs(
        "base.group_user",
        "sales_team.group_sale_manager",
        "account.group_account_manager",
        "helpdesk_mgmt.group_helpdesk_manager",
        "purchase.group_purchase_user",
        "mrp.group_mrp_manager",
        "pan_planning.group_planner",
        "hr_timesheet.group_hr_timesheet_approver",
        "mass_mailing.group_mass_mailing_user",
        "spreadsheet_oca.group_user",
        "base.group_multi_company",
        "base.group_multi_currency",
        "base.group_allow_export",
    )
    both = [Command.set([dollar.id, euro.id])]
    Users = env["res.users"].with_context(no_reset_password=True)

    def person(login, groups, **vals):
        return Users.create(
            {
                "name": login.replace("_", " ").title(),
                "login": login,
                "password": login,
                "email": f"{login}@example.com",
                "company_id": dollar.id,
                "company_ids": both,
                "group_ids": [Command.set(groups)],
                "notification_type": "inbox",
                **vals,
            }
        )

    person(
        "e2e_keeper",
        refs(
            "base.group_user",
            "sales_team.group_sale_manager",
            "spreadsheet_dashboard.group_dashboard_manager",
        ),
    )
    boss = person("e2e_boss", managers, tz="Pacific/Auckland")
    env["base.language.install"].create(
        {
            "lang_ids": [
                Command.set(
                    env["res.lang"]
                    .with_context(active_test=False)
                    .search([("code", "=", "nl_NL")])
                    .ids
                )
            ]
        }
    ).lang_install()
    person("e2e_dutch", managers, tz="Europe/Amsterdam", lang="nl_NL")
    person("e2e_plain", refs("base.group_user", "spreadsheet_oca.group_user"))
    seller = person(
        "e2e_seller",
        refs(
            "base.group_user",
            "sales_team.group_sale_salesman",
            "spreadsheet_oca.group_user",
        ),
    )
    env.cr.commit()

    for company, chart in ((dollar, "generic_coa"), (euro, "generic_coa")):
        env["account.chart.template"].try_loading(chart, company, install_demo=False)
        company.currency_id = usd if company == dollar else eur
        if not company.resource_calendar_id:
            company.resource_calendar_id = env["resource.calendar"].create(
                {"name": f"{company.name} hours", "company_id": company.id}
            )
    env.cr.commit()

    names = [
        "Anna & Zn <b>BV</b>",
        "Zoë Ünlü 🚀",
        "=1+1 Trading",
        "شركة النور",
        "Plain Ltd",
        "Long " + "x" * 120,
    ]
    partners = env["res.partner"].create(
        [{"name": n, "is_company": True} for n in names]
    )
    child = env["res.partner"].create({"name": "Buyer", "parent_id": partners[4].id})
    customers = list(partners) + [child]
    products = env["product.product"].create(
        [
            {
                "name": f"E2E product {i}",
                "type": "service",
                "list_price": 10 * i,
                "taxes_id": False,
            }
            for i in range(1, 14)
        ]
    )

    def moment():
        """In the last 430 days, often within hours of the end of a month."""
        day = today - timedelta(days=rnd.randint(0, 430))
        if rnd.random() < 0.3:
            day = day.replace(day=1)
        return datetime.combine(
            day, time(rnd.choice([0, 5, 11, 12, 23]), rnd.randint(0, 59))
        )

    for company in (dollar, euro):
        cenv = env(
            user=boss.id, context=dict(env.context, allowed_company_ids=[company.id])
        )
        lists = {
            c: env["product.pricelist"].create(
                {"name": f"E2E {c.name}", "currency_id": c.id, "company_id": company.id}
            )
            for c in (usd, eur)
        }
        for i in range(70):
            currency = rnd.choice([usd, eur, company.currency_id])
            lines = [
                Command.create(
                    {
                        "product_id": rnd.choice(products).id,
                        "product_uom_qty": rnd.randint(1, 9),
                        "price_unit": round(rnd.uniform(1, 900), 2),
                        "discount": rnd.choice([0, 0, 0, 10]),
                        "tax_ids": False,
                    }
                )
                for _ in range(rnd.randint(1, 4))
            ]
            order = cenv["sale.order"].create(
                {
                    "partner_id": rnd.choice(customers).id,
                    "pricelist_id": lists[currency].id,
                    "date_order": moment(),
                    "user_id": rnd.choice([boss, seller]).id,
                    "company_id": company.id,
                    "order_line": lines,
                }
            )
            state = rnd.choice(["draft", "sent", "sale", "sale", "sale", "cancel"])
            when = order.date_order
            order.write({"state": state})
            order.write({"date_order": when})
        env.cr.commit()

        if "purchase.order" in env:
            if "stock.warehouse" in env and not env["stock.warehouse"].search(
                [("company_id", "=", company.id)]
            ):
                env["stock.warehouse"].create(
                    {
                        "name": company.name,
                        "code": company.currency_id.name,
                        "company_id": company.id,
                    }
                )
            for i in range(12):
                purchase = cenv["purchase.order"].create(
                    {
                        "partner_id": rnd.choice(customers).id,
                        "currency_id": rnd.choice([usd, eur]).id,
                        "company_id": company.id,
                        "order_line": [
                            Command.create(
                                {
                                    "product_id": rnd.choice(products).id,
                                    "product_qty": rnd.randint(1, 9),
                                    "price_unit": round(rnd.uniform(1, 900), 2),
                                    "tax_ids": False,
                                }
                            )
                        ],
                    }
                )
                purchase.button_confirm()
            env.cr.commit()

        for i in range(80):
            kind = rnd.choice(
                ["out_invoice"] * 5 + ["out_refund", "in_invoice", "out_receipt"]
            )
            day = today - timedelta(days=rnd.randint(0, 430))
            move = cenv["account.move"].create(
                {
                    "move_type": kind,
                    "partner_id": rnd.choice(customers).id,
                    "currency_id": rnd.choice([usd, eur, company.currency_id]).id,
                    "invoice_date": day,
                    "invoice_date_due": day
                    + timedelta(days=rnd.choice([0, 14, 30, 60])),
                    "invoice_payment_term_id": False,
                    "company_id": company.id,
                    "invoice_line_ids": [
                        Command.create(
                            {
                                "product_id": rnd.choice(products).id,
                                "quantity": rnd.randint(1, 5),
                                "price_unit": round(rnd.uniform(1, 900), 2),
                                "tax_ids": False,
                            }
                        )
                    ],
                }
            )
            if rnd.random() < 0.85:
                move.action_post()
                if kind in ("out_invoice", "in_invoice") and rnd.random() < 0.5:
                    pay = (
                        cenv["account.payment.register"]
                        .with_context(active_model="account.move", active_ids=move.ids)
                        .create({"payment_date": min(day + timedelta(days=20), today)})
                    )
                    if rnd.random() < 0.4:
                        pay.amount = round(pay.amount / 3, 2)
                    pay.action_create_payments()
        env.cr.commit()

        # Money in the bank, and money under way to it.
        bank = env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", company.id)], limit=1
        )
        transit = (
            env["account.account"]
            .with_company(company)
            .create(
                {
                    "name": "E2E in transit",
                    "code": "E2E101",
                    "account_type": "asset_current",
                    "reconcile": True,
                    "company_ids": [Command.set(company.ids)],
                }
            )
        )
        bank.inbound_payment_method_line_ids[:1].payment_account_id = transit
        equity = (
            env["account.account"]
            .with_company(company)
            .search(
                [("account_type", "=", "equity"), ("company_ids", "in", company.ids)],
                limit=1,
            )
        )
        for account, amount in ((bank.default_account_id, 5000.5), (transit, 700.25)):
            cenv["account.move"].create(
                {
                    "journal_id": env["account.journal"]
                    .search(
                        [("type", "=", "general"), ("company_id", "=", company.id)],
                        limit=1,
                    )
                    .id,
                    "date": today - timedelta(days=40),
                    "line_ids": [
                        Command.create(
                            {"account_id": account.id, "debit": amount, "credit": 0}
                        ),
                        Command.create(
                            {"account_id": equity.id, "debit": 0, "credit": amount}
                        ),
                    ],
                }
            ).action_post()

        if "crm.lead" in env:
            stages = env["crm.stage"].search([("is_won", "=", False)])
            for i in range(50):
                lead = cenv["crm.lead"].create(
                    {
                        "name": f"E2E chance {i} {rnd.choice(names)}",
                        "type": rnd.choice(["opportunity"] * 5 + ["lead"]),
                        "expected_revenue": round(rnd.uniform(0, 9000), 2),
                        "probability": rnd.choice([10, 33.3, 50]),
                        "partner_id": rnd.choice(customers).id,
                        "user_id": rnd.choice([boss, seller]).id,
                        "stage_id": rnd.choice(stages).id,
                        "company_id": company.id,
                    }
                )
                fate = rnd.random()
                if fate < 0.3:
                    lead.action_set_won()
                    lead.flush_recordset()
                    env.cr.execute(
                        "UPDATE crm_lead SET date_closed=%s WHERE id=%s",
                        [moment(), lead.id],
                    )
                    lead.invalidate_recordset()
                elif fate < 0.5:
                    lead.action_set_lost()
            env.cr.commit()

        if "helpdesk.ticket" in env:
            open_ = env["helpdesk.ticket.stage"].search([("closed", "=", False)])
            closed = env["helpdesk.ticket.stage"].search([("closed", "=", True)])
            sla = "helpdesk.ticket.sla" in env and env["helpdesk.sla"].create(
                {
                    "name": "E2E SLA",
                    "days": 1,
                    "company_id": company.id,
                    "domain": "[('id', '=', 0)]",
                }
            )
            team = env["helpdesk.ticket.team"].create(
                {"name": f"{company.name} team", "company_id": company.id}
            )
            if sla and not team.resource_calendar_id:
                team.resource_calendar_id = company.resource_calendar_id
            for i in range(50):
                ticket = cenv["helpdesk.ticket"].create(
                    {
                        "name": f"E2E ticket {i} {rnd.choice(names)}",
                        "description": "x",
                        "priority": rnd.choice(["0", "1", "2", "3"]),
                        "user_id": rnd.choice([False, boss.id]),
                        "stage_id": rnd.choice(open_).id,
                        "team_id": team.id,
                        "company_id": company.id,
                    }
                )
                made = moment()
                shut = None
                if rnd.random() < 0.4:
                    ticket.stage_id = rnd.choice(closed)
                    shut = made + timedelta(days=rnd.randint(0, 40))
                ticket.flush_recordset()
                env.cr.execute(
                    "UPDATE helpdesk_ticket SET create_date=%s, closed_date=%s WHERE id=%s",
                    [made, shut, ticket.id],
                )
                ticket.invalidate_recordset()
                if sla and rnd.random() < 0.6:
                    line = env["helpdesk.ticket.sla"].create(
                        {"ticket_id": ticket.id, "sla_id": sla.id}
                    )
                    line.flush_recordset()
                    env.cr.execute(
                        "UPDATE helpdesk_ticket_sla SET state=%s, deadline=%s WHERE id=%s",
                        [
                            rnd.choice(
                                [
                                    "in_progress",
                                    "in_progress",
                                    "expired",
                                    "accomplished",
                                ]
                            ),
                            datetime.combine(today, time())
                            + timedelta(days=rnd.choice([-9, -1, 5])),
                            line.id,
                        ],
                    )
                    line.invalidate_recordset()
            env.cr.commit()
    # A shell does not tell the running Odoo what to read again, such as languages.
    env.registry.signal_changes()
    print("E2E-DATA-READY")
