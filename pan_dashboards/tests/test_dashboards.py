# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import json
from unittest.mock import patch

from odoo.addons.pan_dashboards.models import spreadsheet_dashboard as module
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

MODULE = "pan_dashboards"


@tagged("post_install", "-at_install")
class TestDashboards(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Dashboard = cls.env["spreadsheet.dashboard"]
        cls.group = cls.env.ref(f"{MODULE}.dashboard_group_management")

    def dashboard(self, key):
        return self.env.ref(f"{MODULE}.dashboard_{key}", raise_if_not_found=False)

    def test_one_dashboard_per_installed_app(self):
        """CI installs Sales, CRM, Invoicing and the OCA helpdesk: all four
        are there, in the Management group, in order."""
        self.assertEqual(self.group.name, "Management")
        keys = ["sales", "receivables", "crm", "helpdesk"]
        dashboards = [self.dashboard(k) for k in keys]
        self.assertTrue(all(dashboards), keys)
        self.assertEqual(
            [
                d.name
                for d in self.group.dashboard_ids.sorted("sequence")
                if d in dashboards
            ],
            ["Sales", "Cash and receivables", "Pipeline", "Helpdesk"],
        )
        for dashboard in dashboards:
            self.assertEqual(dashboard.dashboard_group_id, self.group)
            self.assertTrue(dashboard.is_published)
            self.assertTrue(dashboard.group_ids)

    def test_editable_in_spreadsheet_dashboard_oca(self):
        """The external id is noupdate, which is what spreadsheet_dashboard_oca
        reads as editable; an upgrade keeps what people changed."""
        for key in ("sales", "receivables", "crm", "helpdesk"):
            dashboard = self.dashboard(key)
            self.assertTrue(dashboard.can_edit, key)
            raw = dashboard.spreadsheet_raw
            self.assertTrue(raw["pivots"], key)
            raw["sheets"][0]["cells"]["A1"] = "Ours now"
            dashboard.spreadsheet_raw = raw
            self.assertEqual(
                dashboard.spreadsheet_raw["sheets"][0]["cells"]["A1"], "Ours now"
            )

    def test_who_sees_what(self):
        self.assertIn(
            self.env.ref("sales_team.group_sale_manager"),
            self.dashboard("sales").group_ids,
        )
        self.assertIn(
            self.env.ref("account.group_account_manager"),
            self.dashboard("receivables").group_ids,
        )
        self.assertIn(
            self.env.ref("helpdesk_mgmt.group_helpdesk_manager"),
            self.dashboard("helpdesk").group_ids,
        )

    def test_helpdesk_with_sla(self):
        """helpdesk_mgmt_sla is installed, so the Helpdesk dashboard is the
        one with SLA breaches."""
        data = self.dashboard("helpdesk").spreadsheet_raw
        domains = json.dumps([p["domain"] for p in data["pivots"].values()])
        self.assertIn("sla_expired", domains)

    def test_app_not_installed_gets_no_dashboard(self):
        spec = {
            "key": "fleet_test",
            "name": "Fleet",
            "app_model": "fleet.vehicle.not.installed",
            "groups": ["base.group_user"],
            "files": ["sales.json"],
            "sequence": 99,
        }
        made, skipped = self.Dashboard._pan_create_dashboards([spec])
        self.assertFalse(made)
        self.assertFalse(skipped)
        self.assertFalse(self.dashboard("fleet_test"))
        self.assertFalse(self.Dashboard.search([("name", "=", "Fleet")]))

    def test_variant_falls_back(self):
        """Without the SLA fields the plain helpdesk file is chosen."""
        spec = next(s for s in self.Dashboard._pan_specs() if s["key"] == "helpdesk")
        real = module.problems

        def no_sla(env, data, label="dashboard"):
            if label == "helpdesk_sla.json":
                return ["helpdesk_sla.json: helpdesk.ticket has no field sla_expired"]
            return real(env, data, label)

        with patch.object(module, "problems", no_sla):
            name, _raw = self.Dashboard._pan_pick_file(spec)
        self.assertEqual(name, "helpdesk.json")

    def test_unresolvable_file_is_reported_not_made(self):
        spec = dict(
            next(s for s in self.Dashboard._pan_specs() if s["key"] == "sales"),
            key="sales_broken",
        )
        with (
            patch.object(
                module, "problems", lambda env, data, label="": [f"{label}: broken"]
            ),
            self.assertLogs(module.__name__, "ERROR"),
        ):
            made, skipped = self.Dashboard._pan_create_dashboards([spec])
        self.assertFalse(made)
        self.assertEqual(skipped, ["sales.json: broken"])

    def test_deleted_stays_deleted_until_refresh(self):
        self.dashboard("crm").unlink()
        self.Dashboard._register_hook()
        self.assertFalse(
            self.dashboard("crm"),
            "the registry hook must not bring back a deleted dashboard",
        )
        result = self.Dashboard.pan_refresh_dashboards()
        self.assertEqual(result, {"made": ["Pipeline"], "problems": []})
        self.assertTrue(self.dashboard("crm").can_edit)

    def test_app_installed_later(self):
        """An app whose dashboard was never made gets it at the next registry
        load, which is what installing an app triggers."""
        self.dashboard("helpdesk").unlink()
        param = self.env["ir.config_parameter"].sudo()
        made = set(param.get_param(module.CREATED_PARAM).split(","))
        param.set_param(module.CREATED_PARAM, ",".join(sorted(made - {"helpdesk"})))
        self.Dashboard._register_hook()
        self.assertTrue(self.dashboard("helpdesk"))
        self.assertIn("helpdesk", param.get_param(module.CREATED_PARAM).split(","))

    def test_refresh_leaves_existing_alone(self):
        sales = self.dashboard("sales")
        raw = sales.spreadsheet_raw
        raw["sheets"][0]["cells"]["A1"] = "Mine"
        sales.spreadsheet_raw = raw
        self.assertEqual(self.Dashboard.pan_refresh_dashboards()["made"], [])
        self.assertEqual(
            self.dashboard("sales").spreadsheet_raw["sheets"][0]["cells"]["A1"], "Mine"
        )

    def test_refresh_is_for_administrators(self):
        user = new_test_user(self.env, "pan_dash_user", groups="base.group_user")
        with self.assertRaises(AccessError):
            self.Dashboard.with_user(user).pan_refresh_dashboards()

    def test_settings_button(self):
        self.dashboard("sales").unlink()
        action = (
            self.env["res.config.settings"].create({}).action_pan_refresh_dashboards()
        )
        self.assertEqual(action["tag"], "display_notification")
        self.assertEqual(action["params"]["type"], "success")
        self.assertIn("Sales", action["params"]["message"])
        action = (
            self.env["res.config.settings"].create({}).action_pan_refresh_dashboards()
        )
        self.assertEqual(action["params"]["type"], "info")
