# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The Management dashboards, one per installed app.

They are made here rather than in an XML data file for two reasons. An app
that is not installed gets no dashboard (an XML record would fail on the
missing model). And a dashboard made with a `noupdate` external id is one
spreadsheet_dashboard_oca lets people edit: an upgrade does not put the
shipped version back over their changes.
"""

import base64
import hashlib
import json
import logging

from odoo import Command, api, models
from odoo.exceptions import AccessError
from odoo.tools.misc import file_path
from odoo.tools.translate import LazyTranslate

from ..dashboard_check import models_of, problems
from ..dashboard_texts import localize, translate_all, translate_names, words

_logger = logging.getLogger(__name__)
_lt = LazyTranslate(__name__)

MODULE = "pan_dashboards"
CREATED_PARAM = "pan_dashboards.created"
# Dashboards no file could be made for in this database (another helpdesk
# module than the one the file is built for, say). The registry hook does
# not try them again at every start; Refresh dashboards does.
FAILED_PARAM = "pan_dashboards.failed"
# Dashboards this module unpublished because an app they read was
# uninstalled; published again when it comes back. One a person
# unpublished is not in here and stays as they left it.
HIDDEN_PARAM = "pan_dashboards.hidden"

# key, name, the model that says the app is installed (and the `module`, for an app
# without a model of its own), who sees it, the files to try in order (the first
# whose every model and field resolves).
DASHBOARDS = [
    {
        "key": "sales",
        "name": _lt("Sales"),
        "app_model": "sale.report",
        "groups": ["sales_team.group_sale_manager"],
        "files": ["sales_dashboard.json"],
        "sequence": 10,
    },
    {
        "key": "receivables",
        "name": _lt("Cash and receivables"),
        "app_model": "account.move",
        "groups": ["account.group_account_manager"],
        "files": ["receivables_dashboard.json"],
        "sequence": 20,
    },
    {
        "key": "finance",
        "name": _lt("Finance"),
        "app_model": "pan.dashboards.profit",
        "module": "pan_accounting",
        "groups": ["account.group_account_manager"],
        "files": ["finance_dashboard.json"],
        "sequence": 25,
    },
    {
        "key": "crm",
        "name": _lt("Pipeline"),
        "app_model": "crm.lead",
        "groups": ["sales_team.group_sale_manager"],
        "files": ["crm_dashboard.json"],
        "sequence": 30,
    },
    {
        "key": "helpdesk",
        "name": _lt("Helpdesk"),
        "app_model": "helpdesk.ticket",
        "groups": ["helpdesk_mgmt.group_helpdesk_manager"],
        "files": ["helpdesk_sla_dashboard.json", "helpdesk_dashboard.json"],
        "sequence": 40,
    },
    {
        "key": "contracts",
        "name": _lt("Contracts"),
        "app_model": "pan.dashboards.recurring",
        "groups": ["account.group_account_manager"],
        "files": ["contracts_dashboard.json"],
        "sequence": 35,
    },
    {
        "key": "rental",
        "name": _lt("Rental"),
        "app_model": "pan.rental.report",
        "groups": ["sales_team.group_sale_manager"],
        "files": ["rental_dashboard.json"],
        "sequence": 36,
    },
    {
        "key": "manufacturing",
        "name": _lt("Manufacturing"),
        "app_model": "mrp.production",
        "groups": ["mrp.group_mrp_manager"],
        "files": [
            "manufacturing_quality_dashboard.json",
            "manufacturing_dashboard.json",
        ],
        "sequence": 50,
    },
    {
        "key": "planning",
        "name": _lt("Planning"),
        "app_model": "pan.planning.hours.report",
        "groups": ["pan_planning.group_planner"],
        "files": ["planning_dashboard.json"],
        "sequence": 60,
    },
    {
        "key": "timesheets",
        "name": _lt("Timesheets"),
        "app_model": "pan.timesheet.approval",
        "groups": ["hr_timesheet.group_hr_timesheet_approver"],
        "files": ["timesheets_dashboard.json"],
        "sequence": 70,
    },
    {
        "key": "marketing",
        "name": _lt("Marketing campaigns"),
        "app_model": "pan.campaign.start",
        "groups": ["mass_mailing.group_mass_mailing_user"],
        "files": ["marketing_dashboard.json"],
        "sequence": 80,
    },
]


def load_file(name):
    path = file_path(f"{MODULE}/data/dashboards/{name}")
    with open(path, "rb") as f:
        return f.read()


class SpreadsheetDashboard(models.Model):
    _inherit = "spreadsheet.dashboard"

    def _register_hook(self):
        """An app installed after this module: its dashboard appears at the
        next registry load. Only dashboards never made before, so one a
        person deleted stays deleted (Refresh dashboards brings it back).
        An app uninstalled: its dashboard is unpublished until it is back."""
        res = super()._register_hook()
        done = self._pan_keys(CREATED_PARAM) | self._pan_keys(FAILED_PARAM)
        todo = [
            s
            for s in self._pan_specs()
            if s["key"] not in done and self._pan_has_app(s)
        ]
        # A dashboard that cannot be read must never keep Odoo from starting.
        try:
            with self.env.cr.savepoint():
                if todo:
                    self.sudo()._pan_create_dashboards(todo)
                self.sudo()._pan_sync_files()
                self.sudo()._pan_sync_published()
        except Exception:
            _logger.exception("The Management dashboards were not brought up to date")
        return res

    def _compute_can_edit(self):
        """As spreadsheet_dashboard_oca: what an upgrade puts back is not
        edited. Here for everyone who manages dashboards, not only for who may
        read external ids, and for a dashboard with more than one of those."""
        fixed = set(self._pan_fixed_ids())
        for dashboard in self:
            dashboard.can_edit = dashboard._origin.id not in fixed

    @api.model
    def _search_can_edit(self, operator, value):
        if operator not in ("in", "not in"):
            return NotImplemented
        editable = (True in value) == (operator == "in")
        return [("id", "not in" if editable else "in", self._pan_fixed_ids())]

    @api.model
    def _pan_fixed_ids(self):
        data = (
            self.env["ir.model.data"]
            .sudo()
            .search(
                [
                    ("model", "=", self._name),
                    ("module", "!=", "__export__"),
                    ("noupdate", "=", False),
                ]
            )
        )
        return data.mapped("res_id")

    def _get_serialized_readonly_dashboard(self):
        """Readers get the changes made since the content was written too, and what
        Odoo does not translate of ours in their language, days included."""
        body = super()._get_serialized_readonly_dashboard()
        pending, ours = self._pan_messages(), self._pan_is_ours()
        if pending or ours:
            body = json.loads(body)
            body["revisions"] = pending
            if ours:
                translate_names(body["snapshot"], self._pan_words())
                localize(body["snapshot"], self._pan_locale())
            body = json.dumps(body)
        return body

    def _get_dashboard_translation_namespace(self):
        """Ours, also when somebody exported it: then it has an external id of
        __export__ as well, and Odoo takes the first."""
        return (
            MODULE
            if self._pan_is_ours()
            else super()._get_dashboard_translation_namespace()
        )

    def _pan_is_ours(self):
        mine = [("model", "=", self._name), ("res_id", "in", self.ids)]
        Data = self.env["ir.model.data"].sudo()
        return bool(Data.search_count([*mine, ("module", "=", MODULE)], limit=1))

    def _pan_words(self):
        """The translations of our texts for who reads this, none when it is not ours."""
        return words(MODULE, self.env.lang) if self._pan_is_ours() else {}

    def _pan_locale(self):
        """How the reader writes days and times; none for one without a language in
        a database without English."""
        lang = self.env["res.lang"]._lang_get(self.env.user.lang or "en_US")
        return lang and lang._odoo_lang_to_spreadsheet_locale()

    def get_spreadsheet_data(self):
        """For the editor, which leaves the content itself as it is."""
        namespace = self._get_dashboard_translation_namespace()
        return dict(super().get_spreadsheet_data(), translation_namespace=namespace)

    def copy_data(self, default=None):
        """A copy of ours is made in the language of who makes it."""
        result = super().copy_data(default)
        for dashboard, vals in zip(self, result):
            given = "spreadsheet_binary_data" in (default or {})
            if (
                dashboard.spreadsheet_binary_data
                and not given
                and dashboard._pan_is_ours()
            ):
                book = json.loads(base64.b64decode(dashboard.spreadsheet_binary_data))
                translate_all(book, dashboard._pan_words())
                localize(book, dashboard._pan_locale())
                content = base64.b64encode(json.dumps(book).encode())
                vals["spreadsheet_binary_data"] = content
        return result

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """Who manages dashboards edits and copies them. Here and not in a view
        of our own: an upgrade does not stop when the list looks different."""
        arch, view = super()._get_view(view_id, view_type, **options)
        for button in arch.xpath(
            "//button[@name='open_spreadsheet' or @name='copy'][@groups]"
        ):
            button.set("groups", "spreadsheet_dashboard.group_dashboard_manager")
        return arch, view

    @api.model
    def _pan_show_all_spreadsheets(self):
        """Without the filter My Sheets, which hides what is shared with you.
        An action somebody changed, or deleted, is left as it is."""
        action = self.env.ref(
            "spreadsheet_oca.spreadsheet_spreadsheet_act_window",
            raise_if_not_found=False,
        )
        if action and action.context == "{'search_default_mysheets': 1}":
            action.context = "{}"

    @api.model
    def _pan_group(self):
        """The group Management, made again when a dashboard needs it."""
        xml_id = f"{MODULE}.dashboard_group_management"
        group = self.env.ref(xml_id, raise_if_not_found=False)
        if not group:
            group = self.env["spreadsheet.dashboard.group"].create(
                {"name": "Management", "sequence": 5}
            )
            self._pan_name(group, _lt("Management"))
            self.env["ir.model.data"]._update_xmlids(
                [{"xml_id": xml_id, "record": group, "noupdate": True}]
            )
        return group

    @api.model
    def _pan_name(self, record, name):
        """The name in every language that is on, whoever made the record."""
        langs = {
            "en_US",
            *(code for code, _name in self.env["res.lang"].get_installed()),
        }
        record.update_field_translations(
            "name", {lang: name._translate(lang) for lang in langs}
        )

    @api.model
    def _pan_keys(self, param):
        value = self.env["ir.config_parameter"].sudo().get_param(param, "")
        return set(filter(None, value.split(",")))

    @api.model
    def _pan_set_keys(self, param, keys):
        if keys != self._pan_keys(param):
            self.env["ir.config_parameter"].sudo().set_param(
                param, ",".join(sorted(keys))
            )

    @api.model
    def _pan_has_app(self, spec):
        """Whether the app of a dashboard is installed. A host may start on new code
        before it updated the module: then the model is there, and Odoo does not know
        it yet."""
        module = spec.get("module")
        return (
            spec["app_model"] in self.env
            and bool(self.env["ir.model"]._get_id(spec["app_model"]))
            and (not module or module in self.env.registry._init_modules)
        )

    @api.model
    def _pan_sync_files(self):
        """An app that fills a dashboard further came or went, quality beside
        manufacturing say: the dashboard gets the file for the apps there are now.
        Not when somebody changed it."""
        for spec in self._pan_specs():
            dashboard = len(spec["files"]) > 1 and self._pan_existing(spec["key"])
            if not dashboard or not self._pan_has_app(spec):
                continue
            content = base64.b64decode(dashboard.spreadsheet_binary_data or b"")
            if content not in [load_file(name) for name in spec["files"]]:
                continue
            name, raw = self._pan_pick_file(spec)
            if name and raw != content and not dashboard._pan_changes():
                self._pan_write_file(dashboard, raw)
                _logger.info("Dashboard %s is now %s", spec["key"], name)

    @api.model
    def _pan_file_vals(self, raw):
        """The content of a file, and the models Odoo looks at to say it is empty."""
        found = [self.env["ir.model"]._get_id(m) for m in models_of(json.loads(raw))]
        return {
            "spreadsheet_binary_data": base64.b64encode(raw),
            "main_data_model_ids": [Command.set(sorted(found))],
        }

    @api.model
    def _pan_write_file(self, dashboard, raw):
        dashboard.write(self._pan_file_vals(raw))

    @api.model
    def _pan_sync_published(self):
        """Unpublish a Management dashboard whose models are gone, so nobody
        opens a sheet of errors; publish it again when they are back."""
        hidden = self._pan_keys(HIDDEN_PARAM)
        for spec in self._pan_specs():
            dashboard = self._pan_existing(spec["key"])
            if not dashboard:
                continue
            try:
                data = json.loads(base64.b64decode(dashboard.spreadsheet_binary_data))
                missing = {m for m in models_of(data) if m not in self.env}
                if not self._pan_has_app(spec):
                    missing.add(spec.get("module") or spec["app_model"])
            except (AttributeError, KeyError, TypeError, ValueError):
                # Somebody's own edit, a link typed by hand say: left alone.
                _logger.warning("Dashboard %s cannot be read", spec["key"])
                continue
            if missing and dashboard.is_published:
                dashboard.is_published = False
                hidden.add(spec["key"])
                _logger.info(
                    "Dashboard %s unpublished: %s not installed",
                    spec["key"],
                    ", ".join(sorted(missing)),
                )
            elif not missing and spec["key"] in hidden:
                dashboard.is_published = True
                hidden.discard(spec["key"])
                _logger.info("Dashboard %s published again", spec["key"])
        self._pan_set_keys(HIDDEN_PARAM, hidden)

    @api.model
    def _pan_specs(self):
        return DASHBOARDS

    @api.model
    def _pan_existing(self, key):
        return self.env.ref(f"{MODULE}.dashboard_{key}", raise_if_not_found=False)

    @api.model
    def _pan_pick_file(self, spec):
        """The first file of the spec whose every model and field is in this
        database, as (name, bytes); (None, problems) when none is."""
        found = []
        for name in spec["files"]:
            raw = load_file(name)
            errors = problems(self.env, json.loads(raw), label=name)
            if not errors:
                return name, raw
            found += errors
        return None, found

    @api.model
    def _pan_create_dashboards(self, specs=None):
        """Make the dashboard of every installed app that has none. Returns
        the dashboards made, and per dashboard name that could not be made
        the problems that stopped it."""
        made, skipped = self.browse(), {}
        keys = self._pan_keys(CREATED_PARAM)
        failed = self._pan_keys(FAILED_PARAM)
        lang = self.env.lang or "en_US"
        for spec in specs if specs is not None else self._pan_specs():
            if not self._pan_has_app(spec) or self._pan_existing(spec["key"]):
                continue
            name, raw = self._pan_pick_file(spec)
            if name is None:
                # A warning, once: the registry hook does not try it again.
                _logger.warning(
                    "Dashboard %s not made:\n%s", spec["key"], "\n".join(raw)
                )
                skipped[spec["name"]._translate(lang)] = raw
                failed.add(spec["key"])
                continue
            dashboard = self.create(
                {
                    "name": spec["name"]._translate(lang),
                    "dashboard_group_id": self._pan_group().id,
                    "sequence": spec["sequence"],
                    "group_ids": [
                        Command.set([self.env.ref(g).id for g in spec["groups"]])
                    ],
                    **self._pan_file_vals(raw),
                    "is_published": True,
                }
            )
            self.env["ir.model.data"]._update_xmlids(
                [
                    {
                        "xml_id": f"{MODULE}.dashboard_{spec['key']}",
                        "record": dashboard,
                        "noupdate": True,
                    }
                ]
            )
            self._pan_name(dashboard, spec["name"])
            _logger.info("Dashboard %s made from %s", spec["key"], name)
            made |= dashboard
            keys.add(spec["key"])
            failed.discard(spec["key"])
        self._pan_set_keys(CREATED_PARAM, keys)
        self._pan_set_keys(FAILED_PARAM, failed)
        return made, skipped

    @api.model
    def _pan_update_untouched(self, shipped):
        """Give the Management dashboards nobody changed the file of today: those
        whose content is a file shipped before (`shipped`, their sha256)."""
        for spec in self._pan_specs():
            dashboard = self._pan_existing(spec["key"])
            if not dashboard or not self._pan_has_app(spec):
                continue
            content = base64.b64decode(dashboard.spreadsheet_binary_data or b"")
            if hashlib.sha256(content).hexdigest() not in shipped:
                continue
            name, raw = self._pan_pick_file(spec)
            if name and not dashboard._pan_changes():
                self._pan_write_file(dashboard, raw)
                _logger.info("Dashboard %s updated from %s", spec["key"], name)

    @api.model
    def pan_refresh_dashboards(self):
        """Put back the Management dashboard of every installed app that has
        none, a deleted one included. Edited dashboards are left alone.
        Callable over the API, so a person's AI can do it too."""
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(
                self.env._("Only an administrator can refresh the dashboards.")
            )
        made, skipped = self.sudo()._pan_create_dashboards()
        return {
            "made": made.mapped("name"),
            "not_made": list(skipped),
            "problems": [line for lines in skipped.values() for line in lines],
        }
