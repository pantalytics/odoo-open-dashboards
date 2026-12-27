# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The guard: every shipped dashboard file reads models, fields and measures
that exist. CI installs every app a dashboard is for, so a field renamed by
an Odoo or OCA upgrade fails here instead of showing an empty card."""

import copy
import json
import re
from pathlib import Path

from odoo.addons.pan_dashboards.dashboard_check import models_of, problems
from odoo.tests import TransactionCase, tagged

FILES = Path(__file__).resolve().parent.parent / "data" / "dashboards"


@tagged("post_install", "-at_install")
class TestDashboardFiles(TransactionCase):
    def files(self):
        found = sorted(FILES.glob("*.json"))
        self.assertTrue(found, "no dashboard files shipped")
        return [(path.name, json.loads(path.read_text())) for path in found]

    def test_every_file_resolves(self):
        for name, data in self.files():
            with self.subTest(file=name):
                self.assertEqual(problems(self.env, data, label=name), [])

    def test_every_file_reads_something(self):
        """A file with no pivot or list would pass the guard by reading nothing."""
        for name, data in self.files():
            with self.subTest(file=name):
                self.assertTrue(data["pivots"], name)
                self.assertTrue(data["lists"], name)
                charts = [
                    f
                    for f in data["sheets"][0]["figures"]
                    if f["data"]["type"].startswith("odoo_")
                ]
                self.assertTrue(charts, name)
                cards = [
                    f
                    for f in data["sheets"][0]["figures"]
                    if f["data"]["type"] == "scorecard"
                ]
                self.assertGreaterEqual(len(cards), 4, name)

    def test_every_note_is_shown(self):
        """The engine shows the note of a card only after a second figure."""
        for name, data in self.files():
            for figure in data["sheets"][0]["figures"]:
                card = figure["data"]
                with self.subTest(file=name, card=card["title"]["text"]):
                    self.assertTrue(card.get("baseline") or "baselineDescr" not in card)

    def test_every_dashboard_is_shipped(self):
        """Each dashboard the module makes has its files, and no file is orphaned."""
        specs = self.env["spreadsheet.dashboard"]._pan_specs()
        named = {f for spec in specs for f in spec["files"]}
        self.assertEqual(named, {name for name, _data in self.files()})

    def test_sources_compute(self):
        """Every pivot, list and chart runs against this database's data."""
        for name, data in self.files():
            for pivot in data["pivots"].values():
                with self.subTest(file=name, pivot=pivot["name"]):
                    model = self.env[pivot["model"]]
                    aggregates = [
                        "__count"
                        if m["fieldName"] == "__count"
                        else f"{m['fieldName']}:{m.get('aggregator') or model._fields[m['fieldName']].aggregator or 'count_distinct'}"
                        for m in pivot["measures"]
                    ]
                    groupby = [
                        ":".join(filter(None, (d["fieldName"], d.get("granularity"))))
                        for d in pivot["rows"] + pivot["columns"]
                    ]
                    model._read_group(pivot["domain"], groupby, aggregates)
            for list_ in data["lists"].values():
                with self.subTest(file=name, list=list_["name"]):
                    order = ", ".join(
                        f"{o['name']} {'asc' if o['asc'] else 'desc'}"
                        for o in list_["orderBy"]
                    )
                    self.env[list_["model"]].search_read(
                        list_["domain"], list_["columns"], order=order, limit=10
                    )
            for figure in data["sheets"][0]["figures"]:
                chart = figure["data"]
                if not chart["type"].startswith("odoo_"):
                    continue
                with self.subTest(file=name, chart=chart["title"]["text"]):
                    meta = chart["metaData"]
                    model = self.env[meta["resModel"]]
                    measure = meta["measure"]
                    aggregate = (
                        "__count"
                        if measure == "__count"
                        else f"{measure}:{model._fields[measure].aggregator}"
                    )
                    model._read_group(
                        chart["searchParams"]["domain"], meta["groupBy"], [aggregate]
                    )

    def test_guard_catches_rot(self):
        """The guard itself: a renamed field, a gone model, a wrong measure,
        a selection value that does not exist and a formula on a missing
        pivot are all reported."""
        _name, data = next(
            (n, d) for n, d in self.files() if n == "sales_dashboard.json"
        )
        broken = copy.deepcopy(data)
        pivot = broken["pivots"]["1"]
        pivot["measures"][0]["fieldName"] = "price_subtotal_renamed"
        pivot["domain"] = [["state", "=", "done_in_odoo_16"]]
        broken["pivots"]["2"]["rows"] = [{"fieldName": "amount_untaxed_nostore"}]
        broken["lists"]["1"]["model"] = "sale.order.gone"
        broken["sheets"][1]["cells"]["B9"] = '=PIVOT.VALUE(99,"price_subtotal")'
        found = "\n".join(problems(self.env, broken, label="sales_dashboard.json"))
        self.assertIn("no field price_subtotal_renamed", found)
        self.assertIn("no value 'done_in_odoo_16'", found)
        self.assertIn("no field amount_untaxed_nostore", found)
        self.assertIn("model sale.order.gone is not installed", found)
        self.assertIn("pivot 99 does not exist", found)

    def test_guard_catches_a_count_of_nothing(self):
        """A measure that counts one of its fields is looked at too."""
        _name, data = next(
            (n, d) for n, d in self.files() if n == "marketing_dashboard.json"
        )
        for wrong, said in (
            ({"fieldName": "mail_opened_renamed"}, "no field mail_opened_renamed"),
            ({"aggregator": None}, "mail_opened_on cannot be summed"),
        ):
            broken = copy.deepcopy(data)
            measures = [
                m
                for pivot in broken["pivots"].values()
                for m in pivot["measures"]
                if m["fieldName"] == "mail_opened_on"
            ]
            self.assertTrue(measures)
            measures[0].update(wrong)
            with self.subTest(said):
                self.assertIn(said, "\n".join(problems(self.env, broken)))

    def test_every_card_has_a_figure_of_a_pivot(self):
        """So that a click on the card opens its records (card_records.esm.js): from
        the cell of the card, the first reference of each formula leads to one."""
        for name, data in self.files():
            cells = data["sheets"][1]["cells"]
            for figure in data["sheets"][0]["figures"]:
                card = figure["data"]
                if card["type"] != "scorecard":
                    continue
                with self.subTest(file=name, card=card["title"]["text"]):
                    formula = cells[card["keyValue"].split("!")[1]]
                    for _step in range(5):
                        if "PIVOT.VALUE(" in formula:
                            break
                        formula = cells[re.search(r"[A-Z]\d+", formula)[0]]
                    self.assertRegex(
                        formula, r'^=(IFERROR\()?PIVOT\.VALUE\(\d+,"[^"]+"\)'
                    )

    def test_models_of(self):
        _name, data = next(
            (n, d) for n, d in self.files() if n == "receivables_dashboard.json"
        )
        self.assertEqual(
            models_of(data),
            {
                "account.move.line",
                "account.invoice.report",
                "pan.dashboards.dso",
                "pan.dashboards.receivable",
            },
        )
