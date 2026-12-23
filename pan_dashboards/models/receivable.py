# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Receivables as two read-only views, so a dashboard, a list in Odoo and a
person's AI (through the ORM) read the same numbers.

Age is counted against today in SQL: a spreadsheet domain cannot say
"older than 30 days", a view can.
"""

from odoo import fields, models, tools
from odoo.tools import SQL

AGE_BUCKETS = [
    ("not_due", "Not due"),
    ("1_30", "1-30 days late"),
    ("31_60", "31-60 days late"),
    ("61_90", "61-90 days late"),
    ("over_90", "Over 90 days late"),
]

# Open receivable journal items: posted, on a receivable account, not
# reconciled. Amounts in the company's currency.
RECEIVABLE_FROM = """
    account_move_line aml
    JOIN account_account acc ON acc.id = aml.account_id
"""
RECEIVABLE_WHERE = """
    aml.parent_state = 'posted'
    AND acc.account_type = 'asset_receivable'
    AND NOT aml.reconciled
    AND aml.amount_residual != 0
"""


class PanDashboardsReceivable(models.Model):
    _name = "pan.dashboards.receivable"
    _description = "Open receivable"
    _auto = False
    _order = "days_overdue desc, date_due"
    _rec_name = "move_id"

    move_id = fields.Many2one("account.move", string="Invoice", readonly=True)
    partner_id = fields.Many2one("res.partner", string="Customer", readonly=True)
    company_id = fields.Many2one("res.company", readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    date_due = fields.Date(string="Due date", readonly=True)
    days_overdue = fields.Integer(string="Days late", readonly=True, aggregator="max")
    age_bucket = fields.Selection(AGE_BUCKETS, string="Age", readonly=True)
    amount_residual = fields.Monetary(string="Open", readonly=True)
    amount_overdue = fields.Monetary(string="Overdue", readonly=True)

    def _read_group_orderby(self, order, groupby_terms, query):
        """Ages from young to old, and not by the letters of their keys."""
        terms = dict(groupby_terms)
        if "age_bucket" in terms:
            keys = [key for key, _label in AGE_BUCKETS]
            terms["age_bucket"] = SQL(
                "array_position(%s::text[], %s::text)", keys, terms["age_bucket"]
            )
        orderby = super()._read_group_orderby(order, terms, query)
        # Odoo adds the terms it sorts a customer or a company on.
        groupby_terms.update({k: v for k, v in terms.items() if k != "age_bucket"})
        return orderby

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(
            f"""
            CREATE VIEW {self._table} AS (
                SELECT line.*,
                       CASE WHEN line.days_late > 0 THEN line.amount_residual ELSE 0 END
                           AS amount_overdue,
                       GREATEST(line.days_late, 0) AS days_overdue,
                       CASE
                           WHEN line.days_late <= 0 THEN 'not_due'
                           WHEN line.days_late <= 30 THEN '1_30'
                           WHEN line.days_late <= 60 THEN '31_60'
                           WHEN line.days_late <= 90 THEN '61_90'
                           ELSE 'over_90'
                       END AS age_bucket
                FROM (
                    SELECT aml.id,
                           aml.move_id,
                           COALESCE(partner.commercial_partner_id, aml.partner_id)
                               AS partner_id,
                           aml.company_id,
                           COALESCE(aml.date_maturity, aml.date) AS date_due,
                           CURRENT_DATE - COALESCE(aml.date_maturity, aml.date)
                               AS days_late,
                           aml.amount_residual
                    FROM {RECEIVABLE_FROM}
                    LEFT JOIN res_partner partner ON partner.id = aml.partner_id
                    WHERE {RECEIVABLE_WHERE}
                ) line
            )
            """
        )


class PanDashboardsDso(models.Model):
    _name = "pan.dashboards.dso"
    _description = "Days sales outstanding"
    _auto = False
    _rec_name = "company_id"

    company_id = fields.Many2one("res.company", readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    open_receivable = fields.Monetary(readonly=True)
    invoiced_last_90_days = fields.Monetary(
        string="Invoiced, last 90 days",
        readonly=True,
        help="Posted customer invoices minus credit notes dated in the last "
        "90 days, taxes included, as the receivable is.",
    )
    dso_days = fields.Integer(
        string="DSO (days)",
        readonly=True,
        aggregator="max",
        help="Open receivable divided by what was invoiced in the last 90 "
        "days, times 90. Per company.",
    )

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(
            f"""
            CREATE VIEW {self._table} AS (
                SELECT company.id AS id,
                       company.id AS company_id,
                       totals.open_receivable,
                       totals.invoiced_last_90_days,
                       CASE WHEN totals.invoiced_last_90_days > 0
                            THEN ROUND(totals.open_receivable
                                       / totals.invoiced_last_90_days * 90)::int
                            ELSE 0
                       END AS dso_days
                FROM res_company company,
                LATERAL (
                    SELECT COALESCE((
                               SELECT SUM(aml.amount_residual)
                               FROM {RECEIVABLE_FROM}
                               WHERE {RECEIVABLE_WHERE}
                                 AND aml.company_id = company.id
                           ), 0) AS open_receivable,
                           COALESCE((
                               SELECT SUM(move.amount_total_signed)
                               FROM account_move move
                               WHERE move.company_id = company.id
                                 AND move.state = 'posted'
                                 AND move.move_type IN ('out_invoice', 'out_refund')
                                 AND move.invoice_date > CURRENT_DATE - 90
                           ), 0) AS invoiced_last_90_days
                ) totals
            )
            """
        )
