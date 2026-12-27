# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The monthly revenue of customer contracts, now and at the end of each month.

One row per contract line and moment it runs: today, and the last day of each of the
eleven months before this one. So the months add up in a chart, and `is_now` is the
figure of today. A line that ended with something left to invoice has a row today too,
without an amount.
"""

from odoo import fields, models
from odoo.tools import SQL


class PanDashboardsRecurring(models.Model):
    _name = "pan.dashboards.recurring"
    _description = "Recurring revenue"
    _auto = False
    _depends = {
        "contract.contract": ["contract_type"],
        "contract.line": [
            "active",
            "contract_id",
            "currency_id",
            "date_end",
            "date_start",
            "display_type",
            "is_canceled",
            "monthly_recurring",
            "product_id",
            "recurring_next_date",
        ],
    }
    _order = "date desc, date_end, id"
    _rec_name = "contract_id"

    date = fields.Date(readonly=True)
    is_now = fields.Boolean(string="Today", readonly=True)
    is_running = fields.Boolean(string="Running", readonly=True)
    is_ending = fields.Boolean(string="Ends within 30 days", readonly=True)
    is_late = fields.Boolean(string="Invoice late", readonly=True)
    contract_id = fields.Many2one("contract.contract", string="Contract", readonly=True)
    line_id = fields.Many2one("contract.line", string="Contract line", readonly=True)
    partner_id = fields.Many2one("res.partner", string="Customer", readonly=True)
    product_id = fields.Many2one("product.product", string="Product", readonly=True)
    user_id = fields.Many2one("res.users", string="Responsible", readonly=True)
    company_id = fields.Many2one("res.company", readonly=True)
    currency_id = fields.Many2one("res.currency", readonly=True)
    date_end = fields.Date(string="Ends", readonly=True)
    next_date = fields.Date(string="Next invoice", readonly=True)
    amount = fields.Monetary(string="Per month", readonly=True)

    def _pan_goes_on(self):
        """A line that is renewed, or already has the next one, does not end. That is
        only known with contract_line_successor."""
        if "successor_contract_line_id" not in self.env["contract.line"]._fields:
            return SQL("FALSE")
        return SQL(
            "(line.is_auto_renew IS TRUE OR line.successor_contract_line_id IS NOT NULL)"
        )

    @property
    def _table_query(self):
        return SQL(
            """
            SELECT line.id::bigint * 100 + moment.back AS id,
                   moment.date,
                   moment.back = 0 AS is_now,
                   moment.runs AS is_running,
                   moment.back = 0 AND moment.runs
                       AND COALESCE(line.date_end <= %(today)s::date + 30, FALSE)
                       AND NOT %(goes_on)s AS is_ending,
                   moment.back = 0 AND moment.late AS is_late,
                   line.contract_id,
                   line.id AS line_id,
                   COALESCE(partner.commercial_partner_id, contract.partner_id)
                       AS partner_id,
                   line.product_id,
                   contract.user_id,
                   contract.company_id,
                   line.currency_id,
                   line.date_end,
                   line.recurring_next_date AS next_date,
                   CASE WHEN moment.runs THEN line.monthly_recurring ELSE 0 END
                       AS amount
            FROM contract_line line
            JOIN contract_contract contract ON contract.id = line.contract_id
            LEFT JOIN res_partner partner ON partner.id = contract.partner_id
            CROSS JOIN LATERAL (
                SELECT back,
                       day AS date,
                       line.date_start <= day
                           AND COALESCE(line.date_end >= day, TRUE) AS runs,
                       COALESCE(line.recurring_next_date < %(today)s::date, FALSE)
                           AS late
                FROM (
                    SELECT back,
                           CASE WHEN back = 0 THEN %(today)s::date
                                ELSE (date_trunc('month', %(today)s::date)
                                      - (back - 1) * INTERVAL '1 month'
                                      - INTERVAL '1 day')::date
                           END AS day
                    FROM generate_series(0, 11) back
                ) moment
            ) moment
            WHERE contract.contract_type = 'sale'
              AND line.active
              AND line.display_type IS NULL
              AND line.is_canceled IS NOT TRUE
              AND (moment.runs OR (moment.back = 0 AND moment.late))
            """,
            today=fields.Date.context_today(self),
            goes_on=self._pan_goes_on(),
        )
