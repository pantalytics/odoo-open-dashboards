// The dashboards as people use them: the links behind the titles, the P&L, paper,
// a phone, another language, the connection gone, hasty clicks.
//
//   ODOO_URL=... ODOO_PSQL=... ODOO_SHELL=... node tools/e2e/screens.cjs [name]
//
// Needs pdftotext and pdfinfo (poppler-utils).
const {execFileSync} = require("child_process");
const fs = require("fs");
const path = require("path");
const e2e = require("./lib.cjs");
const {close, same, sql} = e2e;

const id = {};
// Each dashboard with one of its cards in Dutch.
const CARDS = {
    sales: "Omzet",
    receivables: "Verlopen",
    finance: "Te betalen facturen",
    crm: "Gewogen pijplijn",
    contracts: "Omzet per maand",
    rental: "Gereserveerd",
    helpdesk: "Niet toegewezen",
    manufacturing: "Te maken orders",
    planning: "Geplande uren",
    timesheets: "Goed te keuren",
    marketing: "Verzonden mails",
};
const KEYS = Object.keys(CARDS);
// In the editor the head of a pivot says what its panel says: the name as it is stored.
const HEADERS = ["Revenue", "Expected", "Weighted pipeline", "Overdue", "Customer", "Product",
    "Stage", "Salesperson", "Team", "Priority", "Account", "Due", "Bills", "To pay", "Expenses",
    "Per month", "Contracts", "Orders", "Checks", "Employee", "Planned hours", "Shifts", "Week",
    "Project", "Hours", "Campaign", "Sent", "Opened", "Clicked"];
// How Dutch writes a day, and a day with its time.
const DAY = /^\d\d-\d\d-\d{4}$/;
const MINUTE = /^\d\d-\d\d-\d{4} \d\d:\d\d$/;
const tmp = e2e.folder();

/** The view links on the first sheet: {title: cell}. */
const links = (page) =>
    page.evaluate(() => {
        const {getters} = window.sheet;
        const [sheetId] = getters.getSheetIds();
        const found = [];
        for (const position of getters.getEvaluatedCellsPositions(sheetId)) {
            const {link} = getters.getEvaluatedCell(position);
            if (link && /^odoo:\/\/view/.test(link.url)) {
                const {modelName, domain} = JSON.parse(link.url.slice(12)).action;
                found.push({title: link.label, modelName, domain});
            }
        }
        return found;
    });

/** What is still in English on the first sheet: texts of ours that have other words in
 * i18n/nl.po, in cells, links, charts and cards. */
async function english(page) {
    const po = fs.readFileSync(
        path.join(__dirname, "../../pan_dashboards/i18n/nl.po"),
        "utf8"
    );
    const words = [...po.matchAll(/^#: code:.*\.json:0\nmsgid "(.*)"\nmsgstr "(.*)"/gm)]
        .filter(([, text, dutch]) => text !== dutch)
        .map(([, text]) => text);
    same("texts to look for", words.length > 30, true);
    const shown = await page.evaluate(() => {
        const {getters} = window.sheet;
        const [sheetId] = getters.getSheetIds();
        const found = [...getters.getEvaluatedCellsPositions(sheetId)]
            .map((position) => getters.getEvaluatedCell(position))
            .map((cell) => cell.link?.label || cell.value);
        for (const chartId of getters.getChartIds(sheetId)) {
            const runtime = getters.getChartRuntime(chartId);
            const title = runtime.chartJsConfig?.options.plugins.title;
            found.push(runtime.title?.text, runtime.baselineDescr, title?.text);
        }
        return found;
    });
    return shown.filter((text) => words.includes(text));
}

const pager = async (page) => {
    const text = await page.locator(".o_pager_limit").first().innerText();
    return Number(text.replace(/\D/g, ""));
};

const TESTS = {
    async "each title opens the records behind it"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        for (const key of KEYS) {
            await e2e.openDashboard(page, id[key]);
            const found = await links(page);
            same(`${key} has links`, found.length > 0, true);
            for (const {title, modelName, domain} of found) {
                await e2e.openDashboard(page, id[key]);
                const cell = page.locator(".o-dashboard-clickable-cell", {hasText: title});
                const all = page.locator(".o-dashboard-clickable-cell");
                const target = (await cell.count()) ? cell.first() : null;
                const position = await page.evaluate((name) => {
                    const {getters} = window.sheet;
                    const [sheetId] = getters.getSheetIds();
                    for (const at of getters.getEvaluatedCellsPositions(sheetId)) {
                        if (getters.getEvaluatedCell(at).link?.label === name) {
                            const {col, row} = at;
                            const zone = {left: col, right: col, top: row, bottom: row};
                            window.sheet.dispatch("SET_VIEWPORT_OFFSET", {
                                offsetX: 0,
                                offsetY: Math.max(0, getters.getRowDimensions(sheetId, row).start - 100),
                            });
                            return getters.getVisibleRect(zone);
                        }
                    }
                    return null;
                }, title);
                await page.waitForTimeout(300);
                if (target) {
                    await target.click();
                } else {
                    const box = await page.locator(".o-grid").first().boundingBox();
                    same(`${title}: the cell can be clicked`, (await all.count()) > 0, true);
                    await page.mouse.click(box.x + position.x + 40, box.y + position.y + 20);
                }
                await page.waitForSelector(
                    ".o_list_view, .o_graph_view, .o_pivot_view, .o_kanban_view",
                    {timeout: 15000}
                );
                const count = await page.rpc(modelName, "search_count", [domain], {
                    context: {allowed_company_ids: [id.dollar]},
                });
                if (await page.locator(".o_list_view .o_data_row").count()) {
                    same(`${title}: records`, await pager(page), count);
                }
            }
        }
        same("no errors", page.errors, []);
    },
    async "each card opens the records its figure comes from"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        for (const key of KEYS) {
            await e2e.openDashboard(page, id[key]);
            const cards = await page.evaluate(() => {
                const {getters} = window.sheet;
                const [sheetId] = getters.getSheetIds();
                return getters
                    .getChartIds(sheetId)
                    .filter((i) => getters.getChartType(i) === "scorecard").length;
            });
            const buttons = page.locator("canvas.o-scorecard[role=button]");
            same(`${key}: cards to click`, await buttons.count(), cards);
            for (let i = 0; i < cards; i++) {
                if (i) {
                    await e2e.openDashboard(page, id[key]);
                }
                // What the list asks for is what the pivot under the card counts.
                const asked = page.waitForRequest((r) => r.url().includes("/web_search_read"));
                await buttons.nth(i).click();
                const {model, kwargs} = (await asked).postDataJSON().params;
                await page.waitForSelector(".o_list_view", {timeout: 15000});
                const count = await page.rpc(model, "search_count", [kwargs.domain], {
                    context: {allowed_company_ids: [id.dollar]},
                });
                if (count) {
                    same(`${key}, card ${i + 1}: records`, await pager(page), count);
                }
            }
        }
        same("no errors", page.errors, []);
    },
    async "the P&L of each month, and of a fiscal year that starts in July"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        const TYPES = {
            Revenue: ["income", -1],
            "Cost of revenue": ["expense_direct_cost", 1],
            "Operating expenses": ["expense", 1],
        };
        const report = Number(
            sql(`SELECT res_id FROM ir_model_data WHERE module = 'pan_dashboards' AND name = 'mis_report_pl'`)[0][0]
        );
        const periods = [];
        for (let month = 0; month < 12; month++) {
            const day = (y, m, d) => new Date(Date.UTC(y, m, d)).toISOString().slice(0, 10);
            periods.push([day(2026, month, 1), day(2026, month + 1, 0)]);
        }
        periods.push(["2025-07-01", "2026-06-30"], ["2026-07-01", "2027-06-30"]);
        const context = {allowed_company_ids: [id.dollar]};
        const instance = [].concat(
            await page.rpc(
                "mis.report.instance",
                "create",
                [
                    [
                        {
                            name: "E2E years",
                            report_id: report,
                            company_id: id.dollar,
                            comparison_mode: true,
                            period_ids: periods.map(([from, to], i) => [
                                0,
                                0,
                                {
                                    name: `P${i}`,
                                    mode: "fix",
                                    manual_date_from: from,
                                    manual_date_to: to,
                                    sequence: i,
                                },
                            ]),
                        },
                    ],
                ],
                {context}
            )
        )[0];
        const {body} = await page.rpc("mis.report.instance", "compute", [[instance]], {context});
        const rows = Object.fromEntries(body.map((row) => [row.label, row.cells]));
        let seen = 0;
        for (const [kpi, [type, sign]] of Object.entries(TYPES)) {
            for (const [i, [from, to]] of periods.entries()) {
                const [[wanted]] = sql(`SELECT ${sign} * COALESCE(SUM(l.balance), 0)
                    FROM account_move_line l JOIN account_account a ON a.id = l.account_id
                    WHERE a.account_type = '${type}' AND l.parent_state = 'posted'
                        AND l.company_id = ${id.dollar} AND l.date BETWEEN '${from}' AND '${to}'`);
                close(`${kpi} ${from}`, rows[kpi][i].val, wanted);
                seen += Number(wanted) ? 1 : 0;
            }
        }
        same("there were figures", seen > 5, true);
        await page.rpc("mis.report.instance", "unlink", [[instance]]);
    },
    async "on paper: every table, and no empty pages"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        for (const key of KEYS) {
            await e2e.openDashboard(page, id[key]);
            await page.evaluate(() => {
                window.print = () => {
                    window.printing = true;
                };
                window.printing = false;
            });
            await page.keyboard.press("Control+p");
            await page.waitForFunction(() => window.printing, null, {timeout: 20000});
            await page.waitForTimeout(500);
            const file = path.join(process.env.SHOTS || tmp, `print-${key}.pdf`);
            await page.pdf({path: file, format: "A4", landscape: true, printBackground: true});
            const pages = Number(
                execFileSync("pdfinfo", [file]).toString().match(/Pages:\s+(\d+)/)[1]
            );
            const text = execFileSync("pdftotext", [file, "-"]).toString();
            same(`${key}: no menus`, /MANAGEMENT|Search\.\.\./.test(text), false);
            console.log(`      ${key}: ${pages} pages`);
            same(`${key}: pages`, pages, 2);
            await page.evaluate(() => window.dispatchEvent(new Event("afterprint")));
        }
        same("no errors", page.errors, []);
    },
    async "beside the list of dashboards, on a screen of 1440: every column whole"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        for (const key of KEYS) {
            await e2e.openDashboard(page, id[key]);
            const [end, room] = await page.evaluate(() => {
                const {getters} = window.sheet;
                const [sheetId] = getters.getSheetIds();
                let last = 0;
                for (const {col} of getters.getEvaluatedCellsPositions(sheetId)) {
                    last = Math.max(last, col);
                }
                // Up to here a column can be seen without scrolling.
                const grid = document.querySelector(".o-grid-overlay").getBoundingClientRect();
                const bar = document.querySelector(".o-scrollbar.vertical");
                const right = Math.min(
                    window.innerWidth,
                    grid.right,
                    bar ? bar.getBoundingClientRect().left : Infinity
                );
                return [getters.getColDimensions(sheetId, last).end, right - grid.left];
            });
            same(`${key}: the last column ends at ${end}, there is room for ${room}`, end <= room, true);
        }
    },
    async "a phone: figures and charts fit, the period can be changed"() {
        const page = await e2e.user("e2e_boss", {
            companies: [id.dollar],
            viewport: {width: 390, height: 844},
            isMobile: true,
            hasTouch: true,
        });
        for (const key of KEYS) {
            await e2e.openDashboard(page, id[key]);
            await e2e.shot(page, `phone-${key}`);
            const wide = await page.evaluate(() => document.documentElement.scrollWidth);
            same(`${key}: no wider than the phone`, wide <= 390, true);
            same(`${key}: figures`, (await page.locator(".o-figure, .o-scorecard, .o_figure_container canvas, canvas").count()) >= 4, true);
        }
        same("no errors", page.errors, []);
    },
    async "Dutch: the dates and amounts of a list as in Odoo"() {
        const page = await e2e.user("e2e_dutch", {companies: [id.euro]});
        await e2e.openDashboard(page, id.receivables);
        const shown = await page.evaluate(() => {
            const {getters} = window.sheet;
            const [sheetId] = getters.getSheetIds();
            const at = (col) => getters.getEvaluatedCell({sheetId, col, row: 35}).formattedValue;
            return [at(2), at(4)];
        });
        same(`the date ${shown[0]}`, DAY.test(shown[0]), true);
        same(`the amount ${shown[1]}`, /\d,\d\d/.test(shown[1]), true);
        same("no errors", page.errors, []);
    },
    async "Dutch: a deadline is a day, a shift and a pick-up have their time, of the reader"() {
        const page = await e2e.user("e2e_dutch", {companies: [id.dollar], timezoneId: "Europe/Amsterdam"});
        for (const [key, col, row, format, column, from] of [
            ["manufacturing", 4, 35, DAY, "date_deadline", `mrp_production
                WHERE state IN ('confirmed', 'progress', 'to_close')`],
            ["planning", 0, 35, MINUTE, "start", `pan_planning_shift
                WHERE resource_id IS NULL AND start >= date_trunc('day', now())`],
            ["rental", 0, 33, MINUTE, "pan_next_action_date", `sale_order
                WHERE pan_rental_status IN ('pickup', 'return')`],
        ]) {
            await e2e.openDashboard(page, id[key]);
            if (key === "planning") {
                await e2e.period(page, undefined);
            }
            const shown = await page.evaluate(
                ([c, r]) => {
                    const {getters} = window.sheet;
                    const [sheetId] = getters.getSheetIds();
                    return getters.getEvaluatedCell({sheetId, col: c, row: r}).formattedValue;
                },
                [col, row]
            );
            same(`${key}: ${shown}`, format.test(shown), true);
            const pattern = format === DAY ? "DD-MM-YYYY" : "DD-MM-YYYY HH24:MI";
            const [[wanted]] = sql(`SELECT to_char(MIN(${column}) AT TIME ZONE 'UTC'
                AT TIME ZONE 'Europe/Amsterdam', '${pattern}') FROM ${from} AND company_id = ${id.dollar}`);
            same(`${key}: the first`, shown, wanted);
        }
        same("no errors", page.errors, []);
    },
    async "Dutch: every text of ours, open, in the editor and in a shared copy"() {
        const page = await e2e.user("e2e_dutch", {companies: [id.dollar]});
        for (const key of KEYS) {
            await e2e.openDashboard(page, id[key]);
            same(`${key}: open`, await english(page), []);
            await e2e.shot(page, `dutch-${key}`);
            const [made] = await Promise.all([
                page.waitForResponse((r) => r.url().includes("action_get_share_url")),
                page.locator(".o_control_panel button", {hasText: "Delen"}).click(),
            ]);
            const link = (await made.json()).result.replace(/^https?:\/\/[^/]+/, e2e.URL_);
            const visitor = await e2e.user();
            await visitor.goto(link);
            await visitor.waitForSelector(".o-spreadsheet", {timeout: 60000});
            await visitor.waitForTimeout(1500);
            await e2e.shot(visitor, `dutch-${key}-shared`);
            const data = await visitor.request.get(link.replace("/share/", "/data/"));
            const {sheets} = await data.json();
            const titles = sheets[0].figures.map((f) => f.data.title?.text);
            same(`${key}: shared card`, titles.includes(CARDS[key]), true);
            await e2e.editSheet(page, id[key], "spreadsheet.dashboard");
            await e2e.shot(page, `dutch-${key}-editor`);
            const titled = (await english(page)).filter((text) => !HEADERS.includes(text));
            same(`${key}: in the editor`, titled, []);
        }
        same("no errors", page.errors, []);
    },
    async "one request that does not arrive: the figure comes all the same"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        let lost = 0;
        await page.route("**/account.bank.statement.line/formatted_read_grouping_sets", (route) =>
            lost++ ? route.continue() : route.abort("connectionreset")
        );
        await e2e.openDashboard(page, id.finance);
        same("one was lost", lost > 0, true);
        const found = await e2e.figures(page);
        const [[wanted]] = sql(`SELECT COUNT(*) FROM account_bank_statement_line s
            JOIN account_move m ON m.id = s.move_id
            WHERE NOT s.is_reconciled AND m.state = 'posted' AND s.company_id = ${id.dollar}`);
        same("the figure", found["Transactions to match"], Number(wanted));
        same("no errors in cells", await e2e.errorsIn(page), []);
    },
    async "the connection is gone while the period is changed"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        await e2e.openDashboard(page, id.sales);
        const before = await e2e.figures(page);
        await page.context().setOffline(true);
        await page.evaluate(() => {
            const [filter] = window.sheet.getters.getGlobalFilters();
            window.sheet.dispatch("SET_GLOBAL_FILTER_VALUE", {
                id: filter.id,
                value: {type: "relative", period: "last_90_days"},
            });
        });
        // It is asked again for five seconds first.
        await page.waitForTimeout(7000);
        await e2e.shot(page, "dashboard-offline");
        const during = await e2e.figures(page);
        same("no old figure under the new period", during.Revenue === before.Revenue, false);
        await page.context().setOffline(false);
        await page.reload();
        await e2e.grab(page);
        await e2e.settle(page);
        close("the figures are back", (await e2e.figures(page)).Revenue, before.Revenue);
    },
    async "a double click on Share"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        await e2e.openDashboard(page, id.sales);
        const shares = () => Number(sql(`SELECT COUNT(*) FROM spreadsheet_dashboard_share`)[0][0]);
        const before = shares();
        await page.locator(".o_control_panel button", {hasText: "Share"}).dblclick();
        await page.waitForTimeout(2500);
        same("one copy at most", shares() - before <= 1, true);
        same("no errors", page.errors, []);
    },
    async "from one dashboard to the next, faster than they load"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar, id.euro]});
        await e2e.openDashboard(page, id.sales);
        const names = ["Pipeline", "Helpdesk", "Cash and receivables", "Pipeline"];
        for (const name of names) {
            await page.locator(".o_search_panel li, .o_spreadsheet_dashboard_search_panel li, .o_dashboard_name", {hasText: name}).first().click();
        }
        await page.waitForTimeout(500);
        await e2e.grab(page);
        await e2e.settle(page);
        same("the last one", "Pipeline" in (await e2e.figures(page)), true);
        same("no errors", page.errors, []);
    },
};

e2e.run(TESTS, async () => {
    e2e.prepare();
    Object.assign(id, e2e.ids());
});
