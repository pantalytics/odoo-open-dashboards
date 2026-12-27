# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What a card says, against a few records counted by hand.

Every other test checks a source against SQL. Here the figure is read as the
dashboard reads it, from the file, for one period and one reader in Amsterdam.
"""

import json
import re
from datetime import date, datetime, timedelta

import pytz
from freezegun import freeze_time

from odoo import Command
from odoo.fields import Domain
from odoo.tests import TransactionCase, tagged

from ..models.spreadsheet_dashboard import DASHBOARDS, load_file

ZONE = pytz.timezone("Europe/Amsterdam")
# Half past midnight on 1 February in Amsterdam, still January in UTC.
NOW = "2031-01-31 23:30:00"
JANUARY = (date(2031, 1, 1), date(2031, 1, 31))
FEBRUARY = (date(2031, 2, 1), date(2031, 2, 28))


class Dashboard:
    """The cards, tables and lists of a file, as the browser asks for them."""

    def __init__(self, env, name):
        self.env, self.book = env, json.loads(load_file(name))
        self.visible, data = self.book["sheets"]
        self.data = data["cells"]

    def _domain(self, source, period):
        domain = Domain(source["domain"])
        for match in source["fieldMatching"].values():
            if not (period and match.get("chain")):
                continue
            first, last = period
            if match["type"] == "datetime":
                first, last = (
                    ZONE.localize(datetime.combine(day, datetime.min.time()))
                    .astimezone(pytz.utc)
                    .replace(tzinfo=None)
                    for day in (first, last + timedelta(days=1))
                )
                last -= timedelta(seconds=1)
            domain &= Domain(match["chain"], ">=", first)
            domain &= Domain(match["chain"], "<=", last)
        return domain

    def _pivot(self, pivot, period, total=False):
        model = self.env[pivot["model"]]
        measures = []
        for measure in pivot["measures"]:
            name = measure["fieldName"]
            if name != "__count":
                field = model._fields[name]
                how = measure.get("aggregator") or field.aggregator or "count_distinct"
                name = f"{name}:{how}"
            measures.append(name)
        rows = [
            row["fieldName"]
            + (f":{row['granularity']}" if row.get("granularity") else "")
            for row in pivot["rows"]
        ]
        self.env.flush_all()
        self.env.invalidate_all()
        rows = [] if total else rows
        return model._read_group(self._domain(pivot, period), rows, measures)

    def card(self, title, period=None):
        [card] = [
            figure["data"]
            for figure in self.visible["figures"]
            if figure["data"]["type"] == "scorecard"
            and figure["data"]["title"]["text"] == title
        ]
        formula = self.data[card["keyValue"].split("!")[1]]
        while not (found := re.search(r'PIVOT\.VALUE\((\d+),"([^"]+)"', formula)):
            formula = self.data[re.search(r"[A-Z]\d+", formula)[0]]
        pivot = self.book["pivots"][found[1]]
        names = [measure["id"] for measure in pivot["measures"]]
        [row] = self._pivot(pivot, period, total=True)
        return row[names.index(found[2])] or 0

    def table(self, cell, period=None):
        """The rows of the table that starts in this cell."""
        pid = re.match(r"=PIVOT\((\d+)", self.visible["cells"][cell])[1]
        return self._pivot(self.book["pivots"][pid], period)

    def list(self, cell, period=None):
        """The records of the list that starts in this cell."""
        lid = re.search(r"\((\d+)", self.visible["cells"][cell])[1]
        source = self.book["lists"][lid]
        order = ", ".join(
            f"{o['name']} {'asc' if o['asc'] else 'desc'}" for o in source["orderBy"]
        )
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env[source["model"]].search(
            self._domain(source, period), order=order, limit=10
        )


@tagged("post_install", "-at_install")
@freeze_time(NOW)
class TestFigures(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create(
            {"name": "By hand", "currency_id": cls.env.ref("base.EUR").id}
        )
        cls.env.user.company_ids += cls.company
        cls.env.user.company_id = cls.company
        cls.env.user.tz = "Europe/Amsterdam"
        # Not the superuser of the tests, for whom no record rule counts.
        everything = cls.env["res.groups"]
        for spec in DASHBOARDS:
            for xml_id in spec["groups"]:
                everything |= cls.env.ref(xml_id, False) or everything
        cls.reader = cls.env["res.users"].create(
            {
                "name": "Reader",
                "login": "reader_by_hand",
                "tz": "Europe/Amsterdam",
                "company_id": cls.company.id,
                "company_ids": [Command.set(cls.company.ids)],
                "group_ids": [
                    Command.set((everything + cls.env.ref("base.group_user")).ids)
                ],
            }
        )
        cls.env = cls.env(
            context={
                **cls.env.context,
                "allowed_company_ids": cls.company.ids,
                "tz": "Europe/Amsterdam",
                "tracking_disable": True,
            }
        )
        cls.company = cls.company.with_env(cls.env)
        cls.partner = cls.env["res.partner"].create({"name": "Customer"})

    def open(self, name):
        return Dashboard(self.env(user=self.reader), name)

    # -- rental ----------------------------------------------------------
    def rental(self, start, days, confirm=True, **vals):
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "company_id": self.company.id,
                "pan_is_rental": True,
                "pan_rental_start": start,
                "pan_rental_stop": start + timedelta(days=days),
                "order_line": [
                    Command.create({"product_id": self.drill.id, "product_uom_qty": 2})
                ],
                **vals,
            }
        )
        if confirm:
            order.action_confirm()
        return order

    def hand_over(self, order, step):
        action = getattr(order, f"action_pan_{step}")()
        self.env[action["res_model"]].with_context(**action["context"]).create(
            {}
        ).action_apply()

    def test_rental(self):
        self.company.pan_rental_tz = "Europe/Amsterdam"
        self.drill = self.env["product.product"].create(
            {
                "name": "Drill",
                "pan_rent_ok": True,
                "sale_ok": False,
                "taxes_id": False,
                "pan_preparation_hours": 0,
            }
        )
        self.drill.pan_rental_pieces = 50
        self.env["pan.rental.price"].create(
            {
                "product_tmpl_id": self.drill.product_tmpl_id.id,
                "period_id": self.env.ref("pan_rental.period_day").id,
                "price": 10,
            }
        )
        with freeze_time("2031-01-20 08:00:00"):
            # Two drills, three days of 20 over four dates: 30 January to 2 February.
            reserved = self.rental(datetime(2031, 1, 30, 9), 3)
            out = self.rental(datetime(2031, 1, 21, 9), 2)  # 40, back on the 23rd
            self.hand_over(out, "pickup")
            back = self.rental(datetime(2031, 1, 21, 10), 1)  # 20
            self.hand_over(back, "pickup")
            self.hand_over(back, "return")
            later = self.rental(datetime(2031, 2, 20, 9), 1)  # 20
            self.rental(datetime(2031, 1, 22, 9), 1)._action_cancel()
            self.rental(datetime(2031, 1, 22, 9), 1, confirm=False)
        figures = self.open("rental_dashboard.json")
        self.assertEqual(figures.card("Rental revenue", JANUARY), 30 + 40 + 20)
        self.assertEqual(figures.card("Rental revenue", FEBRUARY), 30 + 20)
        self.assertEqual(figures.card("Reserved"), 2)
        self.assertEqual(figures.card("Picked-up"), 1)
        self.assertEqual(figures.card("Late"), 2, "not fetched, and not back")
        self.assertEqual(figures.card("Open quotations"), 1)
        # What somebody has to act on first is on top.
        self.assertEqual(figures.list("A33"), out + reserved + later)

    def test_rental_cart(self):
        """What a visitor of the website is choosing is no quotation, as in the
        list of orders of Rental itself."""
        domains = [
            pivot["domain"]
            for pivot in json.loads(load_file("rental_dashboard.json"))[
                "pivots"
            ].values()
            if pivot["name"] == "Open quotations"
        ]
        self.assertIn(["pan_is_cart", "=", False], domains[0])

    # -- manufacturing ---------------------------------------------------
    def test_manufacturing(self):
        chair = self.env["product.product"].create(
            {"name": "Chair", "is_storable": True}
        )
        self.env["stock.warehouse"].create(
            {"name": "Hand", "code": "HAND", "company_id": self.company.id}
        )

        def order(state, **vals):
            made = self.env["mrp.production"].create(
                {
                    "product_id": chair.id,
                    "product_qty": 5,
                    "company_id": self.company.id,
                }
            )
            made.flush_recordset()
            vals["state"] = state
            for name, value in vals.items():
                self.env.cr.execute(
                    f"UPDATE mrp_production SET {name} = %s WHERE id = %s",
                    [value, made.id],
                )
            made.invalidate_recordset()
            return made

        ahead, before = datetime(2031, 2, 9), datetime(2031, 1, 9)
        order("draft")
        order("cancel", date_deadline=before)
        late = order("confirmed", date_deadline=before, date_finished=before)
        soon = order("progress", date_deadline=ahead, date_finished=before)
        order("done", date_finished=datetime(2031, 1, 31, 22, 59))
        # Half past midnight in Amsterdam: February.
        order("done", date_finished=datetime(2031, 1, 31, 23, 30))
        figures = self.open("manufacturing_quality_dashboard.json")
        self.assertEqual(figures.card("Orders to make"), 2)
        self.assertEqual(figures.card("Late"), 1)
        self.assertEqual(figures.card("Orders done", JANUARY), 1)
        self.assertEqual(figures.card("Orders done", FEBRUARY), 1)
        self.assertEqual(figures.list("A35"), late + soon)

        def check(state, when=None):
            made = self.env["pan.quality.check"].create(
                {
                    "title": "Straight?",
                    "company_id": self.company.id,
                    "product_id": chair.id,
                }
            )
            made.sudo().write({"state": state, "control_date": when})
            return made

        # Failed, failed again, then right: three times somebody looked.
        first, second = check("fail", before), check("fail", before)
        third = check("pass", before)
        first.sudo().replaced_by_id, second.sudo().replaced_by_id = second, third
        check("none")
        self.assertEqual(figures.card("Failed checks", JANUARY), 2)
        self.assertEqual(figures.card("Failed checks", FEBRUARY), 0)
        [(product, count)] = figures.table("E11", JANUARY)
        self.assertEqual((product, count), (chair, 2))

    # -- planning --------------------------------------------------------
    def test_planning(self):
        ann = self.env["hr.employee"].create(
            {"name": "Ann", "company_id": self.company.id}
        )

        def shift(day, hours, resource=ann.resource_id, state="published"):
            start = datetime.combine(day, datetime.min.time()) + timedelta(hours=13)
            return self.env["pan.planning.shift"].create(
                {
                    "resource_id": resource.id,
                    "start": start,
                    "stop": start + timedelta(hours=hours),
                    "company_id": self.company.id,
                    "state": state,
                }
            )

        nobody = self.env["resource.resource"]
        # 2031: 1 January is a Wednesday, 27 January a Monday.
        shift(date(2031, 1, 2), 4)
        shift(date(2031, 1, 31), 6)
        shift(date(2031, 2, 1), 8)
        shift(date(2031, 1, 3), 2, nobody)
        coming = shift(date(2031, 2, 3), 2, nobody)
        shift(date(2031, 2, 4), 2, state="draft")
        figures = self.open("planning_dashboard.json")
        self.assertEqual(figures.card("Planned hours", JANUARY), 10)
        self.assertEqual(figures.card("Planned hours", FEBRUARY), 10)
        # Nobody can take a shift of last month any more.
        self.assertEqual(figures.card("Open shifts", JANUARY), 0)
        self.assertEqual(figures.card("Open shifts", FEBRUARY), 1)
        self.assertEqual(figures.list("A35", FEBRUARY), coming)
        self.assertEqual(figures.card("Shifts not published", FEBRUARY), 1)
        [(employee, *hours)] = figures.table("E3", JANUARY)
        self.assertEqual((employee, hours[0]), (ann, 10))

    # -- timesheets ------------------------------------------------------
    def test_timesheets(self):
        ann, bob = self.env["hr.employee"].create(
            [
                {"name": name, "company_id": self.company.id, "hourly_cost": 90}
                for name in ("Ann", "Bob")
            ]
        )
        project = self.env["project.project"].create(
            {"name": "Site", "company_id": self.company.id, "allow_timesheets": True}
        )

        def line(employee, day, hours, state):
            made = self.env["account.analytic.line"].create(
                {
                    "name": "Work",
                    "project_id": project.id,
                    "employee_id": employee.id,
                    "date": day,
                    "unit_amount": hours,
                    "company_id": self.company.id,
                }
            )
            made.flush_recordset()
            self.env.cr.execute(
                "UPDATE account_analytic_line SET pan_approval_state = %s WHERE id = %s",
                [state, made.id],
            )
            return made

        old = line(ann, date(2030, 12, 31), 7, "open")
        line(ann, date(2031, 1, 31), 8, "approved")
        new = line(bob, date(2031, 1, 1), 3, "open")
        line(bob, date(2031, 1, 2), 8, "time_off")
        figures = self.open("timesheets_dashboard.json")
        self.assertEqual(figures.card("Hours", JANUARY), 11)
        self.assertEqual(figures.card("Approved", JANUARY), 8)
        self.assertEqual(figures.card("Employees", JANUARY), 2)
        # On 1 January the hours of December are still to approve.
        self.assertEqual(figures.card("To approve", JANUARY), 10)
        self.assertEqual(figures.list("A33", JANUARY), old + new)

    # -- finance ---------------------------------------------------------
    def test_finance(self):
        """An invoice in dollars, a credit note, a draft and a cancelled one, and
        one booked half an hour into the next month."""
        self.env["account.chart.template"].try_loading(
            "generic_coa", company=self.company, install_demo=False
        )
        euro, dollar = self.env.ref("base.EUR"), self.env.ref("base.USD")
        (euro + dollar).active = True
        self.company.currency_id = euro
        self.env["res.currency.rate"].create(
            {
                "name": "2030-01-01",
                "currency_id": dollar.id,
                "company_id": self.company.id,
                "rate": 2,
            }
        )

        def move(move_type, amount, day, currency=euro, end="action_post"):
            made = self.env["account.move"].create(
                {
                    "move_type": move_type,
                    "partner_id": self.partner.id,
                    "currency_id": currency.id,
                    "invoice_date": day,
                    "date": day,
                    "invoice_date_due": day,
                    "invoice_line_ids": [
                        Command.create(
                            {"name": "x", "price_unit": amount, "tax_ids": False}
                        )
                    ],
                }
            )
            if end:
                getattr(made, end)()
            return made

        day = date(2031, 1, 31)
        move("out_invoice", 200, day, dollar)  # 100
        move("out_refund", 30, day)
        move("out_invoice", 1000, day, end=None)
        move("out_invoice", 1000, day, end="button_cancel")
        move("in_invoice", 60, day, dollar)  # 30
        move("in_refund", 10, day)
        move("in_invoice", 5, date(2031, 2, 1))
        figures = self.open("finance_dashboard.json")
        self.assertEqual(figures.card("Income", JANUARY), 70)
        self.assertEqual(figures.card("Expenses", JANUARY), 20)
        self.assertEqual(figures.card("Result", JANUARY), 50)
        self.assertEqual(figures.card("Expenses", FEBRUARY), 5)
        self.assertEqual(figures.card("Bills to pay"), 25)
        [(_account, expenses)] = figures.table("A19", JANUARY)
        self.assertEqual(expenses, 20)

    # -- marketing -------------------------------------------------------
    def test_marketing(self):
        campaign = self.env["automation.configuration"].create(
            {
                "name": "Welcome",
                "model_id": self.env["ir.model"]._get_id("res.partner"),
                "company_id": self.company.id,
                "editable_domain": "[('id', '=', 0)]",
            }
        )
        step = self.env["automation.configuration.step"].create(
            {"name": "Mail", "configuration_id": campaign.id, "step_type": "mail"}
        )
        when = datetime(2031, 1, 31, 22, 0)
        for test, state, opened in (
            (False, "done", when),
            (False, "done", False),
            (False, "done", False),
            (False, "done", False),
            (False, "error", False),
            (True, "done", when),
        ):
            record = self.env["automation.record"].create(
                {
                    "configuration_id": campaign.id,
                    "model": "res.partner",
                    "res_id": self.env["res.partner"].create({"name": "Reader"}).id,
                    "is_test": test,
                }
            )
            self.env["automation.record.step"].create(
                {
                    "record_id": record.id,
                    "configuration_step_id": step.id,
                    "state": state,
                    "processed_on": when,
                    "mail_opened_on": opened,
                }
            )
        figures = self.open("marketing_dashboard.json")
        self.assertEqual(figures.card("Mails sent", JANUARY), 4)
        self.assertEqual(figures.card("Opened", JANUARY), 1)
        self.assertEqual(figures.card("Clicked", JANUARY), 0)
        self.assertEqual(figures.card("Mails sent", FEBRUARY), 0)
