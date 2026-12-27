# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The bills to pay by when they are due, counted against today for the reader."""

from odoo import fields, models
from odoo.tools import SQL

from .receivable import DEPENDS, open_items

DUE = [
    ("late", "Overdue"),
    ("week", "Within 7 days"),
    ("month", "Within 30 days"),
    ("later", "Later"),
]


class PanDashboardsPayable(models.Model):
    _name = "pan.dashboards.payable"
    _description = "Bill to pay"
    _auto = False
    _depends = DEPENDS
    _order = "date_due, id"
    _rec_name = "move_id"

    move_id = fields.Many2one("account.move", string="Bill", readonly=True)
    partner_id = fields.Many2one("res.partner", string="Vendor", readonly=True)
    company_id = fields.Many2one("res.company", readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    date_due = fields.Date(string="Due date", readonly=True)
    due = fields.Selection(DUE, readonly=True)
    amount_residual = fields.Monetary(string="To pay", readonly=True)
    amount_overdue = fields.Monetary(string="Overdue", readonly=True)

    def _read_group_orderby(self, order, groupby_terms, query):
        """From overdue to later, and not by the letters of the keys."""
        terms = dict(groupby_terms)
        if "due" in terms:
            keys = [key for key, _label in DUE]
            terms["due"] = SQL(
                "array_position(%s::text[], %s::text)", keys, terms["due"]
            )
        orderby = super()._read_group_orderby(order, terms, query)
        # Odoo adds the terms it sorts a vendor or a company on.
        groupby_terms.update({k: v for k, v in terms.items() if k != "due"})
        return orderby

    @property
    def _table_query(self):
        return SQL(
            """
            SELECT item.id,
                   item.move_id,
                   COALESCE(partner.commercial_partner_id, item.partner_id)
                       AS partner_id,
                   item.company_id,
                   item.date_due,
                   CASE
                       WHEN item.date_due < %(today)s::date THEN 'late'
                       WHEN item.date_due <= %(today)s::date + 7 THEN 'week'
                       WHEN item.date_due <= %(today)s::date + 30 THEN 'month'
                       ELSE 'later'
                   END AS due,
                   -item.amount_residual AS amount_residual,
                   CASE WHEN item.date_due < %(today)s::date
                        THEN -item.amount_residual ELSE 0 END AS amount_overdue
            FROM (%(items)s) item
            LEFT JOIN res_partner partner ON partner.id = item.partner_id
            """,
            today=fields.Date.context_today(self),
            items=open_items("liability_payable"),
        )
