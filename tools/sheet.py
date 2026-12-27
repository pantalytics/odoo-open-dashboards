"""A small writer for Odoo spreadsheet dashboards (o-spreadsheet JSON).

`tools/build_dashboards.py` describes each dashboard with these helpers and
writes the JSON files the module ships. The format is the one Odoo 19's own
`spreadsheet_dashboard_*` files use (o-spreadsheet 18.5); the content is ours.
"""

import json
import uuid

VERSION = "18.5.10"
LOCALE = {
    "name": "English (US)",
    "code": "en_US",
    "thousandsSeparator": ",",
    "decimalSeparator": ".",
    "dateFormat": "mm/dd/yyyy",
    "timeFormat": "hh:mm:ss",
    "formulaArgSeparator": ",",
    "weekStart": 1,
}
# The cell styles every dashboard shares: 1 a section title, 2 a muted label.
STYLES = {
    "1": {"textColor": "#01666b", "bold": True, "fontSize": 16},
    "2": {"textColor": "#434343", "bold": True, "fontSize": 11},
    "3": {"fillColor": "#f2f2f2"},
    "4": {"align": "left"},
}
# In pixels, those of the cells in points. On a phone it stands beside a button.
TITLE = {"color": "#01666b", "bold": True, "fontSize": 18}
# Who reads gets these in their own notation (`localize` in dashboard_texts.py).
FORMATS = {
    "1": LOCALE["dateFormat"],
    "2": LOCALE["dateFormat"] + " " + LOCALE["timeFormat"].replace(":ss", ""),
}
DAY, MINUTE = 1, 2
BORDERS = {"1": {"bottom": {"style": "thin", "color": "#CCCCCC"}}}
CARD_COLORS = ("#EFF6FF", "#FFF7ED", "#F0FDF4", "#FEF2F2")
CARD_WIDTH, CARD_HEIGHT, CARD_GAP = 220, 105, 10
DEFAULT_ROW, TITLE_ROW = 23, 40
# Two blocks of three columns (a pivot is a label and two measures) with a
# gap between them; a list runs across both. All of it fits beside the list of
# dashboards and a scroll bar on a screen of 1440.
COLUMNS = (230, 130, 130, 110, 230, 130, 130, 110)
FULL_WIDTH = sum(COLUMNS[:7])
HALF_WIDTH = sum(COLUMNS[:3])


def stable_id(*parts):
    """An id that stays the same between builds, so a rebuild is a clean diff."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "pan_dashboards/" + "/".join(parts)))


def col_name(index):
    return chr(ord("A") + index)


# Of a chart with two series. Which comes first is up to the figures, so neither says
# good or bad.
SERIES_COLORS = ["#4EA7F2", "#F2A93B"]


def ratio(part, whole, formula="={}"):
    """One figure over another: 0 when there is nothing to divide by, an error when
    the reader may not see it."""
    return formula.format(f"IF(ISERROR({part}), {part}, IFERROR({part}/{whole}, 0))")


def _table(range_):
    return {
        "range": range_,
        "type": "static",
        "config": {
            "hasFilters": False,
            "totalRow": False,
            "firstColumn": False,
            "lastColumn": False,
            "numberOfHeaders": 1,
            "bandedRows": True,
            "bandedColumns": False,
            "automaticAutofill": True,
            "styleId": "None",
        },
    }


class Dashboard:
    """One dashboard: a visible sheet with cards, charts and tables, and a
    Data sheet holding the figures the cards point at."""

    def __init__(self, key, period_label="Period", period_default="year_to_date"):
        self.key = key
        self.cells, self.styles, self.borders = {}, {}, {}
        self.formats = {}
        self.figures, self.tables, self.rows = [], [], {}
        self.data_cells, self.data_styles = {}, {}
        self.pivots, self.lists, self.menus = {}, {}, {}
        self.filter_id = stable_id(key, "filter", "period")
        # Without a label there is no Period: every figure is of today.
        self.filters = [
            {
                "id": self.filter_id,
                "type": "date",
                "label": label,
                "defaultValue": period_default,
            }
            for label in [period_label]
            if label
        ]
        self.cards = 0
        # The last row with something in it: the sheet ends there, and so does
        # what is printed.
        self.last_row = 0
        self.data_row = 1
        self.data_cells["A1"] = '=_t("KPI")'
        self.data_cells["B1"] = '=_t("Value")'
        self.data_cells["C1"] = '=_t("Shown")'
        self.data_styles["A1:C1"] = 2

    # -- data sources --------------------------------------------------
    def _matching(self, period_field, field_type):
        if not period_field:
            return {}
        return {
            self.filter_id: {"chain": period_field, "type": field_type, "offset": 0}
        }

    def pivot(
        self,
        name,
        model,
        domain,
        measures,
        rows=(),
        columns=(),
        sort=None,
        period=None,
        period_type="date",
    ):
        """A pivot data source. `measures` are (field, label) pairs, without a label
        for the name of the field; `field:count` counts the records that have it.
        `rows` are fields, a date with its granularity (`week:week`), last first.
        `period` is the date field the dashboard's Period filter narrows. The name
        stands above the first column of a table: say what is in it. Odoo finds no
        text to translate in a pivot: only use a label that is a title, a card or a
        header too."""
        pid = str(len(self.pivots) + 1)
        pivot = {
            "type": "ODOO",
            "id": pid,
            "formulaId": pid,
            "name": name,
            "model": model,
            "domain": domain,
            "context": {},
            "measures": [
                {
                    "id": f,
                    "fieldName": f.split(":")[0],
                    **({"aggregator": f.split(":")[1]} if ":" in f else {}),
                    **({"userDefinedName": label} if label else {}),
                }
                for f, label in measures
            ],
            "rows": [
                {"fieldName": f.split(":")[0], "granularity": f.split(":")[1]}
                | {"order": "desc"}
                if ":" in f
                else {"fieldName": f}
                for f in rows
            ],
            "columns": [{"fieldName": f} for f in columns],
            "fieldMatching": self._matching(period, period_type),
        }
        if sort:
            pivot["sortedColumn"] = {"measure": sort, "order": "desc", "domain": []}
        self.pivots[pid] = pivot
        return pid

    def list(
        self, name, model, domain, columns, order, period=None, period_type="date"
    ):
        lid = str(len(self.lists) + 1)
        self.lists[lid] = {
            "id": lid,
            "name": name,
            "model": model,
            "domain": domain,
            "context": {},
            "columns": list(columns),
            "orderBy": [{"name": f, "asc": asc} for f, asc in order],
            "fieldMatching": self._matching(period, period_type),
        }
        return lid

    # -- the Data sheet ------------------------------------------------
    def kpi(self, label, formula, shown=None):
        """A figure on the Data sheet. Returns the cell a card shows."""
        self.data_row += 1
        r = self.data_row
        self.data_cells[f"A{r}"] = f'=_t("{label}")'
        self.data_cells[f"B{r}"] = formula
        self.data_cells[f"C{r}"] = shown or f"=FORMAT.LARGE.NUMBER(B{r})"
        return f"Data!C{r}", f"B{r}"

    # -- the visible sheet ---------------------------------------------
    def card(self, title, key_cell, note=None, note_cell=None):
        """A card. The note stands after the figure in `note_cell`, and is not
        shown without one."""
        i = self.cards
        self.cards += 1
        fid = stable_id(self.key, "card", title)
        data = {
            "type": "scorecard",
            "title": {"text": title, "color": "#434343", "bold": True},
            "background": CARD_COLORS[i % len(CARD_COLORS)],
            "keyValue": key_cell,
            "baselineMode": "text",
            "baselineColorDown": "#DC6965",
            "baselineColorUp": "#00A04A",
            "humanize": False,
            "chartId": fid,
        }
        if note_cell:
            data["baseline"] = note_cell
        if note:
            data["baselineDescr"] = {"text": note}
        self.figures.append(
            {
                "id": fid,
                "tag": "chart",
                "width": CARD_WIDTH,
                "height": CARD_HEIGHT,
                "col": 0,
                "row": 0,
                "offset": {"x": i * (CARD_WIDTH + CARD_GAP), "y": 11},
                "data": data,
            }
        )
        self.rows.setdefault("0", {"size": 130})

    def figure(
        self,
        title,
        model,
        domain,
        measure="__count",
        label=None,
        period=None,
        period_type="date",
    ):
        """A card with one figure of its own. Returns its cell on the Data sheet."""
        pid = self.pivot(
            title,
            model,
            domain,
            [(measure, label)],
            period=period,
            period_type=period_type,
        )
        shown, raw = self.kpi(title, f'=PIVOT.VALUE({pid},"{measure}")')
        self.card(title, shown)
        return raw

    def share(self, title, label, part, whole):
        """A card that shows one figure as a percentage of another, both a cell of
        the Data sheet. It opens the records of the first."""
        shown, raw = self.kpi(label, ratio(part, whole))
        self.data_cells[shown.split("!")[1]] = f'=TEXT({raw},"0%")'
        self.card(title, shown)

    def title(self, cell, text, view=None):
        """The title of a table; with `view`, a link to the records behind it. A chart
        has its own."""
        if view:
            model, view_type, domain, context = view
            views = [[False, view_type], [False, "form"], [False, "search"]]
            if view_type != "list":
                views = [[False, view_type], [False, "list"], [False, "search"]]
            link = {
                "viewType": view_type,
                "action": {
                    "domain": domain,
                    "context": context,
                    "modelName": model,
                    "views": views,
                },
                "threshold": 0,
                "name": text,
            }
            self.cells[cell] = (
                f"[{text}](odoo://view/{json.dumps(link, separators=(',', ':'))})"
            )
        else:
            self.cells[cell] = f'=_t("{text}")'
        self.styles[cell] = 1
        row = int("".join(ch for ch in cell if ch.isdigit())) - 1
        self.rows[str(row)] = {"size": TITLE_ROW}

    def chart(
        self,
        title,
        kind,
        model,
        measure,
        groupby,
        domain,
        col,
        row,
        width=FULL_WIDTH,
        height=330,
        period=None,
        period_type="date",
        menu=None,
    ):
        """An Odoo graph (kind: line, bar or pie) that ends where a table would that
        starts at (col, row): its title stands on the row above, as those of the tables
        do. In the graph and not in a cell, for a phone shows no cells. `groupby` is a
        field, or a list: the axis, then what each point is split by."""
        groups = [groupby] if isinstance(groupby, str) else list(groupby)
        fid = stable_id(self.key, "chart", title)
        data = {
            "type": f"odoo_{kind}",
            "title": {"text": title, **TITLE},
            "background": "#FFFFFF",
            "legendPosition": (
                "right" if kind == "pie" else "top" if len(groups) > 1 else "none"
            ),
            "metaData": {
                "groupBy": groups,
                "measure": measure,
                "order": None,
                "resModel": model,
                "mode": kind,
            },
            "searchParams": {
                "comparison": None,
                "context": {},
                "domain": domain,
                "groupBy": groups,
                "orderBy": [],
            },
            "dataSets": (
                [{}]
                if len(groups) == 1
                else [{"backgroundColor": color} for color in SERIES_COLORS]
            ),
            "stacked": False,
            "verticalAxisPosition": "left",
            "chartId": fid,
            "fieldMatching": self._matching(period, period_type),
        }
        if kind == "line":
            data["fillArea"] = True
            data["cumulatedStart"] = False
            data["metaData"]["cumulatedStart"] = False
        self.figures.append(
            {
                "id": fid,
                "tag": "chart",
                "width": width,
                "height": height + TITLE_ROW,
                "col": col,
                "row": row - 1,
                "offset": {"x": 0, "y": 8},
                "data": data,
            }
        )
        self.rows[str(row - 1)] = {"size": TITLE_ROW}
        self.last_row = max(self.last_row, row + (height + 8) // DEFAULT_ROW + 1)
        if menu:
            self.menus[fid] = menu

    def pivot_table(self, cell, pid, rows=10):
        self.cells[cell] = f"=PIVOT({pid}, {rows}, FALSE, FALSE)"
        # Here Odoo finds what stands above its columns.
        pivot = self.pivots[pid]
        labels = [m["userDefinedName"] for m in pivot["measures"] if len(m) > 2]
        for i, label in enumerate([pivot["name"], *labels]):
            self.data_cells[f"{col_name(4 + i)}{pid}"] = f'=_t("{label}")'
        self.last_row = max(self.last_row, int(cell[1:]) + rows)

    def list_table(self, top_left, lid, columns, labels, rows=10, formats=()):
        """ODOO.LIST cells: a header row, then `rows` records. `formats` for a time of
        which the day (DAY) or the hour and minute (MINUTE) is enough."""
        col0 = ord(top_left[0]) - ord("A")
        row0 = int(top_left[1:])
        for i, field in enumerate(columns):
            col = col_name(col0 + i)
            label = labels.get(field)
            header = f'=ODOO.LIST.HEADER({lid}, "{field}"'
            header += f', _t("{label}"))' if label else ")"
            self.cells[f"{col}{row0}"] = header
            if field in formats:
                moments = f"{col}{row0 + 1}:{col}{row0 + rows}"
                self.formats[moments] = formats[field]
                self.styles[moments] = 4
            for n in range(1, rows + 1):
                self.cells[f"{col}{row0 + n}"] = f'=ODOO.LIST({lid},{n},"{field}")'
        self.last_row = max(self.last_row, row0 + rows)
        last = col_name(col0 + len(columns) - 1)
        self.tables.append(_table(f"{top_left}:{last}{row0 + rows}"))
        self.borders[f"{top_left}:{last}{row0}"] = 1

    # -- output --------------------------------------------------------
    def json(self):
        dashboard = {
            "id": "sheet1",
            "name": "Dashboard",
            "colNumber": 8,
            "rowNumber": self.last_row + 2,
            "rows": self.rows,
            "cols": {str(i): {"size": s} for i, s in enumerate(COLUMNS)},
            "merges": [],
            "cells": self.cells,
            "styles": self.styles,
            "formats": self.formats,
            "borders": self.borders,
            "conditionalFormats": [],
            "dataValidationRules": [],
            "figures": self.figures,
            "tables": self.tables,
            "areGridLinesVisible": False,
            "isVisible": True,
            "headerGroups": {"ROW": [], "COL": []},
            "comments": {},
        }
        data = dict(
            dashboard,
            id="sheet2",
            name="Data",
            colNumber=5,
            rowNumber=max(30, self.data_row + 5),
            rows={},
            cols={
                "0": {"size": 220},
                "1": {"size": 140},
                "2": {"size": 140},
                "4": {"size": 140},
            },
            cells=self.data_cells,
            styles=self.data_styles,
            formats={},
            borders={},
            figures=[],
            tables=[],
            areGridLinesVisible=True,
        )
        book = {
            "version": VERSION,
            "sheets": [dashboard, data],
            "styles": STYLES,
            "formats": FORMATS,
            "borders": BORDERS,
            "revisionId": "START_REVISION",
            "uniqueFigureIds": True,
            "settings": {"locale": LOCALE},
            "pivots": self.pivots,
            "pivotNextId": len(self.pivots) + 1,
            "lists": self.lists,
            "listNextId": len(self.lists) + 1,
            "globalFilters": self.filters,
            "customTableStyles": {},
            "chartOdooMenusReferences": self.menus,
        }
        return json.dumps(book, indent=1, sort_keys=True) + "\n"
