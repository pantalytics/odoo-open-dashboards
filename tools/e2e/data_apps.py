# Runs after data.py, in the same Odoo shell: random records of the other apps that
# have a dashboard, for the same two companies. Each part only when its app is there.
import random
from datetime import datetime, time, timedelta

from odoo import Command, fields

MARK = "E2E apps"
if env["res.partner"].search([("name", "=", MARK)]):
    print("E2E-APPS-READY")
else:
    rnd = random.Random(20261227)
    env = env(context=dict(env.context, tracking_disable=True, mail_notrack=True))
    today = fields.Date.today()
    midnight = datetime.combine(today, time())
    companies = env["res.company"].search([("name", "in", ["E2E Dollar", "E2E Euro"])])
    boss = env["res.users"].search([("login", "=", "e2e_boss")])
    names = [
        "Anna & Zn <b>BV</b>",
        "Zoë Ünlü 🚀",
        "=1+1 Trading",
        "شركة النور",
        "Plain Ltd",
    ]
    customers = env["res.partner"].search([("name", "in", names)])
    products = env["product.product"].search([("name", "like", "E2E product")])

    def has(module):
        return module in env.registry._init_modules

    def moment(back=430, ahead=0):
        """Often within hours of the end of a month."""
        day = today + timedelta(days=rnd.randint(-back, ahead))
        if rnd.random() < 0.3:
            day = day.replace(day=1)
        return datetime.combine(
            day, time(rnd.choice([0, 5, 11, 12, 23]), rnd.randint(0, 59))
        )

    def put(record, **values):
        """In the database itself: a day in the past the app would not take."""
        record.flush_recordset()
        for name, value in values.items():
            env.cr.execute(
                f"UPDATE {record._table} SET {name} = %s WHERE id = %s",
                [value, record.id],
            )
        record.invalidate_recordset()

    people = {}
    if "hr.employee" in env:
        for company in companies:
            people[company] = env["hr.employee"].create(
                [
                    {
                        "name": f"{company.name} {name}",
                        "company_id": company.id,
                        "resource_calendar_id": company.resource_calendar_id.id,
                    }
                    for name in ("Ann", "Bob", "Cas")
                ]
            )

    for company in companies:
        cenv = env(
            user=boss.id, context=dict(env.context, allowed_company_ids=[company.id])
        )

        # Bills nobody paid, costs without a bill, transactions of the bank.
        journal = env["account.journal"].search(
            [("type", "=", "general"), ("company_id", "=", company.id)], limit=1
        )
        costs = (
            env["account.account"]
            .with_company(company)
            .search(
                [("account_type", "=", "expense"), ("company_ids", "in", company.ids)],
                limit=6,
            )
        )
        bank = env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", company.id)], limit=1
        )
        for _i in range(25):
            amount = round(rnd.uniform(1, 900), 2)
            entry = cenv["account.move"].create(
                {
                    "journal_id": journal.id,
                    "date": today - timedelta(days=rnd.randint(0, 430)),
                    "line_ids": [
                        Command.create(
                            {"account_id": rnd.choice(costs).id, "debit": amount}
                        ),
                        Command.create(
                            {
                                "account_id": bank.default_account_id.id,
                                "credit": amount,
                            }
                        ),
                    ],
                }
            )
            if rnd.random() < 0.85:
                entry.action_post()
        for i in range(14):
            cenv["account.bank.statement.line"].create(
                {
                    "journal_id": bank.id,
                    "date": today - timedelta(days=i),
                    "payment_ref": f"E2E {i}",
                    "amount": round(rnd.uniform(-400, 400), 2),
                    **({"counterpart_account_id": costs[0].id} if i % 3 == 0 else {}),
                }
            )
        for _i in range(12):
            day = today - timedelta(days=rnd.randint(0, 90))
            cenv["account.move"].create(
                {
                    "move_type": rnd.choice(["in_invoice"] * 5 + ["in_refund"]),
                    "partner_id": rnd.choice(customers).id,
                    "currency_id": rnd.choice(companies).currency_id.id,
                    "invoice_date": day,
                    "invoice_date_due": day + timedelta(days=rnd.choice([0, 30, 95])),
                    "invoice_payment_term_id": False,
                    "company_id": company.id,
                    "invoice_line_ids": [
                        Command.create(
                            {
                                "product_id": rnd.choice(products).id,
                                "price_unit": round(rnd.uniform(1, 900), 2),
                                "tax_ids": False,
                            }
                        )
                    ],
                }
            ).action_post()
        env.cr.commit()

        if has("contract"):
            for i in range(25):
                start = today - timedelta(days=rnd.randint(-20, 500))
                end = rnd.choice([False, today + timedelta(days=rnd.randint(-60, 60))])
                if end and end < start:
                    end = start + timedelta(days=20)
                contract = cenv["contract.contract"].create(
                    {
                        "name": f"E2E contract {i}",
                        "partner_id": rnd.choice(customers).id,
                        "company_id": company.id,
                        "contract_type": rnd.choice(["sale"] * 6 + ["purchase"]),
                        "line_recurrence": True,
                        "contract_line_ids": [
                            Command.create(
                                {
                                    "product_id": products[n].id,
                                    "name": products[n].name,
                                    "quantity": rnd.randint(1, 4),
                                    "price_unit": round(rnd.uniform(5, 300), 2),
                                    "recurring_interval": rnd.choice([1, 1, 3]),
                                    "recurring_rule_type": rnd.choice(
                                        ["monthly", "monthly", "yearly"]
                                    ),
                                    "date_start": start,
                                    "date_end": end,
                                }
                            )
                            for n in rnd.sample(range(len(products)), rnd.randint(1, 2))
                        ],
                    }
                )
                for line in contract.contract_line_ids:
                    if rnd.random() < 0.7:
                        put(line, recurring_next_date=today + timedelta(days=9))
                    if rnd.random() < 0.1:
                        put(line, is_canceled=True)
            env.cr.commit()

        if has("mrp"):
            if not env["stock.warehouse"].search([("company_id", "=", company.id)]):
                env["stock.warehouse"].create(
                    {
                        "name": company.name,
                        "code": company.currency_id.name,
                        "company_id": company.id,
                    }
                )
            goods = env["product.product"].create(
                [
                    {"name": f"{company.name} chair {i}", "is_storable": True}
                    for i in range(1, 5)
                ]
            )
            checks = has("pan_quality_mrp")
            for _i in range(45):
                order = cenv["mrp.production"].create(
                    {
                        "product_id": rnd.choice(goods).id,
                        "product_qty": rnd.randint(1, 20),
                        "company_id": company.id,
                        "date_start": moment(20, 30),
                    }
                )
                fate = rnd.choice(["draft", "open", "open", "done", "done", "cancel"])
                if fate != "draft":
                    order.action_confirm()
                if fate == "cancel":
                    order.action_cancel()
                elif fate == "done":
                    made = moment()
                    put(order, state="done", date_finished=made, date_deadline=made)
                elif fate == "open":
                    late = rnd.choice([None, midnight - timedelta(days=3)])
                    put(
                        order,
                        state=rnd.choice(["confirmed", "progress"]),
                        date_deadline=late or midnight + timedelta(days=99),
                    )
                if checks and rnd.random() < 0.7:
                    state = rnd.choice(["none", "pass", "pass", "fail"])
                    check = env["pan.quality.check"].create(
                        {
                            "title": "E2E check",
                            "company_id": company.id,
                            "product_id": order.product_id.id,
                        }
                    )
                    if state != "none":
                        put(check, state=state, control_date=moment())
            if checks:
                stages = env["pan.quality.alert.stage"].search([])
                for i in range(9):
                    env["pan.quality.alert"].create(
                        {
                            "title": f"E2E alert {i}",
                            "company_id": company.id,
                            "stage_id": rnd.choice(stages).id,
                        }
                    )
            env.cr.commit()

        if has("pan_planning"):
            roles = env["pan.planning.role"].search([("name", "like", "E2E")])
            roles = roles or env["pan.planning.role"].create(
                [{"name": "E2E Bar"}, {"name": "E2E Kitchen"}]
            )
            for person in people[company]:
                for back in range(-14, 45):
                    if rnd.random() < 0.45:
                        continue
                    start = midnight - timedelta(days=back, hours=-rnd.choice([0, 9]))
                    cenv["pan.planning.shift"].create(
                        {
                            "resource_id": rnd.choice([person.resource_id.id] * 5 + [0])
                            or False,
                            "role_id": rnd.choice([*roles.ids, False]),
                            "start": start,
                            "stop": start + timedelta(hours=rnd.randint(2, 8)),
                            "company_id": company.id,
                            "state": rnd.choice(["draft", "published", "published"]),
                        }
                    )
            env.cr.commit()

        if has("pan_timesheets"):
            projects = env["project.project"].create(
                [
                    {
                        "name": f"{company.name} project {i}",
                        "company_id": company.id,
                        "allow_timesheets": True,
                    }
                    for i in range(3)
                ]
            )
            lines = env["account.analytic.line"].create(
                [
                    {
                        "name": rnd.choice(names),
                        "project_id": rnd.choice(projects).id,
                        "employee_id": rnd.choice(people[company]).id,
                        "date": moment().date(),
                        "unit_amount": rnd.choice([0.25, 1, 3.5, 8]),
                        "company_id": company.id,
                    }
                    for _i in range(120)
                ]
            )
            for line in lines:
                states = ["open", "approved", "approved", "time_off"]
                put(line, pan_approval_state=rnd.choice(states))
            env.cr.commit()

        if has("pan_rental"):
            company.pan_rental_tz = "Europe/Amsterdam"
            day = env.ref("pan_rental.period_day")
            drills = env["product.product"].create(
                [
                    {
                        "name": f"{company.name} drill {i}",
                        "pan_rent_ok": True,
                        "sale_ok": False,
                        "taxes_id": False,
                        "company_id": company.id,
                    }
                    for i in range(3)
                ]
            )
            for i, product in enumerate(drills, 1):
                product.with_company(company).pan_rental_pieces = 500
                env["pan.rental.price"].create(
                    {
                        "product_tmpl_id": product.product_tmpl_id.id,
                        "period_id": day.id,
                        "price": 12.5 * i,
                    }
                )
            for _i in range(45):
                start = midnight + timedelta(days=rnd.randint(1, 30), hours=9)
                days = rnd.randint(1, 9)
                order = cenv["sale.order"].create(
                    {
                        "partner_id": rnd.choice(customers).id,
                        "company_id": company.id,
                        "pan_is_rental": True,
                        "pan_rental_start": start,
                        "pan_rental_stop": start + timedelta(days=days),
                        "order_line": [
                            Command.create(
                                {
                                    "product_id": rnd.choice(drills).id,
                                    "product_uom_qty": rnd.randint(1, 3),
                                }
                            )
                        ],
                    }
                )
                fate = rnd.random()
                if fate < 0.8:
                    order.action_confirm()
                for limit, step in ((0.55, "pickup"), (0.35, "return")):
                    if fate < limit:
                        action = getattr(order, f"action_pan_{step}")()
                        cenv[action["res_model"]].with_context(
                            **action["context"]
                        ).create({}).action_apply()
                if fate < 0.55:
                    # Out weeks ago: late when it is not back.
                    start -= timedelta(days=rnd.randint(30, 330))
                    put(
                        order,
                        pan_rental_start=start,
                        pan_rental_stop=start + timedelta(days=days),
                        pan_next_action_date=None
                        if fate < 0.35
                        else start + timedelta(days=days),
                    )
            env.cr.commit()

        if has("pan_marketing_automation"):
            partner_model = env["ir.model"]._get("res.partner")
            audience = env["res.partner"].create(
                [{"name": f"E2E reader {n}"} for n in range(30)]
            )
            for i in range(4):
                campaign = cenv["automation.configuration"].create(
                    {
                        "name": f"{company.name} campaign {i}",
                        "model_id": partner_model.id,
                        "company_id": company.id,
                        "editable_domain": "[('id', '=', 0)]",
                    }
                )
                put(campaign, state=["periodic", "periodic", "draft", "done"][i])
                steps = env["automation.configuration.step"].create(
                    [
                        {
                            "name": f"Mail {n}",
                            "configuration_id": campaign.id,
                            "step_type": "mail",
                        }
                        for n in (1, 2)
                    ]
                )
                for n in range(30):
                    record = env["automation.record"].create(
                        {
                            "configuration_id": campaign.id,
                            "model": "res.partner",
                            "res_id": audience[n].id,
                            "is_test": n % 10 == 0,
                        }
                    )
                    for step in steps:
                        done = env["automation.record.step"].create(
                            {
                                "record_id": record.id,
                                "configuration_step_id": step.id,
                                "step_type": "mail",
                            }
                        )
                        sent = moment()
                        opened = rnd.random() < 0.5
                        clicked = opened and rnd.random() < 0.4
                        put(
                            done,
                            state=rnd.choice(["done", "done", "done", "error"]),
                            processed_on=sent,
                            mail_opened_on=sent if opened else None,
                            mail_clicked_on=sent if clicked else None,
                        )
                    # After its steps: the app works the state out from them.
                    put(record, state=rnd.choice(["run", "done"]))
            env.cr.commit()
    env["res.partner"].create({"name": MARK})
    env.cr.commit()
    env.registry.signal_changes()
    print("E2E-APPS-READY")
