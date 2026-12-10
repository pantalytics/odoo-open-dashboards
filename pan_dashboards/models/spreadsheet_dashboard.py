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
import json
import logging

from odoo import Command, api, models
from odoo.exceptions import AccessError
from odoo.tools.misc import file_path

from ..dashboard_check import models_of, problems

_logger = logging.getLogger(__name__)

MODULE = "pan_dashboards"
CREATED_PARAM = "pan_dashboards.created"

# key, name, the model that says the app is installed, who sees it, the
# files to try in order (the first whose every model and field resolves).
DASHBOARDS = [
    {
        "key": "sales",
        "name": "Sales",
        "app_model": "sale.report",
        "groups": ["sales_team.group_sale_manager"],
        "files": ["sales.json"],
        "sequence": 10,
    },
    {
        "key": "receivables",
        "name": "Cash and receivables",
        "app_model": "account.move",
        "groups": ["account.group_account_manager"],
        "files": ["receivables.json"],
        "sequence": 20,
    },
    {
        "key": "crm",
        "name": "Pipeline",
        "app_model": "crm.lead",
        "groups": ["sales_team.group_sale_manager"],
        "files": ["crm.json"],
        "sequence": 30,
    },
    {
        "key": "helpdesk",
        "name": "Helpdesk",
        "app_model": "helpdesk.ticket",
        "groups": ["helpdesk_mgmt.group_helpdesk_manager"],
        "files": ["helpdesk_sla.json", "helpdesk.json"],
        "sequence": 40,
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
        person deleted stays deleted (Refresh dashboards brings it back)."""
        res = super()._register_hook()
        made = self._pan_made_keys()
        todo = [
            s
            for s in self._pan_specs()
            if s["key"] not in made and s["app_model"] in self.env
        ]
        if todo:
            self.sudo()._pan_create_dashboards(todo)
        return res

    @api.model
    def _pan_specs(self):
        return DASHBOARDS

    @api.model
    def _pan_made_keys(self):
        value = self.env["ir.config_parameter"].sudo().get_param(CREATED_PARAM, "")
        return set(filter(None, value.split(",")))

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
        the dashboards made and the problems that stopped one."""
        made, skipped = self.browse(), []
        keys = self._pan_made_keys()
        group = self.env.ref(f"{MODULE}.dashboard_group_management")
        for spec in specs if specs is not None else self._pan_specs():
            if spec["app_model"] not in self.env or self._pan_existing(spec["key"]):
                continue
            name, raw = self._pan_pick_file(spec)
            if name is None:
                _logger.error("Dashboard %s not made:\n%s", spec["key"], "\n".join(raw))
                skipped += raw
                continue
            data = json.loads(raw)
            dashboard = self.create(
                {
                    "name": spec["name"],
                    "dashboard_group_id": group.id,
                    "sequence": spec["sequence"],
                    "spreadsheet_binary_data": base64.b64encode(raw),
                    "group_ids": [
                        Command.set([self.env.ref(g).id for g in spec["groups"]])
                    ],
                    "main_data_model_ids": [
                        Command.set(
                            [
                                self.env["ir.model"]._get_id(m)
                                for m in sorted(models_of(data))
                            ]
                        )
                    ],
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
            _logger.info("Dashboard %s made from %s", spec["key"], name)
            made |= dashboard
            keys.add(spec["key"])
        self.env["ir.config_parameter"].sudo().set_param(
            CREATED_PARAM, ",".join(sorted(keys))
        )
        return made, skipped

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
        return {"made": made.mapped("name"), "problems": skipped}
