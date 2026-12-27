# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What a spreadsheet dashboard reads, checked against a registry.

`problems(env, data)` walks every pivot, list, chart, link, filter matching
and formula of an o-spreadsheet JSON and returns what does not resolve: a
model that is not installed, a field that is gone, a measure that cannot be
summed, a group-by on a field that is not stored, a selection value the field
does not have, a formula pointing at a pivot or list that does not exist, a
menu that is gone. The module uses it to decide whether an app's dashboard
can be made; the tests use it so that an upgrade that renames a field fails
CI instead of showing an empty card.
"""

import re

from odoo.addons.spreadsheet.utils.validate_data import (
    menus_xml_ids_in_spreadsheet,
    odoo_charts,
    odoo_view_links,
)

PIVOT_VALUE = re.compile(
    r'PIVOT(?:\.VALUE|\.HEADER)?\(\s*"?(\d+)"?\s*(?:,\s*"([^"]+)")?'
)
LIST_CALL = re.compile(
    r'ODOO\.LIST(?:\.HEADER)?\(\s*"?(\d+)"?\s*,\s*(?:\d+\s*,\s*)?"([^"]+)"'
)


def models_of(data):
    """Every model the file reads."""
    found = {
        p["model"]
        for p in data.get("pivots", {}).values()
        if p.get("type", "ODOO") == "ODOO"
    }
    found |= {li["model"] for li in data.get("lists", {}).values()}
    found |= {c["metaData"]["resModel"] for c in odoo_charts(data)}
    found |= {v["action"]["modelName"] for v in odoo_view_links(data)}
    return found


class _Checker:
    def __init__(self, env, label):
        self.env = env
        self.label = label
        self.errors = []

    def err(self, where, message):
        self.errors.append(f"{self.label}: {where}: {message}")

    def field(self, model, chain, where):
        """Resolve 'a.b.c' from `model`; returns the last field or None."""
        if model not in self.env:
            self.err(where, f"model {model} is not installed")
            return None
        current, field = model, None
        for name in chain.split("."):
            field = self.env[current]._fields.get(name)
            if field is None:
                self.err(where, f"{current} has no field {name}")
                return None
            if field.relational:
                current = field.comodel_name
        return field

    def groupby(self, model, spec, where):
        name, _sep, interval = spec.partition(":")
        field = self.field(model, name, where)
        if field is None:
            return
        if not field._description_groupable(self.env):
            self.err(where, f"cannot group {model} by {name}")
        if interval and field.type not in ("date", "datetime"):
            self.err(where, f"{model}.{name} is not a date, cannot group by {interval}")

    def measure(self, model, name, where, aggregator=None):
        if name == "__count":
            return
        field = self.field(model, name, where)
        if field is None or (aggregator == "count" and field.store):
            return
        countable = field.store and field.type in ("many2one", "reference")
        if not (countable or field._description_aggregator(self.env)):
            self.err(where, f"{model}.{name} cannot be summed in a pivot")

    def domain(self, model, domain, where):
        for leaf in domain if isinstance(domain, list) else []:
            if not isinstance(leaf, (list, tuple)) or len(leaf) != 3:
                continue
            chain, operator, value = leaf
            field = self.field(model, chain, where)
            if field is None:
                continue
            if not field._description_searchable:
                self.err(where, f"{model}.{chain} cannot be searched")
            if field.type == "selection" and operator in ("=", "!=", "in", "not in"):
                allowed = {
                    key for key, _label in field._description_selection(self.env)
                }
                values = value if isinstance(value, (list, tuple)) else [value]
                for v in values:
                    if v is not False and v not in allowed:
                        self.err(where, f"{model}.{chain} has no value {v!r}")

    def matching(self, model, matching, where):
        for match in (matching or {}).values():
            if match.get("chain"):
                field = self.field(model, match["chain"], where)
                if field is not None and match.get("type") in ("date", "datetime"):
                    if field.type != match["type"]:
                        self.err(
                            where,
                            f"{model}.{match['chain']} is a {field.type}, the filter says {match['type']}",
                        )


def _measures(pivot):
    return {m.get("id") or m["fieldName"] for m in pivot["measures"]}


def problems(env, data, label="dashboard"):
    """Everything in `data` that does not resolve in `env`'s registry."""
    c = _Checker(env, label)
    pivots = data.get("pivots", {})
    lists = data.get("lists", {})
    for pid, pivot in pivots.items():
        if pivot.get("type", "ODOO") != "ODOO":
            continue
        where, model = f"pivot {pid} ({pivot.get('name')})", pivot["model"]
        if model not in env:
            c.err(where, f"model {model} is not installed")
            continue
        for measure in pivot["measures"]:
            if "computedBy" not in measure:
                c.measure(model, measure["fieldName"], where, measure.get("aggregator"))
        for dim in pivot.get("rows", []) + pivot.get("columns", []):
            c.groupby(model, dim["fieldName"], where)
        c.domain(model, pivot["domain"], where)
        c.matching(model, pivot.get("fieldMatching"), where)
        sort = (pivot.get("sortedColumn") or {}).get("measure")
        if sort and sort not in _measures(pivot):
            c.err(where, f"sorted on {sort}, which is not one of its measures")
    for lid, list_ in lists.items():
        where, model = f"list {lid} ({list_.get('name')})", list_["model"]
        if model not in env:
            c.err(where, f"model {model} is not installed")
            continue
        for name in list_["columns"]:
            c.field(model, name, where)
        for order in list_["orderBy"]:
            field = c.field(model, order["name"], where)
            if field is not None and not field._description_sortable(env):
                c.err(where, f"cannot sort {model} on {order['name']}")
        c.domain(model, list_["domain"], where)
        c.matching(model, list_.get("fieldMatching"), where)
    for chart in odoo_charts(data):
        meta, where = chart["metaData"], f"chart {chart['id']}"
        model = meta["resModel"]
        if model not in env:
            c.err(where, f"model {model} is not installed")
            continue
        c.measure(model, meta["measure"], where)
        for spec in meta["groupBy"]:
            c.groupby(model, spec, where)
        c.domain(model, chart["searchParams"]["domain"], where)
        c.matching(model, chart.get("fieldMatching"), where)
    for view in odoo_view_links(data):
        action, where = view["action"], f"link {view.get('name')}"
        if action["modelName"] not in env:
            c.err(where, f"model {action['modelName']} is not installed")
            continue
        c.domain(action["modelName"], action["domain"], where)
        for spec in action.get("context", {}).get("group_by", []):
            c.groupby(action["modelName"], spec, where)
    for xml_id in menus_xml_ids_in_spreadsheet(data):
        if not env.ref(xml_id, raise_if_not_found=False):
            c.err("menu", f"{xml_id} does not exist")
    _formulas(c, data, pivots, lists)
    return c.errors


def _formulas(c, data, pivots, lists):
    """PIVOT.VALUE / ODOO.LIST cells name a source that exists and a measure
    or column that source has."""
    for sheet in data.get("sheets", []):
        for ref, content in sheet.get("cells", {}).items():
            content = (
                content if isinstance(content, str) else content.get("content", "")
            )
            if not content.startswith("="):
                continue
            where = f"{sheet['name']}!{ref}"
            for pid, measure in PIVOT_VALUE.findall(content):
                pivot = pivots.get(pid)
                if pivot is None:
                    c.err(where, f"pivot {pid} does not exist")
                elif measure and "PIVOT.VALUE" in content:
                    if measure not in _measures(pivot):
                        c.err(where, f"pivot {pid} has no measure {measure}")
            for lid, column in LIST_CALL.findall(content):
                list_ = lists.get(lid)
                if list_ is None:
                    c.err(where, f"list {lid} does not exist")
                elif column not in list_["columns"]:
                    c.err(where, f"list {lid} has no column {column}")
