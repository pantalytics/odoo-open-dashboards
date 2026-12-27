# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import json
import re

import polib

from odoo import Command
from odoo.tests import TransactionCase, tagged
from odoo.tools import file_path
from odoo.tools.translate import TranslationModuleReader

from .. import own_texts
from ..dashboard_texts import translate_names
from ..models.spreadsheet_dashboard import DASHBOARDS, load_file

MODULES = ["spreadsheet_oca", "spreadsheet_dashboard_oca", "pan_dashboards"]


def speak_dutch(env):
    env["res.lang"]._activate_lang("en_US")
    env["res.lang"]._activate_lang("nl_NL")
    modules = env["ir.module.module"].search([("name", "in", MODULES)])
    modules._update_translations(["nl_NL"])


def book_of(dashboard):
    return json.loads(base64.b64decode(dashboard.spreadsheet_binary_data))


def texts(book):
    """Every text a reader sees that is not a figure or a field of Odoo."""
    for sheet in book["sheets"]:
        for content in sheet["cells"].values():
            if link := re.match(r"\[(.+)\]\(odoo://view/(.+)\)$", content):
                yield from (link[1], json.loads(link[2])["name"])
            elif content.startswith("="):
                yield from re.findall(r'_t\("([^"]*)"\)', content)
            else:
                yield content
        for figure in sheet["figures"]:
            for key in ("title", "baselineDescr"):
                if key in figure["data"]:
                    yield figure["data"][key]["text"]
    for pivot in book["pivots"].values():
        yield pivot["name"]
        for measure in pivot["measures"]:
            if "userDefinedName" in measure:
                yield measure["userDefinedName"]
    yield from (filter_["label"] for filter_ in book["globalFilters"])


def placeholders(text):
    return sorted(re.findall(r"%\(\w+\)s|%s", text))


@tagged("post_install", "-at_install")
class TestDutchComplete(TransactionCase):
    def test_every_string_of_ours_has_dutch(self):
        """A new label, title or error without Dutch stops here. Add it to i18n/nl.po."""
        path = file_path("pan_dashboards/i18n/nl.po")
        dutch = {e.msgid: e for e in polib.pofile(path) if not e.obsolete}
        missing = set()
        for _module, _type, _name, _id, source, *_rest in TranslationModuleReader(
            self.env.cr, modules=["pan_dashboards"]
        ):
            entry = dutch.get(source)
            if not entry or not entry.msgstr or entry.fuzzy:
                missing.add(source)
        self.assertFalse(missing)

    def test_odoo_finds_every_text_of_a_dashboard(self):
        """In the browser only what Odoo took out of the file has a translation."""
        found = {
            entry.msgid
            for entry in polib.pofile(file_path("pan_dashboards/i18n/nl.po"))
            if any(place.endswith(".json") for place, _line in entry.occurrences)
        }
        for spec in DASHBOARDS:
            for name in spec["files"]:
                with self.subTest(file=name):
                    self.assertFalse(set(texts(json.loads(load_file(name)))) - found)

    def test_dutch_keeps_the_placeholders(self):
        for folder in ("i18n", "i18n_extra"):
            for entry in polib.pofile(file_path(f"pan_dashboards/{folder}/nl.po")):
                self.assertEqual(
                    placeholders(entry.msgid), placeholders(entry.msgstr), entry.msgid
                )

    def test_dutch_for_oca_still_fits(self):
        """What we translate in OCA's screens is still there, word for word."""
        speak_dutch(self.env)
        for entry in polib.pofile(file_path("pan_dashboards/i18n_extra/nl.po")):
            for place, _line in entry.occurrences:
                kind, where, xml_id = (place.split(":", 2) + [""])[:3]
                if kind == "code":
                    with open(file_path(where.removeprefix("addons/"))) as source:
                        words = " ".join(source.read().split())
                    self.assertIn(entry.msgid, words, place)
                    continue
                name = where.split(",")[1]
                record = self.env.ref(xml_id, raise_if_not_found=False)
                self.assertTrue(record, f"{xml_id} is gone")
                english = record.with_context(lang="en_US")[name]
                if kind == "model_terms":
                    terms = record._fields[name].get_trans_terms(english)
                    self.assertIn(entry.msgid, terms, xml_id)
                elif entry.msgid != entry.msgstr:
                    dutch = record.with_context(lang="nl_NL")[name]
                    self.assertNotEqual(dutch, english, f"{xml_id} {name}")

    def test_words_oca_has_wrong(self):
        speak_dutch(self.env)
        dutch = self.env(context={"lang": "nl_NL"})
        arch = dutch["spreadsheet.spreadsheet"].get_view(view_type="list")["arch"]
        self.assertIn('string="Bewerken"', arch)
        window = dutch.ref("spreadsheet_oca.spreadsheet_spreadsheet_import_act_window")
        self.assertEqual(window.name, "Toevoegen aan spreadsheet")


@tagged("post_install", "-at_install")
class TestDutchDashboards(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        speak_dutch(cls.env)
        cls.Dashboard = cls.env["spreadsheet.dashboard"].with_context(lang="nl_NL")
        cls.Dashboard._pan_create_dashboards()
        cls.receivables = cls.Dashboard._pan_existing("receivables").with_context(
            lang="nl_NL"
        )

    def read(self, dashboard):
        return json.loads(dashboard._get_serialized_readonly_dashboard())

    def test_names_are_in_the_language_of_the_reader(self):
        self.assertEqual(self.receivables.name, "Kas en debiteuren")
        english = self.receivables.with_context(lang="en_US")
        self.assertEqual(english.name, "Cash and receivables")

    def test_a_dashboard_made_later_has_both_names(self):
        """Whoever made it, everybody reads it in their own language."""
        for lang in ("nl_NL", "en_US"):
            self.receivables.unlink()
            made, _skipped = self.Dashboard.with_context(
                lang=lang
            )._pan_create_dashboards()
            self.receivables = made
            for reader, name in (
                ("nl_NL", "Kas en debiteuren"),
                ("en_US", "Cash and receivables"),
            ):
                self.assertEqual(made.with_context(lang=reader).name, name)

    def test_the_reader_gets_every_text_in_dutch(self):
        self.env.user.lang = "nl_NL"  # the notation follows the user
        body = self.read(self.receivables)
        self.assertEqual(body["translation_namespace"], "pan_dashboards")
        book = body["snapshot"]
        self.assertIn("Klant", [p["name"] for p in book["pivots"].values()])
        titles = [f["data"]["title"]["text"] for f in book["sheets"][0]["figures"]]
        self.assertIn("Verlopen", titles)
        self.assertEqual(book["settings"]["locale"]["code"], "nl_NL")
        self.assertEqual(book["settings"]["locale"]["decimalSeparator"], ",")
        english = self.read(self.receivables.with_context(lang="en_US"))["snapshot"]
        self.assertIn("Customer", [p["name"] for p in english["pivots"].values()])

    def test_days_and_times_in_the_notation_of_the_reader(self):
        """A deadline is a day, a pick-up has its hour and minutes: no seconds."""
        self.env["res.lang"]._lang_get("en_US").time_format = "%I:%M:%S %p"
        for lang, day, minute in (
            ("nl_NL", "dd-mm-yyyy", "dd-mm-yyyy hh:mm"),
            ("en_US", "mm/dd/yyyy", "mm/dd/yyyy hh:mm a"),
        ):
            self.env.user.lang = lang
            for book in (
                self.read(self.receivables)["snapshot"],
                self.copy_for(lang),
            ):
                self.assertEqual(book["formats"], {"1": day, "2": minute})

    def test_a_copy_without_a_language(self):
        """The user of a script has none, and English can be off."""
        self.env.user.lang = False
        self.env.flush_all()
        self.env.cr.execute("UPDATE res_lang SET active = FALSE WHERE code = 'en_US'")
        self.env.invalidate_all()
        self.env.registry.clear_all_caches()
        copy = self.receivables.with_context(lang=False).copy()
        self.assertEqual(book_of(copy)["formats"], book_of(self.receivables)["formats"])

    def test_a_format_somebody_chose_stays(self):
        self.env.user.lang = "nl_NL"
        book = book_of(self.receivables)
        book["formats"]["3"] = "yyyy-mm-dd"
        content = base64.b64encode(json.dumps(book).encode())
        self.receivables.spreadsheet_binary_data = content
        read = self.read(self.receivables)["snapshot"]
        self.assertEqual(read["formats"]["3"], "yyyy-mm-dd")

    def test_reading_and_editing_leave_what_is_stored(self):
        before = self.receivables.spreadsheet_binary_data
        self.read(self.receivables)
        data = self.receivables.get_spreadsheet_data()
        self.assertEqual(data["translation_namespace"], "pan_dashboards")
        self.assertIn("Top debtors", json.dumps(data["spreadsheet_raw"]))
        self.assertEqual(self.receivables.spreadsheet_binary_data, before)

    def test_a_link_typed_by_hand(self):
        cells = {"A1": "[Overdue](odoo://view/typed by hand)"}
        translate_names({"sheets": [{"cells": cells}]}, {"Overdue": "Verlopen"})
        self.assertEqual(cells["A1"], "[Overdue](odoo://view/typed by hand)")

    def test_what_somebody_typed_stays(self):
        book = book_of(self.receivables)
        book["sheets"][0]["cells"]["J1"] = "Overdue"
        book["sheets"][0]["figures"][0]["data"]["title"]["text"] = "Cash at hand"
        book["pivots"]["1"]["name"] = "Our cash"
        content = base64.b64encode(json.dumps(book).encode())
        self.receivables.spreadsheet_binary_data = content
        self.env["spreadsheet.dashboard"]._pan_update_untouched(set())
        for read in (
            self.read(self.receivables)["snapshot"],
            book_of(self.receivables.copy()),
        ):
            self.assertEqual(read["sheets"][0]["cells"]["J1"], "Overdue")
            figure = read["sheets"][0]["figures"][0]
            self.assertEqual(figure["data"]["title"]["text"], "Cash at hand")
            self.assertEqual(read["pivots"]["1"]["name"], "Our cash")

    def test_a_dashboard_of_a_customer_stays(self):
        """Also one that has our words in it."""
        book = json.loads(load_file("receivables_dashboard.json"))
        own = self.Dashboard.create(
            {
                "name": "Ours",
                "dashboard_group_id": self.receivables.dashboard_group_id.id,
                "spreadsheet_binary_data": base64.b64encode(json.dumps(book).encode()),
                "group_ids": [Command.link(self.env.ref("base.group_user").id)],
            }
        )
        read = self.read(own)
        self.assertFalse(read["translation_namespace"])
        read["snapshot"]["settings"] = book["settings"]
        self.assertEqual(read["snapshot"], book)
        self.assertEqual(book_of(own.copy()), book)

    def copy_for(self, lang):
        self.env.user.lang = lang  # the notation follows the user
        return book_of(self.receivables.with_context(lang=lang).copy())

    def test_a_copy_is_in_the_language_of_who_makes_it(self):
        dutch, english = (self.copy_for(lang) for lang in ("nl_NL", "en_US"))
        english.pop("formats")  # in the notation of who made it
        stored = book_of(self.receivables)
        stored.pop("formats")
        self.assertEqual(english, stored)
        words = set(texts(dutch))
        self.assertIn("Grootste debiteuren", words)
        self.assertFalse(words & {"Top debtors", "Overdue", "Period", "Customer"})

    def test_a_name_somebody_gave_stays(self):
        english = self.receivables.with_context(lang="en_US")
        english.name = "Our money"
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE spreadsheet_dashboard SET name = name - 'nl_NL' WHERE id = %s",
            [self.receivables.id],
        )
        group = self.env.ref("pan_dashboards.mis_report_pl")
        self.env.cr.execute(
            "UPDATE mis_report SET name = name - 'nl_NL' WHERE id = %s", [group.id]
        )
        self.env.invalidate_all()
        own_texts.keep(self.env)
        speak_dutch(self.env)
        self.env.invalidate_all()
        self.assertEqual(self.receivables.name, "Our money")
        report = group.with_context(lang="nl_NL")
        self.assertNotEqual(report.name, group.with_context(lang="en_US").name)
