# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import base64
import json
from unittest.mock import patch

from odoo.addons.pan_dashboards.hooks import uninstall_hook
from odoo.addons.pan_dashboards.models import spreadsheet_dashboard as module
from odoo.exceptions import AccessError
from odoo.service.model import call_kw
from odoo.tests import TransactionCase, new_test_user, tagged

MODULE = "pan_dashboards"
# In the order of the menu.
NAMES = {
    "sales": "Sales",
    "receivables": "Cash and receivables",
    "finance": "Finance",
    "crm": "Pipeline",
    "contracts": "Contracts",
    "rental": "Rental",
    "helpdesk": "Helpdesk",
    "manufacturing": "Manufacturing",
    "planning": "Planning",
    "timesheets": "Timesheets",
    "marketing": "Marketing campaigns",
}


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
        """CI installs every app there is a dashboard for: all are there, in the
        Management group, in order."""
        self.assertEqual(self.group.name, "Management")
        self.assertEqual({s["key"] for s in self.Dashboard._pan_specs()}, set(NAMES))
        dashboards = [self.dashboard(k) for k in NAMES]
        self.assertTrue(all(dashboards))
        self.assertEqual(
            [
                d.name
                for d in self.group.dashboard_ids.sorted("sequence")
                if d in dashboards
            ],
            list(NAMES.values()),
        )
        for dashboard in dashboards:
            self.assertEqual(dashboard.dashboard_group_id, self.group)
            self.assertTrue(dashboard.is_published)
            self.assertTrue(dashboard.group_ids)

    def test_editable_in_spreadsheet_dashboard_oca(self):
        """The external id is noupdate, which is what spreadsheet_dashboard_oca
        reads as editable; an upgrade keeps what people changed."""
        for key in NAMES:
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
            "files": ["sales_dashboard.json"],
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
            if label == "helpdesk_sla_dashboard.json":
                return [
                    "helpdesk_sla_dashboard.json: helpdesk.ticket has no field sla_expired"
                ]
            return real(env, data, label)

        with patch.object(module, "problems", no_sla):
            name, _raw = self.Dashboard._pan_pick_file(spec)
        self.assertEqual(name, "helpdesk_dashboard.json")

    def spec(self, key):
        return next(s for s in self.Dashboard._pan_specs() if s["key"] == key)

    def test_app_without_a_model_of_its_own(self):
        """Finance is for who has Open Accounting, which only its module says."""
        spec = dict(self.spec("finance"), key="finance_test")
        finance = self.dashboard("finance")
        installed = self.env.registry._init_modules
        with patch.object(
            self.env.registry, "_init_modules", installed - {"pan_accounting"}
        ):
            made, skipped = self.Dashboard._pan_create_dashboards([spec])
            self.assertFalse(made or skipped)
            self.Dashboard._register_hook()
            self.assertFalse(finance.is_published)
        self.Dashboard._register_hook()
        self.assertTrue(finance.is_published)
        made, _skipped = self.Dashboard._pan_create_dashboards([spec])
        self.assertTrue(made)

    def content(self, key):
        return base64.b64decode(self.dashboard(key).spreadsheet_binary_data)

    def test_file_follows_the_apps(self):
        """Quality goes: Manufacturing goes on without its checks. It comes back: so
        do they. Not when somebody changed the dashboard."""
        full, plain = map(module.load_file, self.spec("manufacturing")["files"])
        self.assertEqual(self.content("manufacturing"), full)
        real = module.problems

        def no_quality(env, data, label=""):
            gone = {"pan.quality.check", "pan.quality.alert"} & module.models_of(data)
            return ["gone"] if gone else real(env, data, label)

        with patch.object(module, "problems", no_quality):
            self.Dashboard._register_hook()
            self.assertEqual(self.content("manufacturing"), plain)
            dashboard = self.dashboard("manufacturing")
            self.assertTrue(dashboard.is_published)
            self.assertEqual(
                set(dashboard.main_data_model_ids.mapped("model")),
                module.models_of(json.loads(plain)),
            )
        self.Dashboard._register_hook()
        self.assertEqual(self.content("manufacturing"), full)
        # Changed by somebody.
        dashboard = self.dashboard("manufacturing")
        dashboard.spreadsheet_raw = dict(dashboard.spreadsheet_raw, mine=1)
        mine = self.content("manufacturing")
        with patch.object(module, "problems", no_quality):
            self.Dashboard._register_hook()
        self.assertEqual(self.content("manufacturing"), mine)

    def broken_sales(self):
        return dict(
            next(s for s in self.Dashboard._pan_specs() if s["key"] == "sales"),
            key="sales_broken",
        )

    def test_unresolvable_file_is_reported_not_made(self):
        spec = self.broken_sales()
        with (
            patch.object(
                module, "problems", lambda env, data, label="": [f"{label}: broken"]
            ),
            self.assertLogs(module.__name__, "WARNING"),
        ):
            made, skipped = self.Dashboard._pan_create_dashboards([spec])
        self.assertFalse(made)
        self.assertEqual(skipped, {"Sales": ["sales_dashboard.json: broken"]})

    def test_failed_is_not_retried_at_every_start(self):
        """A dashboard no file fits is tried once; the next registry load
        leaves it alone instead of logging the same lines again."""
        spec = self.broken_sales()
        specs = [*self.Dashboard._pan_specs(), spec]
        Model = type(self.Dashboard)
        with (
            patch.object(
                module, "problems", lambda env, data, label="": [f"{label}: broken"]
            ),
            patch.object(Model, "_pan_specs", lambda self: specs),
        ):
            with self.assertLogs(module.__name__, "WARNING"):
                self.Dashboard._register_hook()
            self.assertIn("sales_broken", self.Dashboard._pan_keys(module.FAILED_PARAM))
            with self.assertNoLogs(module.__name__, "WARNING"):
                self.Dashboard._register_hook()
            # Refresh still tries it.
            with self.assertLogs(module.__name__, "WARNING"):
                result = self.Dashboard.pan_refresh_dashboards()
        self.assertEqual(result["not_made"], ["Sales"])
        self.assertEqual(result["problems"], ["sales_dashboard.json: broken"])

    def test_settings_say_which_not_how(self):
        """The administrator reads the dashboard's name and a sentence, not
        file, model or field names."""
        self.dashboard("helpdesk").unlink()
        with (
            patch.object(
                module,
                "problems",
                lambda env, data, label="": [
                    f"{label}: pivot 5: helpdesk.ticket has no field sla_expired"
                ],
            ),
            self.assertLogs(module.__name__, "WARNING"),
        ):
            action = (
                self.env["res.config.settings"]
                .create({})
                .action_pan_refresh_dashboards()
            )
        message = action["params"]["message"]
        self.assertEqual(action["params"]["type"], "warning")
        self.assertIn("Helpdesk", message)
        for word in (".json", "helpdesk.ticket", "sla_expired", "pivot"):
            self.assertNotIn(word, message)

    def test_uninstalled_app_unpublishes(self):
        """A dashboard whose app is gone is unpublished, and published again
        when the app is back. One a person unpublished stays unpublished."""
        crm, sales = self.dashboard("crm"), self.dashboard("sales")
        sales.is_published = False
        real = module.models_of

        def crm_gone(data):
            found = real(data)
            return {"crm.lead.gone" if m == "crm.lead" else m for m in found}

        with patch.object(module, "models_of", crm_gone):
            self.Dashboard._register_hook()
        self.assertFalse(crm.is_published)
        self.assertIn("crm", self.Dashboard._pan_keys(module.HIDDEN_PARAM))
        self.Dashboard._register_hook()
        self.assertTrue(crm.is_published)
        self.assertFalse(sales.is_published)
        self.assertNotIn("crm", self.Dashboard._pan_keys(module.HIDDEN_PARAM))

    def test_deleted_stays_deleted_until_refresh(self):
        self.dashboard("crm").unlink()
        self.Dashboard._register_hook()
        self.assertFalse(
            self.dashboard("crm"),
            "the registry hook must not bring back a deleted dashboard",
        )
        result = self.Dashboard.pan_refresh_dashboards()
        self.assertEqual(result, {"made": ["Pipeline"], "not_made": [], "problems": []})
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

    def test_uninstall_forgets_what_was_made(self):
        """Else a dashboard whose part loads after this module never comes back."""
        uninstall_hook(self.env)
        self.assertFalse(self.Dashboard._pan_keys(module.CREATED_PARAM))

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

    def test_shares_are_for_who_made_them(self):
        """Who manages dashboards finds the shared copies they made, also of a
        dashboard they are in the groups of; an administrator finds all."""
        manager = "spreadsheet_dashboard.group_dashboard_manager"
        keeper = new_test_user(
            self.env, "keeper", f"{manager},sales_team.group_sale_manager"
        )
        admin = new_test_user(self.env, "boss", f"{manager},base.group_system")
        sales = self.env.ref("pan_dashboards.dashboard_sales")
        Share = self.env["spreadsheet.dashboard.share"]
        other = Share.create({"dashboard_id": sales.id})
        own = Share.with_user(keeper).create({"dashboard_id": sales.id})

        def seen(user, method, *args):
            return call_kw(Share.with_user(user), method, list(args), {})

        def ids(user):
            listed = seen(user, "action_get_dashboard_shares", sales.id)
            found = seen(user, "search_read", [], ["dashboard_id"])
            self.assertEqual(
                {row["id"] for row in listed},
                {row["id"] for row in found if row["dashboard_id"][0] == sales.id},
            )
            return {row["id"] for row in listed} & {other.id, own.id}

        self.assertEqual(ids(keeper), {own.id})
        self.assertEqual(ids(admin), {other.id, own.id})
        self.assertEqual(seen(keeper, "action_get_share_counts")[sales.id], 1)
        for method, args in (
            ("read", [["access_token"]]),
            ("write", [{"access_token": "x"}]),
            ("unlink", []),
        ):
            with self.subTest(method), self.assertRaises(AccessError):
                seen(keeper, method, other.ids, *args)
        with self.assertRaises(AccessError):
            seen(keeper, "action_unshare", other.ids)
        seen(keeper, "action_unshare", own.ids)
        self.assertFalse(own.exists())
        seen(admin, "action_unshare", other.ids)
        self.assertFalse(other.exists())
