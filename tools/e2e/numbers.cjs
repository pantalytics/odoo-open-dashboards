// Every figure on every Management dashboard against SQL on the records it says
// it counts: per company, both companies at once, per period.
//
//   ODOO_URL=... ODOO_PSQL=... ODOO_SHELL=... node tools/e2e/numbers.cjs [name]
const e2e = require("./lib.cjs");
const {close, sql, same} = e2e;

const TZ = "Pacific/Auckland";
const one = (query) => Number(sql(query)[0]?.[0] || 0);
const id = {};
let today = "";

/** Amounts in several currencies come in the one of the company in front, at its
 * rate of today, as in Odoo's own lists. */
const rate = (currency, company) => `COALESCE((SELECT rate FROM res_currency_rate r
    WHERE r.currency_id = ${currency} AND r.company_id = ${company}
      AND r.name <= '${today}' ORDER BY r.name DESC LIMIT 1), 1)`;

/** The cases: the companies that are on, the first one in front. */
const CASES = {
    "the dollar company": () => [id.dollar],
    "the euro company": () => [id.euro],
    "both, dollar in front": () => [id.dollar, id.euro],
    "both, euro in front": () => [id.euro, id.dollar],
};

const PERIODS = {
    "this year": () => ({
        value: {type: "relative", period: "year_to_date"},
        from: `${today.slice(0, 4)}-01-01`,
        to: today,
    }),
    "last 30 days": () => ({
        value: {type: "relative", period: "last_30_days"},
        from: sql(`SELECT date '${today}' - 29`)[0][0],
        to: today,
    }),
    "last year, 2nd quarter": () => {
        const year = Number(today.slice(0, 4)) - 1;
        return {
            value: {type: "quarter", year, quarter: 2},
            from: `${year}-04-01`,
            to: `${year}-06-30`,
        };
    },
    "one day": () => ({
        value: {type: "range", from: `${today.slice(0, 4)}-03-01`, to: `${today.slice(0, 4)}-03-01`},
        from: `${today.slice(0, 4)}-03-01`,
        to: `${today.slice(0, 4)}-03-01`,
    }),
    "all time": () => ({value: undefined, from: "1900-01-01", to: "2999-01-01"}),
};

/** A moment in the database (UTC) falls in the period where the user is. */
const during = (column, {from, to}) =>
    `(${column} AT TIME ZONE 'UTC' AT TIME ZONE '${TZ}')::date BETWEEN '${from}' AND '${to}'`;

const DASHBOARDS = {
    sales(companies, p) {
        const [first] = companies;
        const inn = companies.join(",");
        // An order has its own rate, that of its day; then to the front company.
        const amount = `l.price_subtotal / COALESCE(NULLIF(o.currency_rate, 0), 1) * CASE
            WHEN o.company_id = ${first} THEN 1
            ELSE 1 / ${rate("(SELECT currency_id FROM res_company WHERE id = o.company_id)", first)} END`;
        const sold = `FROM sale_order o JOIN sale_order_line l ON l.order_id = o.id
            WHERE o.state = 'sale' AND l.display_type IS NULL AND o.company_id IN (${inn})
              AND ${during("o.date_order", p)}`;
        const quotes = `FROM sale_order o WHERE o.state IN ('draft', 'sent') AND o.company_id IN (${inn})`;
        const revenue = one(`SELECT SUM(${amount}) ${sold}`);
        const orders = one(`SELECT COUNT(DISTINCT o.id) ${sold}`);
        return {
            figures: {
                Revenue: revenue,
                Orders: orders,
                "Average order": orders ? revenue / orders : 0,
                "Open quotations": one(
                    `SELECT SUM(o.amount_untaxed / ${rate("o.currency_id", first)}) ${quotes}`
                ),
                "Open quotations (count)": one(`SELECT COUNT(*) ${quotes}`),
            },
            tables: [
                {
                    at: "A20",
                    width: 3,
                    rows: sql(`SELECT SUM(${amount}), COUNT(DISTINCT o.id) ${sold}
                        GROUP BY o.partner_id ORDER BY 1 DESC LIMIT 10`),
                },
                {
                    at: "E20",
                    width: 2,
                    rows: sql(`SELECT SUM(${amount}) ${sold}
                        GROUP BY l.product_id ORDER BY 1 DESC LIMIT 10`),
                },
            ],
            charts: {
                "Revenue by month": sql(`SELECT SUM(${amount}) ${sold} GROUP BY
                    date_trunc('month', o.date_order AT TIME ZONE 'UTC' AT TIME ZONE '${TZ}')`),
            },
        };
    },
    receivables(companies, p) {
        const [first] = companies;
        const inn = companies.join(",");
        const own = `/ ${rate("c.currency_id", first)}`;
        const lines = `FROM account_move_line l JOIN account_move m ON m.id = l.move_id
            JOIN account_account a ON a.id = l.account_id
            JOIN res_company c ON c.id = l.company_id
            WHERE m.state = 'posted' AND l.company_id IN (${inn})`;
        // A payment without an entry (its method has no outstanding account) leaves
        // the invoice open: here each is for one invoice, in its currency.
        const due = `(l.amount_residual * (1 - LEAST(1, COALESCE((
            SELECT SUM(p.amount) FROM account_payment p
            JOIN account_move__account_payment r ON r.payment_id = p.id
            WHERE r.invoice_id = m.id AND p.move_id IS NULL
              AND p.state IN ('in_process', 'paid')), 0) / NULLIF(l.amount_residual_currency, 0))))`;
        const open = `${lines} AND a.account_type = 'asset_receivable'
            AND l.amount_residual <> 0 AND ROUND(${due}, 2) <> 0`;
        const late = `AND COALESCE(l.date_maturity, l.date) < date '${today}'`;
        const transit = `(SELECT payment_account_id FROM account_payment_method_line
                WHERE payment_account_id IS NOT NULL
            UNION SELECT res_id FROM ir_model_data WHERE model = 'account.account'
                AND name ~ '_account_journal_payment_(debit|credit)_account_id$')`;
        const cash = one(`SELECT SUM(l.balance ${own}) ${lines}
            AND (a.account_type = 'asset_cash' OR a.id IN ${transit})`);
        const receivable = one(`SELECT SUM(${due} ${own}) ${open}`);
        const invoiced = one(`SELECT SUM(m.amount_total_signed ${own}) FROM account_move m
            JOIN res_company c ON c.id = m.company_id
            WHERE m.state = 'posted' AND m.move_type IN ('out_invoice', 'out_refund')
              AND m.company_id IN (${inn}) AND m.invoice_date > date '${today}' - 90`);
        const bought = `FROM account_move_line l JOIN account_move m ON m.id = l.move_id
            JOIN res_company c ON c.id = l.company_id
            WHERE m.state = 'posted' AND m.move_type IN ('out_invoice', 'out_refund')
              AND l.display_type = 'product' AND l.company_id IN (${inn})
              AND m.invoice_date BETWEEN '${p.from}' AND '${p.to}'`;
        const age = `date '${today}' - COALESCE(l.date_maturity, l.date)`;
        return {
            figures: {
                Cash: cash,
                "Cash and bank": cash,
                "Receivable of the DSO": receivable,
                "Invoiced, last 90 days": invoiced,
                "Open receivables": receivable,
                Overdue: one(`SELECT SUM(${due} ${own}) ${open} ${late}`),
                "DSO (days)": invoiced > 0 ? Math.round((receivable / invoiced) * 90) : 0,
            },
            tables: [
                {
                    at: "E4",
                    width: 3,
                    rows: sql(`SELECT SUM(${due} ${own}),
                            COALESCE(SUM(${due} ${own}) FILTER (WHERE TRUE ${late}), 0)
                        ${open} GROUP BY (SELECT commercial_partner_id FROM res_partner p
                            WHERE p.id = l.partner_id) ORDER BY 1 DESC LIMIT 10`),
                },
            ],
            charts: {
                "Open receivables by age": sql(`SELECT SUM(${due} ${own}) ${open}
                    GROUP BY CASE WHEN ${age} <= 0 THEN 0 WHEN ${age} <= 30 THEN 1
                        WHEN ${age} <= 60 THEN 2 WHEN ${age} <= 90 THEN 3 ELSE 4 END`),
                "Invoiced by month": sql(`SELECT SUM(-l.balance ${own}) ${bought}
                    GROUP BY date_trunc('month', m.invoice_date)`),
            },
        };
    },
    crm(companies, p) {
        const [first] = companies;
        const inn = companies.join(",");
        const own = `/ ${rate("c.currency_id", first)}`;
        const from = `FROM crm_lead l LEFT JOIN res_company c ON c.id = l.company_id
            LEFT JOIN crm_stage s ON s.id = l.stage_id
            WHERE l.type = 'opportunity' AND l.active
              AND (l.company_id IN (${inn}) OR l.company_id IS NULL)`;
        const open = `${from} AND l.probability < 100 AND l.won_status = 'pending'`;
        const won = `${from} AND l.won_status = 'won' AND ${during("l.date_closed", p)}`;
        return {
            figures: {
                Pipeline: one(`SELECT SUM(l.expected_revenue ${own}) ${open}`),
                "Weighted pipeline": one(`SELECT SUM(l.prorated_revenue ${own}) ${open}`),
                "Open opportunities": one(`SELECT COUNT(*) ${open}`),
                Won: one(`SELECT SUM(l.expected_revenue ${own}) ${won}`),
                "Won deals": one(`SELECT COUNT(*) ${won}`),
            },
            tables: [
                {
                    at: "E14",
                    width: 3,
                    rows: sql(`SELECT SUM(l.expected_revenue ${own}), SUM(l.prorated_revenue ${own})
                        ${open} GROUP BY l.user_id ORDER BY 1 DESC LIMIT 6`),
                },
            ],
            charts: {
                "Expected revenue by stage": sql(
                    `SELECT SUM(l.expected_revenue ${own}) ${open} GROUP BY l.stage_id`
                ),
                "Won revenue by month": sql(`SELECT SUM(l.expected_revenue ${own}) ${won} GROUP BY
                    date_trunc('month', l.date_closed AT TIME ZONE 'UTC' AT TIME ZONE '${TZ}')`),
            },
        };
    },
    helpdesk(companies, p) {
        const from = `FROM helpdesk_ticket t JOIN helpdesk_ticket_stage s ON s.id = t.stage_id
            WHERE t.active AND (t.company_id IN (${companies.join(",")}) OR t.company_id IS NULL)`;
        const open = `${from} AND s.closed IS NOT TRUE`;
        return {
            figures: {
                "Open tickets": one(`SELECT COUNT(*) ${open}`),
                Unassigned: one(`SELECT COUNT(*) ${open} AND t.user_id IS NULL`),
                "SLA breached": one(`SELECT COUNT(*) ${open} AND EXISTS (
                    SELECT 1 FROM helpdesk_ticket_sla x WHERE x.ticket_id = t.id
                    AND (x.state = 'expired' OR x.state = 'in_progress'
                        AND x.deadline < now() AT TIME ZONE 'UTC'))`),
                "New in period": one(`SELECT COUNT(*) ${from} AND ${during("t.create_date", p)}`),
                "Closed in period": one(
                    `SELECT COUNT(*) ${from} AND s.closed AND ${during("t.closed_date", p)}`
                ),
            },
            tables: [],
            charts: {
                "Open tickets by stage": sql(`SELECT COUNT(*) ${open} GROUP BY t.stage_id`),
                "New tickets by month": sql(`SELECT COUNT(*) ${from} AND ${during("t.create_date", p)}
                    GROUP BY date_trunc('month', t.create_date AT TIME ZONE 'UTC' AT TIME ZONE '${TZ}')`),
            },
        };
    },
};

Object.assign(
    DASHBOARDS,
    require("./numbers_apps.cjs")({one, sql, rate, during, today: () => today, zone: TZ})
);

const sorted = (values) =>
    values
        .map((v) => Number(v))
        .filter((v) => Math.abs(v) > 0.005)
        .sort((a, b) => a - b);

async function compare(page, key, companies, p) {
    const wanted = DASHBOARDS[key](companies, p);
    const wrong = [];
    const check = (what, found, value, margin = wanted.margin) => {
        try {
            close(what, found, value, margin);
        } catch (error) {
            wrong.push(error.message);
        }
    };
    const found = await e2e.figures(page);
    same("the figures", Object.keys(found).sort(), Object.keys(wanted.figures).sort());
    for (const [label, value] of Object.entries(wanted.figures)) {
        check(label, found[label], value);
    }
    for (const {at, width, rows} of wanted.tables) {
        const shown = await e2e.table(page, at, width, rows.length || 1);
        rows.forEach((row, i) =>
            row.forEach((value, j) =>
                check(`${at} row ${i + 1} (${shown[i]?.[0]})`, shown[i]?.[j + 1], value)
            )
        );
    }
    for (const [title, rows] of Object.entries(wanted.charts)) {
        const points = await e2e.chart(page, title);
        const [seen, real] = [sorted(Object.values(points || {})), sorted(rows.flat())];
        // A chart by date shows days, months or years as the period is long: then
        // the points are others, and add up to the same.
        const total = (values) => values.reduce((sum, value) => sum + value, 0);
        check(`${title}, total`, total(seen), total(real), wanted.margin || 0.05);
        if (seen.length !== real.length) {
            continue;
        }
        real.forEach((value, i) => check(`${title}, point ${i + 1}`, seen[i], value, wanted.margin || 0.02));
    }
    const errors = await e2e.errorsIn(page);
    if (errors.length) {
        wrong.push(`errors in cells: ${errors.slice(0, 5).join(" | ")}`);
    }
    if (page.errors.length) {
        wrong.push(`errors: ${page.errors.join(" | ")}`);
    }
    return wrong;
}

const TESTS = {
    async "the data has something for every figure"() {
        for (const key of Object.keys(DASHBOARDS)) {
            const {figures, tables} = DASHBOARDS[key]([id.dollar, id.euro], PERIODS["all time"]());
            const empty = Object.keys(figures).filter((name) => !figures[name]);
            same(`${key}: figures of 0`, empty, []);
            same(`${key}: a table without a row`, tables.filter(({rows}) => !rows.length).length, 0);
        }
    },
    async "the data has payments without an entry, in full and in part"() {
        const [[full, part]] = sql(`SELECT
                COUNT(*) FILTER (WHERE p.amount = m.amount_total),
                COUNT(*) FILTER (WHERE p.amount < m.amount_total)
            FROM account_payment p JOIN account_move__account_payment r ON r.payment_id = p.id
            JOIN account_move m ON m.id = r.invoice_id
            WHERE p.move_id IS NULL AND p.payment_type = 'inbound' AND m.amount_residual > 0
              AND m.company_id IN (${id.dollar}, ${id.euro})`);
        same("both", Number(full) > 0 && Number(part) > 0, true);
    },
};
for (const key of Object.keys(DASHBOARDS)) {
    for (const [name, companies] of Object.entries(CASES)) {
        TESTS[`${key}, ${name}`] = async () => {
            const page = await e2e.user("e2e_boss", {timezoneId: TZ, companies: companies()});
            await e2e.openDashboard(page, id[key]);
            const wrong = [];
            // Contracts are as they are today: no Period to choose.
            const periods = key === "contracts" ? {today: PERIODS["all time"]} : PERIODS;
            for (const [label, p] of Object.entries(periods)) {
                const values = p();
                if (key !== "contracts") {
                    await e2e.period(page, values.value);
                }
                const found = await compare(page, key, companies(), values);
                wrong.push(...found.map((line) => `${label}: ${line}`));
                page.errors.length = 0;
            }
            await e2e.shot(page, `${key}-${companies().join("-")}`);
            if (wrong.length) {
                throw new Error(wrong.join("\n      "));
            }
        };
    }
}

e2e.run(TESTS, async () => {
    e2e.prepare();
    today = sql(`SELECT (now() AT TIME ZONE '${TZ}')::date`)[0][0];
    Object.assign(id, e2e.ids());
});
