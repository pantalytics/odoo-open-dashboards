# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Who sees a dashboard sees its figures, and no more than the records allow."""

import json

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..models.spreadsheet_dashboard import DASHBOARDS


@tagged("post_install", "-at_install")
class TestRights(TransactionCase):
    def book(self, spec):
        """The dashboard as it is made here, or None without its app."""
        Dashboard = self.env["spreadsheet.dashboard"]
        if not Dashboard._pan_has_app(spec):
            return None
        _name, raw = Dashboard._pan_pick_file(spec)
        return json.loads(raw)

    def read_all(self, env, book):
        """Everything the browser asks for; the name of each before it is asked."""
        for pivot in book["pivots"].values():
            model = env[pivot["model"]]
            measures = []
            for measure in pivot["measures"]:
                name = measure["fieldName"]
                if name != "__count":
                    how = measure.get("aggregator") or model._fields[name].aggregator
                    name = f"{name}:{how or 'count_distinct'}"
                measures.append(name)
            rows = [
                ":".join(filter(None, (row["fieldName"], row.get("granularity"))))
                for row in pivot["rows"]
            ]
            yield pivot["name"]
            model.formatted_read_group(pivot["domain"], rows, measures)
        for list_ in book["lists"].values():
            model = env[list_["model"]]
            spec = {
                name: {"fields": {"display_name": {}}}
                if model._fields[name].type == "many2one"
                else {}
                for name in list_["columns"]
            }
            yield list_["name"]
            model.web_search_read(list_["domain"], spec, limit=10)
        for figure in book["sheets"][0]["figures"]:
            chart = figure["data"]
            if chart["type"].startswith("odoo_"):
                meta, model = chart["metaData"], env[chart["metaData"]["resModel"]]
                measure = meta["measure"]
                if measure != "__count":
                    measure += f":{model._fields[measure].aggregator}"
                yield chart["title"]["text"]
                model.formatted_read_group(
                    chart["searchParams"]["domain"], meta["groupBy"], [measure]
                )

    def test_the_group_of_a_dashboard_is_enough(self):
        """Somebody with that group and nothing else gets no error on any figure."""
        for spec in DASHBOARDS:
            book = self.book(spec)
            if not book:
                continue
            groups = ",".join(["base.group_user", *spec["groups"]])
            reader = new_test_user(self.env, f"only_{spec['key']}", groups=groups)
            with self.subTest(dashboard=spec["key"]):
                what = None
                try:
                    for name in self.read_all(self.env(user=reader), book):
                        what = name
                except AccessError as error:
                    self.fail(f"{what}: {error}")

    def test_an_employee_reads_none_of_our_sources(self):
        nobody = new_test_user(self.env, "nobody_at_all", groups="base.group_user")
        for name in self.env.registry:
            if name.startswith("pan.dashboards."):
                with self.subTest(model=name), self.assertRaises(AccessError):
                    self.env[name].with_user(nobody).search_count([])

    def test_a_figure_is_what_the_reader_may_see(self):
        """An approver of timesheets counts the hours of who they approve for, not
        all hours. And no dashboard of hours says what an hour costs."""
        spec = next(s for s in DASHBOARDS if s["key"] == "timesheets")
        book = self.book(spec)
        if not book:
            self.skipTest("Open Timesheets is not installed")
        asked = {m["fieldName"] for p in book["pivots"].values() for m in p["measures"]}
        self.assertFalse(asked & {"amount", "hourly_cost"})
        approver = new_test_user(
            self.env,
            "approves",
            groups="base.group_user,hr_timesheet.group_hr_timesheet_approver",
        )
        Line = self.env["account.analytic.line"].with_user(approver)
        domain = book["pivots"]["1"]["domain"]
        [(total,)] = Line._read_group(domain, [], ["unit_amount:sum"])
        self.assertAlmostEqual(
            total or 0, sum(Line.search(domain).mapped("unit_amount")), 2
        )

    def test_the_figures_of_another_company_stay_there(self):
        other = self.env["res.company"].create({"name": "Not theirs"})
        for name in self.env.registry:
            if not name.startswith("pan.dashboards."):
                continue
            model = self.env[name]
            rules = self.env["ir.rule"].search([("model_id.model", "=", name)])
            with self.subTest(model=name):
                self.assertTrue(rules, "no rule per company")
                boss = self.env.ref("base.user_admin")
                found = model.with_user(boss).with_context(
                    allowed_company_ids=boss.company_id.ids
                )
                self.assertFalse(found.search_count([("company_id", "=", other.id)]))
