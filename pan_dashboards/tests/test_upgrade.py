# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""An upgrade goes on, and leaves alone what somebody deleted or changed."""

import base64
import hashlib

from odoo.modules import Manifest
from odoo.tests import TransactionCase, tagged
from odoo.tools.convert import convert_file

MODULE = "pan_dashboards"
# What an upgrade does put back, as the README says: screens and access rights.
OURS = ("ir.ui.view", "ir.rule", "ir.model.access")
ACTION = "spreadsheet_oca.spreadsheet_spreadsheet_act_window"


@tagged("post_install", "-at_install")
class TestUpgrade(TransactionCase):
    def upgrade(self):
        self.env.flush_all()
        self.env.registry.clear_all_caches()
        for file in Manifest.for_addon(MODULE)["data"]:
            convert_file(self.env, MODULE, file, {}, mode="update")
        self.env["spreadsheet.dashboard"]._register_hook()
        self.env.flush_all()

    def names(self):
        """Every record a data file or this module made, but not the fields and
        models of the code."""
        data = self.env["ir.model.data"].search([("module", "=", MODULE)])
        return {
            d.name: self.env[d.model].browse(d.res_id)
            for d in data
            if self.env[d.model].browse(d.res_id).exists()
            and (
                d.model.startswith(("mis.", "spreadsheet."))
                or d.model in (*OURS, "ir.actions.act_window", "ir.ui.menu")
            )
        }

    def test_each_record_deleted(self):
        """One at a time, so that whatever points at it is still there."""
        tried = 0
        for name, record in self.names().items():
            if record._name == "spreadsheet.dashboard.group":
                continue  # Odoo does not let anyone delete it
            with self.subTest(name), self.env.cr.savepoint() as savepoint:
                if record._name == "mis.report":
                    self.env["mis.report.instance"].search(
                        [("report_id", "=", record.id)]
                    ).unlink()
                record.unlink()
                left = set(self.names())
                self.assertNotIn(name, left)
                self.upgrade()
                back = set(self.names()) - left
                self.assertEqual(back, {name} if record._name in OURS else set())
                tried += 1
                savepoint.rollback()
            self.env.invalidate_all()
        self.assertGreater(tried, 50)

    def test_everything_deleted(self):
        records = self.names()
        for model in (
            "mis.report.instance",
            "mis.report",
            "mis.report.style",
            "spreadsheet.dashboard",
            "ir.ui.menu",
            "ir.actions.act_window",
        ):
            for record in records.values():
                if record._name == model:
                    record.exists().unlink()
        group = records["dashboard_group_management"]
        self.env["ir.model.data"].search(
            [("model", "=", group._name), ("res_id", "=", group.id)]
        ).unlink()
        group.unlink()
        self.env.ref(ACTION).unlink()
        self.upgrade()
        left = {r._name for r in self.names().values()}
        self.assertEqual(left, set(OURS))
        # Asked for: the dashboards come back, in a group of their own.
        self.env["spreadsheet.dashboard"].pan_refresh_dashboards()
        sales = self.env.ref("pan_dashboards.dashboard_sales")
        self.assertEqual(sales.dashboard_group_id.name, "Management")

    def test_changed_stays_changed(self):
        changed = {}
        for name, record in self.names().items():
            if record._name in OURS:
                continue
            field = "description" if record._name == "mis.report.kpi" else "name"
            record[field] = f"Ours {len(changed)}"
            changed[name] = (record, field, record[field])
        menu = self.env.ref("pan_dashboards.pan_dashboards_receivable_menu")
        menu.active = False
        sales = self.env.ref("pan_dashboards.dashboard_sales")
        sales.is_published = False
        sales.group_ids = False
        book = dict(sales.spreadsheet_raw, revisionId="mine")
        sales.spreadsheet_raw = book
        self.env.ref(ACTION).context = "{'search_default_name': 'x'}"
        self.upgrade()
        self.env.invalidate_all()
        for name, (record, field, value) in changed.items():
            self.assertEqual(record[field], value, name)
        self.assertFalse(menu.active or sales.is_published or sales.group_ids)
        self.assertEqual(sales.spreadsheet_raw["revisionId"], "mine")
        self.assertEqual(self.env.ref(ACTION).context, "{'search_default_name': 'x'}")

    def test_spreadsheets_opens_on_everything_after_an_update_of_its_module(self):
        self.env.ref(ACTION).context = "{'search_default_mysheets': 1}"
        self.upgrade()
        self.assertEqual(self.env.ref(ACTION).context, "{}")

    def test_new_layout_only_where_nobody_changed_anything(self):
        Dashboard = self.env["spreadsheet.dashboard"]
        sales, receivables, crm = (
            self.env.ref(f"pan_dashboards.dashboard_{key}")
            for key in ("sales", "receivables", "crm")
        )
        # What an earlier version shipped: the same file but for one title.
        before = {}
        for dashboard in (sales, receivables, crm):
            now = base64.b64decode(dashboard.spreadsheet_binary_data)
            old = now.replace(b'"Dashboard"', b'"Before"')
            self.assertNotEqual(old, now)
            dashboard.spreadsheet_binary_data = base64.b64encode(old)
            before[dashboard] = (old, now)
        shipped = {hashlib.sha256(old).hexdigest() for old, _now in before.values()}
        # Saved by somebody, and typed in but not saved yet.
        receivables.spreadsheet_raw = dict(receivables.spreadsheet_raw, mine=1)
        mine = receivables.spreadsheet_binary_data
        crm.send_spreadsheet_message(
            {
                "type": "REMOTE_REVISION",
                "version": 1,
                "clientId": "x",
                "serverRevisionId": "START_REVISION",
                "nextRevisionId": "later",
                "commands": [],
            }
        )
        Dashboard._pan_update_untouched(shipped)
        content = base64.b64decode(sales.spreadsheet_binary_data)
        self.assertEqual(content, before[sales][1])
        self.assertEqual(receivables.spreadsheet_binary_data, mine)
        content = base64.b64decode(crm.spreadsheet_binary_data)
        self.assertEqual(content, before[crm][0])
