# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The texts of our dashboards in the language of the reader.

Odoo does most of it. It takes the texts out of the files `*_dashboard.json` into
the translations of the module: every `_t("...")` in a cell, the label of a link,
the titles of charts and cards, and the filters. The browser looks them up when it
shows a dashboard that has an external id of that module.

Two functions for the rest, with the same translations (`words`). Only a text that
is exactly ours has one: what somebody typed stays as it is.
"""

import json
import re

from odoo.tools.translate import code_translations

LINK = re.compile(r"\[(.+)\]\(odoo://view/(.+)\)")
TERM = re.compile(r'_t\("([^"]*)"\)')


def words(module, lang):
    """The Dutch (say) of every text Odoo took out of the files of `module`."""
    if not lang or lang == "en_US":
        return {}
    found = code_translations.get_web_translations(module, lang)["messages"]
    return {message["id"]: message["string"] for message in found}


def _cells(book):
    for sheet in book.get("sheets", []):
        cells = sheet.get("cells", {})
        for place, content in cells.items():
            if isinstance(content, str):
                yield cells, place, content


def _titles(book):
    """What holds the title and the notes of each chart and card."""
    for sheet in book.get("sheets", []):
        for figure in sheet.get("figures", []):
            data = figure.get("data", {})
            for key in ("title", "baselineDescr", "keyDescr"):
                if isinstance(data.get(key), dict) and data[key].get("text"):
                    yield data[key]


def translate_names(book, words):
    """What Odoo leaves in English for a reader: the names and columns of pivots and
    lists, the name of the screen behind a link, and the titles of cards in a shared
    copy or an xlsx."""

    def say(holder, key):
        if holder.get(key) in words:
            holder[key] = words[holder[key]]

    for pivot in book.get("pivots", {}).values():
        say(pivot, "name")
        for measure in pivot.get("measures", []):
            say(measure, "userDefinedName")
    for list_ in book.get("lists", {}).values():
        say(list_, "name")
    for title in _titles(book):
        say(title, "text")
    for cells, place, content in _cells(book):
        if link := LINK.fullmatch(content):
            try:
                view = json.loads(link[2])
            except ValueError:
                continue  # typed by hand
            say(view, "name")
            cells[place] = f"[{link[1]}](odoo://view/{json.dumps(view)})"


def translate_all(book, words):
    """All of it, for a copy: that has no external id, so Odoo translates nothing."""
    translate_names(book, words)
    for cells, place, content in _cells(book):
        if link := LINK.fullmatch(content):
            label = words.get(link[1], link[1])
            cells[place] = f"[{label}](odoo://view/{link[2]})"
        elif content.startswith("="):
            cells[place] = TERM.sub(
                lambda term: f'_t("{words.get(term[1], term[1])}")', content
            )
    for filter_ in book.get("globalFilters", []):
        filter_["label"] = words.get(filter_["label"], filter_["label"])
