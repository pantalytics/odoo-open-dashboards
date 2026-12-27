# Copyright 2026 Pantalytics
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Receivables as two read-only models, so a dashboard, a list in Odoo and a
person's AI (through the ORM) read the same numbers.

Age is counted in SQL against the day it is for the reader: a spreadsheet
domain cannot say "older than 30 days", a query can.
"""

from odoo import fields, models
from odoo.tools import SQL

AGE_BUCKETS = [
    ("not_due", "Not due"),
    ("1_30", "1-30 days late"),
    ("31_60", "31-60 days late"),
    ("61_90", "61-90 days late"),
    ("over_90", "Over 90 days late"),
]

# Open journal items of one type of account, receivable or payable: posted, not
# reconciled. Amounts in the company's currency, a payable with a minus.
#
# A payment registered without an outstanding account has no journal entry: the
# invoice is In Payment, with all of it still open, until the bank line is there.
# So what such payments still bring in (or take out, for a bill) is taken off, the
# oldest item first:
#
# - payments for the same invoices count together (`registered`),
# - less what the bank brought in for those invoices since (`arrived`): entries in
#   a bank, cash or credit card journal that are not those of a payment. Not always
#   the bank line itself: OCA's account_reconcile_oca can make an entry beside it,
# - in the currency of the payment when the open items have that one too, else in
#   the company's (`own` in `member`).
#
# A payment that covers a credit note along with the invoices settles them all.
#
# There is no join of one CTE with another: PostgreSQL does not know how many rows
# those have, and may compare each with each. Every step looks up by an index
# (`item` is not materialized for that, OFFSET 0 keeps it per invoice), or groups.
# Only `currency`, one row per company, is a table of its own: joined as it is,
# PostgreSQL may hold every open item against every currency there is.
_OPEN_ITEMS = """
    WITH currency AS MATERIALIZED (
        SELECT company.id AS company_id, currency.decimal_places
        FROM res_company company
        JOIN res_currency currency ON currency.id = company.currency_id
    ), item AS NOT MATERIALIZED (
        SELECT aml.id,
               aml.move_id,
               aml.partner_id,
               aml.company_id,
               aml.currency_id,
               COALESCE(aml.date_maturity, aml.date) AS date_due,
               aml.amount_residual,
               aml.amount_residual_currency
        FROM account_move_line aml
        JOIN account_account account ON account.id = aml.account_id
        WHERE aml.parent_state = 'posted'
          AND account.account_type = %(account_type)s
          AND NOT aml.reconciled
          AND aml.amount_residual != 0
    ), payment AS (
        SELECT pay.id,
               pay.currency_id,
               pay.create_date,
               CASE WHEN pay.payment_type = 'inbound' THEN 1 ELSE -1 END AS sign,
               pay.amount,
               ABS(pay.amount_company_currency_signed) AS amount_company,
               ARRAY_AGG(rel.invoice_id ORDER BY rel.invoice_id) AS move_ids
        FROM account_payment pay
        JOIN account_move__account_payment rel ON rel.payment_id = pay.id
        WHERE pay.move_id IS NULL
          AND pay.state IN ('in_process', 'paid')
          AND EXISTS (
              SELECT 1
              FROM account_move__account_payment open_rel
              JOIN item ON item.move_id = open_rel.invoice_id
              WHERE open_rel.payment_id = pay.id
          )
        GROUP BY pay.id
    ), registered AS (
        SELECT ROW_NUMBER() OVER () AS id,
               move_ids,
               currency_id,
               sign,
               MIN(create_date) AS since,
               SUM(amount) AS amount,
               SUM(amount_company) AS amount_company
        FROM payment
        GROUP BY move_ids, currency_id, sign
    ), arrived AS (
        SELECT link.*,
               SUM(bank.amount) OVER registration AS arrived,
               SUM(bank.amount_company) OVER registration AS arrived_company
        FROM (SELECT *, UNNEST(move_ids) AS move_id FROM registered) link
        CROSS JOIN LATERAL (
            SELECT COALESCE(SUM(CASE WHEN aml.id = part.debit_move_id
                                     THEN part.debit_amount_currency
                                     ELSE -part.credit_amount_currency END), 0)
                       AS amount,
                   COALESCE(SUM(CASE WHEN aml.id = part.debit_move_id
                                     THEN part.amount ELSE -part.amount END), 0)
                       AS amount_company
            FROM account_move_line aml
            JOIN account_account account ON account.id = aml.account_id
                 AND account.account_type = %(account_type)s
            JOIN account_partial_reconcile part
                 ON aml.id IN (part.debit_move_id, part.credit_move_id)
                 AND part.create_date >= link.since
            JOIN account_move_line other
                 ON other.id = part.debit_move_id + part.credit_move_id - aml.id
            JOIN account_move move ON move.id = other.move_id
                 AND move.origin_payment_id IS NULL
            JOIN account_journal journal ON journal.id = move.journal_id
                 AND journal.type IN ('bank', 'cash', 'credit')
            WHERE aml.move_id = link.move_id
        ) bank
        WINDOW registration AS (PARTITION BY link.id)
    ), member AS (
        SELECT id AS registered_id,
               item_id,
               date_due,
               CASE WHEN own THEN amount - sign * arrived
                    ELSE amount_company - sign * arrived_company END AS coming,
               sign * CASE WHEN own THEN amount_residual_currency
                           ELSE amount_residual END AS size
        FROM (
            SELECT arrived.*,
                   item.id AS item_id,
                   item.date_due,
                   item.amount_residual,
                   item.amount_residual_currency,
                   BOOL_AND(item.currency_id = arrived.currency_id)
                       OVER (PARTITION BY arrived.id) AS own
            FROM arrived
            CROSS JOIN LATERAL (
                SELECT * FROM item WHERE item.move_id = arrived.move_id OFFSET 0
            ) item
        ) line
    ), covered AS (
        SELECT item_id,
               CASE
                   WHEN coming <= 0 THEN 0
                   WHEN total > 0 AND coming >= total THEN 1
                   WHEN size <= 0 THEN 0
                   ELSE LEAST(GREATEST(coming - before, 0), size) / size
               END AS part
        FROM (
            SELECT member.*,
                   SUM(size) OVER (PARTITION BY registered_id) AS total,
                   COALESCE(SUM(GREATEST(size, 0)) OVER (
                       PARTITION BY registered_id ORDER BY date_due, item_id
                       ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                   ), 0) AS before
            FROM member
        ) line
    ), open_part AS (
        SELECT id, 1 - LEAST(SUM(part), 1) AS part
        FROM (
            SELECT id, 0 AS part FROM item
            UNION ALL
            SELECT item_id, part FROM covered
        ) line
        GROUP BY id
    )
    SELECT * FROM (
        SELECT aml.id,
               aml.move_id,
               aml.partner_id,
               aml.company_id,
               COALESCE(aml.date_maturity, aml.date) AS date_due,
               ROUND(aml.amount_residual * open_part.part, currency.decimal_places)
                   AS amount_residual
        FROM open_part
        JOIN account_move_line aml ON aml.id = open_part.id
        JOIN currency ON currency.company_id = aml.company_id
    ) line
    WHERE amount_residual != 0
    """


def open_items(account_type):
    return SQL(_OPEN_ITEMS, account_type=account_type)


OPEN_ITEMS = open_items("asset_receivable")
DEPENDS = {
    "account.move": ["state", "move_type", "invoice_date", "amount_total_signed"],
    "account.move.line": [
        "account_id",
        "amount_residual",
        "amount_residual_currency",
        "date",
        "date_maturity",
        "parent_state",
        "partner_id",
        "reconciled",
    ],
    "account.partial.reconcile": ["amount", "debit_move_id", "credit_move_id"],
    "account.journal": ["type"],
    "account.payment": ["amount", "move_id", "state"],
}


class PanDashboardsReceivable(models.Model):
    _name = "pan.dashboards.receivable"
    _description = "Open receivable"
    _auto = False
    _depends = DEPENDS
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

    @property
    def _table_query(self):
        return SQL(
            """
            SELECT line.id,
                   line.move_id,
                   line.partner_id,
                   line.company_id,
                   line.date_due,
                   line.amount_residual,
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
                SELECT item.id,
                       item.move_id,
                       COALESCE(partner.commercial_partner_id, item.partner_id)
                           AS partner_id,
                       item.company_id,
                       item.date_due,
                       item.amount_residual,
                       %(today)s::date - item.date_due AS days_late
                FROM (%(items)s) item
                LEFT JOIN res_partner partner ON partner.id = item.partner_id
            ) line
            """,
            today=fields.Date.context_today(self),
            items=OPEN_ITEMS,
        )


class PanDashboardsDso(models.Model):
    _name = "pan.dashboards.dso"
    _description = "Days sales outstanding"
    _auto = False
    _depends = DEPENDS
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

    @property
    def _table_query(self):
        return SQL(
            """
            SELECT company.id AS id,
                   company.id AS company_id,
                   COALESCE(owed.amount, 0) AS open_receivable,
                   COALESCE(sold.amount, 0) AS invoiced_last_90_days,
                   CASE WHEN sold.amount > 0
                        THEN ROUND(COALESCE(owed.amount, 0) / sold.amount * 90)::int
                        ELSE 0
                   END AS dso_days
            FROM res_company company
            LEFT JOIN (
                SELECT item.company_id, SUM(item.amount_residual) AS amount
                FROM (%(items)s) item
                GROUP BY item.company_id
            ) owed ON owed.company_id = company.id
            LEFT JOIN (
                SELECT move.company_id, SUM(move.amount_total_signed) AS amount
                FROM account_move move
                WHERE move.state = 'posted'
                  AND move.move_type IN ('out_invoice', 'out_refund')
                  AND move.invoice_date > %(today)s::date - 90
                GROUP BY move.company_id
            ) sold ON sold.company_id = company.id
            """,
            today=fields.Date.context_today(self),
            items=OPEN_ITEMS,
        )
