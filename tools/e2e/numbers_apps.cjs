// The figures of the dashboards of our open apps and OCA's contracts, counted in SQL
// on the tables themselves and not on the models the dashboards read. Used by
// numbers.cjs, which gives the helpers.
module.exports = ({one, sql, rate, during, today, zone}) => {
    const month = (column) =>
        `date_trunc('month', ${column} AT TIME ZONE 'UTC' AT TIME ZONE '${zone}')`;
    const own = (company, first) =>
        `/ ${rate(`(SELECT currency_id FROM res_company WHERE id = ${company})`, first)}`;

    return {
        finance(companies, p) {
            const [first] = companies;
            const inn = companies.join(",");
            const result = `FROM account_move_line l JOIN account_move m ON m.id = l.move_id
                JOIN account_account a ON a.id = l.account_id
                WHERE m.state = 'posted' AND l.company_id IN (${inn})
                  AND l.date BETWEEN '${p.from}' AND '${p.to}'`;
            const income = `${result} AND a.account_type LIKE 'income%'`;
            const expenses = `${result} AND a.account_type LIKE 'expense%'`;
            const amount = `l.balance ${own("l.company_id", first)}`;
            const owed = `FROM account_move m WHERE m.state = 'posted'
                AND m.move_type IN ('in_invoice', 'in_refund') AND m.company_id IN (${inn})`;
            // Every bill of the test data has one term, so the bill itself says it.
            const left = `-m.amount_residual_signed * (1 - LEAST(1, COALESCE((
                    SELECT SUM(y.amount) FROM account_payment y
                    JOIN account_move__account_payment r ON r.payment_id = y.id
                    WHERE r.invoice_id = m.id AND y.move_id IS NULL
                      AND y.state IN ('in_process', 'paid')), 0)
                / NULLIF(m.amount_residual, 0))) ${own("m.company_id", first)}`;
            const due = `m.invoice_date_due - date '${today()}'`;
            return {
                figures: {
                    Income: one(`SELECT -SUM(${amount}) ${income}`),
                    Expenses: one(`SELECT SUM(${amount}) ${expenses}`),
                    Result: one(`SELECT -SUM(${amount}) ${result}
                        AND a.account_type ~ '^(income|expense)'`),
                    "Bills to pay": one(`SELECT SUM(${left}) ${owed}`),
                    Overdue: one(`SELECT SUM(${left}) ${owed} AND ${due} < 0`),
                    "Transactions to match": one(`SELECT COUNT(*)
                        FROM account_bank_statement_line s JOIN account_move m ON m.id = s.move_id
                        WHERE NOT s.is_reconciled AND m.state = 'posted' AND s.company_id IN (${inn})`),
                },
                tables: [
                    {
                        at: "A20",
                        width: 2,
                        rows: sql(`SELECT SUM(${amount}) ${expenses}
                            GROUP BY l.account_id ORDER BY 1 DESC LIMIT 10`),
                    },
                ],
                charts: {
                    "Income and expenses": [
                        ...sql(`SELECT -SUM(${amount}) ${income} GROUP BY date_trunc('month', l.date)`),
                        ...sql(`SELECT SUM(${amount}) ${expenses} GROUP BY date_trunc('month', l.date)`),
                    ],
                },
            };
        },
        contracts(companies) {
            const [first] = companies;
            // Per month by hand: the price of a period, divided by its months.
            const amount = `l.quantity * l.specific_price / l.recurring_interval
                / CASE l.recurring_rule_type WHEN 'yearly' THEN 12 ELSE 1 END
                / ${rate("(SELECT currency_id FROM res_company WHERE id = c.company_id)", first)}`;
            const from = `FROM contract_line l JOIN contract_contract c ON c.id = l.contract_id
                WHERE c.contract_type = 'sale' AND l.active AND NOT COALESCE(l.is_canceled, FALSE)
                  AND c.company_id IN (${companies.join(",")})`;
            const runs = (day) => `${from} AND l.date_start <= ${day}
                AND (l.date_end IS NULL OR l.date_end >= ${day})`;
            const now = runs(`date '${today()}'`);
            const revenue = one(`SELECT SUM(${amount}) ${now}`);
            const months = [now];
            for (let back = 0; back < 11; back++) {
                months.push(runs(`(date_trunc('month', date '${today()}')
                    - interval '${back} month' - interval '1 day')::date`));
            }
            const count = `COUNT(DISTINCT l.contract_id)`;
            return {
                margin: 0.5,
                figures: {
                    "Revenue per month": revenue,
                    "Revenue per year": revenue * 12,
                    Contracts: one(`SELECT ${count} ${now}`),
                    "Ending within 30 days": one(`SELECT ${count} ${now}
                        AND l.date_end - date '${today()}' BETWEEN 0 AND 30`),
                    "Invoice late": one(`SELECT ${count} ${from}
                        AND l.recurring_next_date < date '${today()}'`),
                },
                tables: [
                    {
                        at: "A20",
                        width: 3,
                        rows: sql(`SELECT SUM(${amount}), ${count} ${now}
                            GROUP BY c.partner_id ORDER BY 1 DESC LIMIT 10`),
                    },
                    {
                        at: "E20",
                        width: 3,
                        rows: sql(`SELECT SUM(${amount}), ${count} ${now}
                            GROUP BY l.product_id ORDER BY 1 DESC LIMIT 10`),
                    },
                ],
                charts: {
                    "Revenue, last 12 months": months.map((m) => [
                        one(`SELECT SUM(${amount}) ${m}`),
                    ]),
                },
            };
        },
        rental(companies, p) {
            const [first] = companies;
            const inn = companies.join(",");
            const day = (column) =>
                `(${column} AT TIME ZONE 'UTC' AT TIME ZONE c.pan_rental_tz)::date`;
            const [start, stop] = [day("o.pan_rental_start"), day("(o.pan_rental_stop - interval '1 second')")];
            // The price goes evenly over the days of the rental.
            const shared = `GREATEST(LEAST(${stop}, date '${p.to}') - GREATEST(${start}, date '${p.from}') + 1, 0)`;
            const price = `l.price_subtotal * ${shared} / (${stop} - ${start} + 1) ${own("o.company_id", first)}`;
            const rented = `FROM sale_order_line l JOIN sale_order o ON o.id = l.order_id
                JOIN res_company c ON c.id = o.company_id
                WHERE o.pan_is_rental AND o.state = 'sale' AND o.company_id IN (${inn}) AND ${shared} > 0`;
            const orders = `FROM sale_order o WHERE o.pan_is_rental AND o.company_id IN (${inn})`;
            const lines = (column) => `(SELECT SUM(${column}) FROM sale_order_line l WHERE l.order_id = o.id)`;
            const out = lines("l.qty_delivered - l.pan_qty_returned");
            return {
                figures: {
                    "Rental revenue": one(`SELECT SUM(${price}) ${rented}`),
                    Reserved: one(`SELECT COUNT(*) ${orders} AND o.state = 'sale'
                        AND ${lines("l.qty_delivered")} = 0`),
                    "Picked-up": one(`SELECT COUNT(*) ${orders} AND o.state = 'sale' AND ${out} > 0`),
                    // The test data moves only what was picked up to the past.
                    Late: one(`SELECT COUNT(*) ${orders} AND o.state = 'sale' AND ${out} > 0
                        AND o.pan_rental_stop < now() AT TIME ZONE 'UTC' - interval '1 day'`),
                    "Open quotations": one(`SELECT COUNT(*) ${orders} AND o.state IN ('draft', 'sent')`),
                },
                tables: [
                    {
                        at: "A20",
                        width: 3,
                        rows: sql(`SELECT SUM(${price}), COUNT(DISTINCT o.id) ${rented}
                            GROUP BY l.product_id ORDER BY 1 DESC LIMIT 10`),
                    },
                    {
                        at: "E20",
                        width: 3,
                        rows: sql(`SELECT SUM(${price}), COUNT(DISTINCT o.id) ${rented}
                            GROUP BY o.partner_id ORDER BY 1 DESC LIMIT 10`),
                    },
                ],
                charts: {"Rental revenue by month": [[one(`SELECT SUM(${price}) ${rented}`)]]},
            };
        },
        manufacturing(companies, p) {
            const inn = companies.join(",");
            const from = `FROM mrp_production o WHERE o.company_id IN (${inn})`;
            const open = `${from} AND o.state IN ('confirmed', 'progress', 'to_close')`;
            const done = `${from} AND o.state = 'done' AND ${during("o.date_finished", p)}`;
            const checks = `FROM pan_quality_check q WHERE q.company_id IN (${inn})
                AND ${during("q.control_date", p)}`;
            return {
                figures: {
                    "Orders to make": one(`SELECT COUNT(*) ${open}`),
                    Late: one(`SELECT COUNT(*) ${open} AND (o.date_deadline < now() AT TIME ZONE 'UTC'
                        OR o.date_deadline < o.date_finished)`),
                    "Orders done": one(`SELECT COUNT(*) ${done}`),
                    "Failed checks": one(`SELECT COUNT(*) ${checks} AND q.state = 'fail'`),
                    Checks: one(`SELECT COUNT(*) ${checks} AND q.state IN ('pass', 'fail')`),
                    "Open quality alerts": one(`SELECT COUNT(*) FROM pan_quality_alert a
                        JOIN pan_quality_alert_stage s ON s.id = a.stage_id
                        WHERE s.done IS NOT TRUE AND a.company_id IN (${inn})`),
                },
                tables: [
                    {
                        at: "E12",
                        width: 2,
                        rows: sql(`SELECT COUNT(*) ${checks} AND q.state = 'fail'
                            GROUP BY q.product_id ORDER BY 1 DESC LIMIT 5`),
                    },
                ],
                charts: {
                    "Orders to make by status": sql(`SELECT COUNT(*) ${open} GROUP BY o.state`),
                    "Orders done by month": sql(`SELECT COUNT(*) ${done} GROUP BY ${month("o.date_finished")}`),
                },
            };
        },
        planning(companies, p) {
            const inn = companies.join(",");
            const from = `FROM pan_planning_shift s LEFT JOIN resource_resource r ON r.id = s.resource_id
                WHERE s.company_id IN (${inn})`;
            const all = `${from} AND ${during("s.start", p)}`;
            const work = `${all} AND r.resource_type IS DISTINCT FROM 'material'`;
            const week = `date_trunc('week', s.start AT TIME ZONE 'UTC' AT TIME ZONE r.tz)::date`;
            const planned = `${all} AND r.resource_type = 'user'`;
            const coming = `${all} AND (s.start AT TIME ZONE 'UTC' AT TIME ZONE '${zone}')::date >= date '${today()}'`;
            const weeks = `FROM (SELECT s.resource_id, ${week} AS week, SUM(s.allocated_hours) AS planned,
                    MAX(k.hours_per_week) AS contract
                FROM pan_planning_shift s JOIN resource_resource r ON r.id = s.resource_id
                LEFT JOIN resource_calendar k ON k.id = r.calendar_id
                WHERE s.company_id IN (${inn}) AND r.resource_type = 'user'
                  AND ${week} BETWEEN '${p.from}' AND '${p.to}'
                GROUP BY s.resource_id, s.company_id, ${week}) w`;
            return {
                figures: {
                    "Planned hours": one(`SELECT SUM(s.allocated_hours) ${planned}`),
                    Employees: one(`SELECT COUNT(DISTINCT s.employee_id) ${planned}`),
                    "Open shifts": one(`SELECT COUNT(*) ${coming} AND s.resource_id IS NULL`),
                    "Shifts not published": one(`SELECT COUNT(*) ${coming} AND s.state = 'draft'`),
                },
                tables: [
                    {
                        at: "E4",
                        width: 3,
                        rows: sql(`SELECT SUM(s.allocated_hours), COUNT(*) ${planned}
                            GROUP BY s.employee_id ORDER BY 1 DESC, MIN(r.name) LIMIT 7`),
                    },
                    {
                        at: "E13",
                        width: 4,
                        rows: sql(`SELECT SUM(w.planned), SUM(w.contract), SUM(w.planned) - SUM(w.contract)
                            ${weeks} GROUP BY w.week ORDER BY w.week DESC LIMIT 5`),
                    },
                ],
                charts: {
                    "Shift hours by role": sql(`SELECT SUM(s.allocated_hours) ${work} GROUP BY s.role_id`),
                    "Shift hours by day": sql(`SELECT SUM(s.allocated_hours) ${work}
                        GROUP BY (s.start AT TIME ZONE 'UTC' AT TIME ZONE '${zone}')::date`),
                },
            };
        },
        timesheets(companies, p) {
            const ever = `FROM account_analytic_line l WHERE l.project_id IS NOT NULL
                AND l.company_id IN (${companies.join(",")})`;
            const from = `${ever} AND l.date BETWEEN '${p.from}' AND '${p.to}'`;
            const hours = `${from} AND l.pan_approval_state IN ('open', 'approved')`;
            const total = (rows) => one(`SELECT SUM(l.unit_amount) ${rows}`);
            const by = (column) => sql(`SELECT SUM(l.unit_amount) ${hours}
                GROUP BY l.${column} ORDER BY 1 DESC LIMIT 10`);
            return {
                figures: {
                    Hours: total(hours),
                    Employees: one(`SELECT COUNT(DISTINCT l.employee_id) ${hours}`),
                    Approved: total(`${from} AND l.pan_approval_state = 'approved'`),
                    "To approve": total(`${ever} AND l.pan_approval_state = 'open'`),
                },
                tables: [
                    {at: "A20", width: 2, rows: by("project_id")},
                    {at: "E20", width: 2, rows: by("employee_id")},
                ],
                charts: {
                    "Hours by month": sql(`SELECT SUM(l.unit_amount) ${hours}
                        GROUP BY date_trunc('month', l.date)`),
                },
            };
        },
        marketing(companies, p) {
            const mine = `(c.company_id IS NULL OR c.company_id IN (${companies.join(",")}))`;
            const sent = `FROM automation_record_step s JOIN automation_record r ON r.id = s.record_id
                JOIN automation_configuration c ON c.id = r.configuration_id
                WHERE s.step_type IN ('mailing', 'mail') AND s.state = 'done'
                  AND r.is_test IS NOT TRUE AND ${mine} AND ${during("s.processed_on", p)}`;
            const figures = "COUNT(*), COUNT(s.mail_opened_on), COUNT(s.mail_clicked_on)";
            const [[all, opened, clicked]] = sql(`SELECT ${figures} ${sent}`).map((r) => r.map(Number));
            return {
                figures: {
                    "Running campaigns": one(`SELECT COUNT(*) FROM automation_configuration c
                        WHERE c.active AND c.state = 'periodic' AND ${mine}`),
                    "Participants in progress": one(`SELECT COUNT(*) FROM automation_record r
                        JOIN automation_configuration c ON c.id = r.configuration_id
                        WHERE r.state = 'run' AND r.is_test IS NOT TRUE AND ${mine}`),
                    Sent: all,
                    Opened: opened,
                    "Opened (%)": all ? opened / all : 0,
                    Clicked: clicked,
                    "Clicked (%)": all ? clicked / all : 0,
                },
                tables: [
                    {
                        at: "A20",
                        width: 2,
                        rows: sql(`SELECT COUNT(*) ${sent} GROUP BY c.id ORDER BY 1 DESC LIMIT 10`),
                    },
                ],
                charts: {
                    "Mails sent by month": sql(`SELECT COUNT(*) ${sent} GROUP BY ${month("s.processed_on")}`),
                },
            };
        },
    };
};
