// Making and editing a spreadsheet as people do: from a list, a pivot and a
// graph of Odoo, by upload, with strange content, in another language, very big,
// copied, archived and deleted, also while somebody else has it open.
//
//   ODOO_URL=... ODOO_PSQL=... ODOO_SHELL=... node tools/e2e/sheets.cjs [name]
//
// Needs the app Purchase, and python3 with openpyxl, which opens what was downloaded, and LibreOffice
// (soffice), which computes it again.
const {execFileSync} = require("child_process");
const fs = require("fs");
const path = require("path");
const e2e = require("./lib.cjs");
const {cell, close, same, sql, until} = e2e;

const id = {};
const tmp = e2e.folder();
const SALE = `state = 'sale' AND company_id = `;

async function type(page, xc, text, enter = true) {
    const [col, row] = [xc.charCodeAt(0) - 65, Number(xc.slice(1)) - 1];
    await page.evaluate(([c, r]) => window.sheet.selection.selectCell(c, r), [col, row]);
    await page.waitForTimeout(120);
    await page.keyboard.type(text);
    if (enter) {
        await page.keyboard.press("Enter");
    }
}

const stored = (page) =>
    until("all is stored", () =>
        page.evaluate(() => window.sheet.getters.isFullySynchronized())
    );

const create = async (page, vals = {}) =>
    (await page.rpc("spreadsheet.spreadsheet", "create", [[{name: "E2E sheet", ...vals}]]))[0];

/** Every cell of an .xlsx: {sheet: {A1: {type, value, formula}}}. */
function read(file) {
    const code = `
import json, sys, openpyxl
shown = openpyxl.load_workbook(sys.argv[1], data_only=True)
book = openpyxl.load_workbook(sys.argv[1])
print(json.dumps({s.title: {c.coordinate: {
    "type": c.data_type,
    "value": str(shown[s.title][c.coordinate].value),
    "formula": str(getattr(c.value, "text", c.value)) if c.data_type == "f" else "",
} for r in s for c in r if c.value is not None} for s in book}))`;
    return JSON.parse(
        execFileSync("python3", ["-I", "-W", "ignore", "-c", code, file]).toString()
    );
}

/** The dialog to put a list, pivot or graph in a new spreadsheet. */
async function insert(page) {
    await page.waitForSelector(".modal button.btn-primary", {timeout: 15000});
    await e2e.shot(page, "insert-dialog");
    await page.locator(".modal button.btn-primary").first().click();
    await page.waitForSelector(".o-grid", {timeout: 60000});
    await e2e.grab(page);
    await e2e.settle(page);
    await page.waitForTimeout(800);
}

const toSpreadsheet = (page) =>
    page.locator("[data-tooltip='Add to spreadsheet']").first().click();

const act = (page, action) =>
    page.evaluate((a) => odoo.__WOWL_DEBUG__.root.env.services.action.doAction(a), action);

/** What the open spreadsheet holds. */
const holds = (page) =>
    page.evaluate(() => {
        const {getters} = window.sheet;
        const charts = getters.getSheetIds().map((s) => getters.getChartIds(s).length);
        return [
            getters.getSheetIds().length,
            getters.getPivotIds().length,
            getters.getListIds().length,
            charts.reduce((a, b) => a + b),
        ];
    });

const noErrors = (page, allowed = /^$/) =>
    same("no error for the user", page.errors.filter((e) => !allowed.test(e)), []);

/** The file as another program saves it, with every formula computed again. */
function recalculated(file) {
    const out = path.join(tmp, "recalculated");
    const profile = `-env:UserInstallation=file://${path.join(tmp, "office")}`;
    const options = {stdio: "ignore", timeout: 120000};
    execFileSync("soffice", [profile, "--headless", "--convert-to", "ods", "--outdir", out, file], options);
    const between = path.join(out, `${path.basename(file, ".xlsx")}.ods`);
    execFileSync("soffice", [profile, "--headless", "--convert-to", "xlsx", "--outdir", out, between], options);
    return path.join(out, path.basename(file));
}

/** Texts the engine may take for a number, a date, a time, true or a formula. */
const ODD = [
    "00123", "12E5", "1e5", "10 AM", "3:30 PM", "12/25/2026", "1 2", "5\u00a0000", "TRUE", "=1+1",
];

const TESTS = {
    async "a new spreadsheet from the button New"() {
        const page = await e2e.user("e2e_boss");
        await page.goto(`${e2e.URL_}/odoo/action-spreadsheet_oca.spreadsheet_spreadsheet_act_window`);
        await page.locator(".o_control_panel button", {hasText: "New"}).first().click();
        await page.fill(".o_field_widget[name=name] input, .o_field_widget[name=name] textarea", "E2E 🚀 <b>new</b> جديد");
        await page.locator("button", {hasText: "Edit"}).first().click();
        await page.waitForSelector(".o-grid", {timeout: 30000});
        await e2e.grab(page);
        await type(page, "A1", "hello");
        await stored(page);
        noErrors(page);
        const [[count]] = sql(`SELECT COUNT(*) FROM spreadsheet_spreadsheet WHERE name LIKE 'E2E 🚀%'`);
        same("one was made", Number(count) >= 1, true);
    },
    async "a pivot from Sales Analysis"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        await act(page, {
            type: "ir.actions.act_window",
            name: "E2E pivot",
            res_model: "sale.report",
            views: [[false, "pivot"]],
            domain: [["state", "=", "sale"]],
            context: {pivot_row_groupby: ["partner_id"], pivot_measures: ["price_subtotal"]},
        });
        await page.waitForSelector(".o_pivot table");
        await toSpreadsheet(page);
        await insert(page);
        same("no cell has an error", await e2e.errorsIn(page), []);
        const total = await page.evaluate(() => {
            const {getters} = window.sheet;
            const values = [...getters.getEvaluatedCells(getters.getActiveSheetId())];
            return Math.max(...values.map((c) => c.value).filter((v) => typeof v === "number"));
        });
        const [[wanted]] = sql(`SELECT SUM(l.price_subtotal / COALESCE(NULLIF(o.currency_rate, 0), 1))
            FROM sale_order o JOIN sale_order_line l ON l.order_id = o.id WHERE o.${SALE.replace("company", "o.company")}${id.dollar}`);
        close("the total", total, wanted);
        await e2e.shot(page, "sheet-pivot");
        noErrors(page);
    },
    async "a list of orders, with names that look like a formula"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        await act(page, {
            type: "ir.actions.act_window",
            name: "E2E customers",
            res_model: "res.partner",
            views: [[false, "list"]],
            domain: [["name", "=like", "=1+1%"]],
        });
        await page.waitForSelector(".o_data_row");
        await toSpreadsheet(page);
        await insert(page);
        const found = await page.evaluate(() => {
            const {getters} = window.sheet;
            return [...getters.getEvaluatedCells(getters.getActiveSheetId())].map((c) => c.value);
        });
        same("the name as it is", found.includes("=1+1 Trading"), true);
        same("no cell has an error", await e2e.errorsIn(page), []);
        await e2e.shot(page, "sheet-list");
        noErrors(page);
    },
    async "a graph of orders"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        await act(page, {
            type: "ir.actions.act_window",
            name: "E2E graph",
            res_model: "sale.report",
            views: [[false, "graph"]],
            context: {graph_groupbys: ["state"], graph_measure: "price_subtotal"},
        });
        await page.waitForSelector(".o_graph_renderer canvas");
        await toSpreadsheet(page);
        await insert(page);
        same("charts", await page.evaluate(() => window.sheet.getters.getChartIds(window.sheet.getters.getActiveSheetId()).length), 1);
        noErrors(page);
    },
    async "put in a spreadsheet, then refreshed and gone back to: once, in the same one"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        for (const [view, wanted] of [
            ["pivot", [1, 1, 0, 0]],
            ["list", [1, 0, 1, 0]],
            ["graph", [1, 0, 0, 1]],
        ]) {
            await page.evaluate(
                (v) =>
                    odoo.__WOWL_DEBUG__.root.env.services.action.doAction(
                        {
                            type: "ir.actions.act_window",
                            name: `E2E put ${v}`,
                            res_model: "sale.order",
                            views: [[false, v]],
                        },
                        {clearBreadcrumbs: true}
                    ),
                view
            );
            await page.waitForSelector(".o_data_row, .o_pivot table, .o_graph_renderer canvas");
            await toSpreadsheet(page);
            await insert(page);
            const name = () => page.locator(".o_control_panel").first().innerText();
            const title = await name();
            same(`${view}: put in`, await holds(page), wanted);
            await stored(page);
            await page.reload();
            await e2e.grab(page);
            await e2e.settle(page);
            same(`${view}: after a refresh`, [await name(), await holds(page)], [title, wanted]);
            // Its address in another tab.
            const other = await page.context().newPage();
            await other.goto(page.url());
            await e2e.grab(other);
            await e2e.settle(other);
            same(`${view}: in another tab`, await holds(other), wanted);
            await other.close();
        }
        // On to a record and back through the breadcrumbs.
        await act(page, {
            type: "ir.actions.act_window",
            name: "E2E orders",
            res_model: "sale.order",
            views: [[false, "list"]],
        });
        await page.waitForSelector(".o_data_row");
        await toSpreadsheet(page);
        await insert(page);
        const title = "E2E orders";
        await act(page, {
            type: "ir.actions.act_window",
            res_model: "res.partner",
            views: [[false, "list"]],
        });
        await page.waitForSelector(".o_list_view .o_data_row");
        await page.locator(".breadcrumb a", {hasText: title}).last().click();
        await page.waitForSelector(".o-grid");
        await e2e.grab(page);
        await e2e.settle(page);
        same("after going back", await holds(page), [1, 0, 1, 0]);
        noErrors(page);
    },
    async "a dashboard being edited is the same one after a refresh"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        await e2e.editSheet(page, id.crm, "spreadsheet.dashboard");
        const before = await holds(page);
        await page.reload();
        await e2e.grab(page);
        await e2e.settle(page);
        same("the same", await holds(page), before);
        const other = await page.context().newPage();
        await other.goto(page.url());
        await e2e.grab(other);
        await e2e.settle(other);
        same("in another tab", await holds(other), before);
        noErrors(page);
    },
    async "strange formulas and texts"() {
        const page = await e2e.user("e2e_boss");
        const sheet = await create(page);
        await e2e.editSheet(page, sheet);
        const texts = {
            A1: "=1/0",
            A2: "=A2+1",
            A3: "=NOSUCH(1)",
            A4: "=PIVOT.VALUE(99,\"x\")",
            A5: "<img src=x onerror=window.hacked=1>",
            A6: "'=1+1",
            A7: "=\"<b>\"&\"🚀 النور\"",
            A8: "[click](javascript:window.hacked=1)",
            A9: "=ODOO.LIST(7,1,\"name\")",
        };
        for (const [xc, text] of Object.entries(texts)) {
            await type(page, xc, text);
        }
        await stored(page);
        const shown = () => Promise.all(Object.keys(texts).map((xc) => cell(page, "Sheet1", xc, true)));
        const before = await shown();
        await e2e.shot(page, "sheet-strange");
        await page.reload();
        await e2e.grab(page).catch(() => {});
        await e2e.editSheet(page, sheet);
        same("the same after opening it again", await shown(), before);
        same("nothing ran", await page.evaluate(() => window.hacked || 0), 0);
        await page.evaluate(() => {
            const {getters} = window.sheet;
            const sheetId = getters.getActiveSheetId();
            const found = getters.getEvaluatedCell({sheetId, col: 0, row: 7});
            window.linked = found.link?.url || "";
        });
        same("no link that runs", /^javascript/.test(await page.evaluate(() => window.linked)), false);
        noErrors(page);
    },
    async "Dutch notation: a decimal comma, and a semicolon in a formula"() {
        const page = await e2e.user("e2e_dutch");
        const sheet = await create(page);
        await e2e.editSheet(page, sheet);
        const [name] = await page.evaluate(() => {
            const {getters} = window.sheet;
            return [getters.getSheetName(getters.getActiveSheetId())];
        });
        await type(page, "A1", "1234,5");
        await type(page, "A2", "=SUM(A1;0,5)");
        await type(page, "A3", "31-12-2026");
        await stored(page);
        same("the number", await cell(page, name, "A1"), 1234.5);
        same("the sum", await cell(page, name, "A2"), 1235);
        same("the date", typeof (await cell(page, name, "A3")), "number");
        // The same spreadsheet for somebody with another notation.
        const boss = await e2e.user("admin");
        await e2e.editSheet(boss, sheet);
        same("the sum for a colleague", await cell(boss, name, "A2"), 1235);
        noErrors(page);
    },
    async "a very big sheet: 40,000 cells pasted at once"() {
        const page = await e2e.user("e2e_boss");
        const sheet = await create(page, {name: "E2E big"});
        await e2e.editSheet(page, sheet);
        await page.evaluate(() => {
            const {getters} = window.sheet;
            const sheetId = getters.getActiveSheetId();
            window.sheet.dispatch("ADD_COLUMNS_ROWS", {
                sheetId, sheetName: "Sheet1", dimension: "ROW", position: "after", base: 99, quantity: 1950,
            });
            const line = Array.from({length: 20}, (_, i) => `text number ${i}`).join("\t");
            const text = Array(2000).fill(line).join("\n");
            window.sheet.selection.selectCell(0, 0);
            window.sheet.dispatch("PASTE_FROM_OS_CLIPBOARD", {
                clipboardContent: {text},
                target: [{left: 0, top: 0, right: 0, bottom: 0}],
            });
        });
        await until("stored", () => page.evaluate(() => window.sheet.getters.isFullySynchronized()), 60000);
        same("no message", await page.locator(".o_notification").allInnerTexts(), []);
        const other = await e2e.user("admin");
        const start = Date.now();
        await e2e.editSheet(other, sheet);
        same("the last cell", await cell(other, "Sheet1", "T2000"), "text number 19");
        console.log(`      opened in ${Date.now() - start} ms`);
        await page.locator(".o_menu_brand, .o_back_button, .breadcrumb-item a").first().click();
        noErrors(page);
    },
    async "download as xlsx, opened again: the figures, and the names as they are"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar, id.euro]});
        await e2e.openDashboard(page, id.sales);
        const figures = await e2e.figures(page);
        const table = await e2e.table(page, "A20", 3, 7);
        const [made] = await Promise.all([
            page.waitForResponse((r) => r.url().includes("action_get_share_url")),
            page.locator(".o_control_panel button", {hasText: "Share"}).click(),
        ]);
        const link = (await made.json()).result.replace(/^https?:\/\/[^/]+/, e2e.URL_);
        const answer = await page.request.get(link.replace("/share/", "/download/"));
        same("answer", answer.status(), 200);
        const file = path.join(tmp, "dashboard.xlsx");
        fs.writeFileSync(file, await answer.body());
        const book = read(file);
        const [first, second] = Object.values(book);
        close("revenue", second.B2?.value, figures.Revenue);
        close("orders", second.B3?.value, figures.Orders);
        let odd = 0;
        table.forEach(([name, amount], i) => {
            const found = first[`A${20 + i}`];
            same(`customer ${i + 1}`, found?.value, name);
            if (name.startsWith("=")) {
                same("not a formula", found.formula.replace(/^=/, ""), `"${name}"`);
                odd++;
            }
            close(`amount ${i + 1}`, first[`B${20 + i}`]?.value, amount);
        });
        same("a name that starts with = is among them", odd, 1);
        // The page behind the link shows the same names.
        const shared = await page.request.get(link.replace("/share/", "/data/"));
        const {sheets} = await shared.json();
        const names = table.map((_, i) => sheets[0].cells[`A${20 + i}`]);
        same("in the shared page", names.includes('="=1+1 Trading"'), true);
        noErrors(page);
    },
    async "download from the editor"() {
        const page = await e2e.user("e2e_boss");
        const sheet = await create(page, {name: "E2E download / *?"});
        await e2e.editSheet(page, sheet);
        await type(page, "A1", "12.5");
        await type(page, "A2", "=A1*2");
        await type(page, "A3", '="00123"');
        await type(page, "A4", '<b>&"');
        await stored(page);
        await page.locator(".o-topbar-menu", {hasText: "File"}).click();
        await e2e.shot(page, "sheet-file-menu");
        const [download] = await Promise.all([
            page.waitForEvent("download", {timeout: 20000}),
            page.locator(".o-menu-item", {hasText: /download|xlsx/i}).first().click(),
        ]);
        const file = path.join(tmp, "editor.xlsx");
        await download.saveAs(file);
        const [first] = Object.values(read(file));
        const cells = [first.A1, first.A2, first.A3, first.A4];
        same("cells", cells.map((c) => [c.type, c.formula, c.value]), [
            ["n", "", "12.5"],
            ["f", "=A1*2", "25"],
            ["f", '="00123"', "00123"],
            ["s", "", "<b>&\""],
        ]);
        noErrors(page);
    },
    async "names that look like something else, in an xlsx"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        const admin = await e2e.user("admin");
        const names = [
            ...ODD, '=A1&"x"\\', '12/25/2026"', `=${"y".repeat(300)}`, "12 Months",
        ];
        const made = await page.rpc("res.partner", "create", [
            names.map((name) => ({name, comment: "E2E odd"})),
        ]);
        await act(page, {
            type: "ir.actions.act_window",
            name: "E2E odd names",
            res_model: "res.partner",
            views: [[false, "list"]],
            domain: [["id", "in", made]],
        });
        await page.waitForSelector(".o_data_row");
        await toSpreadsheet(page);
        await insert(page);
        await stored(page);
        await page.locator(".o-topbar-menu", {hasText: "File"}).click();
        const [download] = await Promise.all([
            page.waitForEvent("download", {timeout: 20000}),
            page.locator(".o-menu-item", {hasText: /xlsx/i}).first().click(),
        ]);
        const file = path.join(tmp, "names.xlsx");
        await download.saveAs(file);
        for (const [when, book] of [["as made", file], ["recalculated", recalculated(file)]]) {
            const [first] = Object.values(read(book));
            const cells = names.map((_, i) => first[`A${i + 2}`]);
            same(`the names, ${when}`, cells.map((c) => c?.value).sort(), [...names].sort());
            for (const {type: kind, formula, value} of cells) {
                same(`${value} is a text, ${when}`, kind === "s" || kind === "f", true);
                const outside = formula.replace(/"[^"]*"/g, "");
                same(`only texts in ${formula.slice(0, 30)}`, /^(=?(CHAR\(\d+\)|&)*)$/.test(outside), true);
            }
        }
        await admin.rpc("res.partner", "unlink", [made]);
        noErrors(page);
    },
    async "names and a filter that look like something else, in a shared copy"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        const admin = await e2e.user("admin");
        const products = await page.rpc("product.product", "search", [
            [["name", "=", "E2E product 1"]],
        ]);
        const partners = await page.rpc("res.partner", "create", [
            ODD.map((name) => ({name, comment: "E2E odd"})),
        ]);
        const context = {allowed_company_ids: [id.dollar]};
        const quotations = await page.rpc(
            "sale.order",
            "create",
            [
                partners.map((partner, i) => ({
                    partner_id: partner,
                    company_id: id.dollar,
                    order_line: [[0, 0, {product_id: products[0], price_unit: 9e6 - i}]],
                })),
            ],
            {context}
        );
        const copy = [].concat(await admin.rpc("spreadsheet.dashboard", "copy", [[id.sales]]))[0];
        try {
            await e2e.editSheet(admin, copy, "spreadsheet.dashboard");
            await admin.evaluate(() => {
                for (const [i, value] of ["00123", "10-12"].entries()) {
                    window.sheet.dispatch("ADD_GLOBAL_FILTER", {
                        filter: {
                            id: `odd${i}`,
                            type: "text",
                            label: i ? "12E5" : "Reference",
                            defaultValue: {operator: "ilike", strings: [value]},
                        },
                    });
                }
            });
            await stored(admin);
            await e2e.openDashboard(page, copy);
            await e2e.shot(page, "odd-names");
            const [made] = await Promise.all([
                page.waitForResponse((r) => r.url().includes("action_get_share_url")),
                page.locator(".o_control_panel button", {hasText: "Share"}).click(),
            ]);
            const link = (await made.json()).result.replace(/^https?:\/\/[^/]+/, e2e.URL_);
            // What the page behind the link does: it opens the data in the engine.
            const shown = await page.evaluate(async (url) => {
                const {Model} = odoo.loader.modules.get("@odoo/o-spreadsheet");
                const data = await (await fetch(url)).json();
                const {getters} = new Model(data, {mode: "readonly"});
                const sheets = getters.getSheetIds();
                const at = (sheetId, col, row) => {
                    const {type, value} = getters.getEvaluatedCell({sheetId, col, row});
                    return [type, value];
                };
                return {
                    texts: [...getters.getEvaluatedCells(sheets[0])]
                        .filter(({type}) => type === "text")
                        .map(({value}) => value),
                    filters: [[0, 2], [1, 2], [0, 3], [1, 3]].map(([c, r]) => at(sheets.at(-1), c, r)),
                    dates: [at(sheets.at(-1), 1, 1), at(sheets.at(-1), 2, 1)],
                };
            }, link.replace("/share/", "/data/"));
            same("names that changed", ODD.filter((name) => !shown.texts.includes(name)), []);
            const wanted = ["Reference", "00123", "12E5", "10-12"];
            same("the filters", shown.filters, wanted.map((text) => ["text", text]));
            same("the period", shown.dates.map(([kind]) => kind), ["number", "number"]);
            const answer = await page.request.get(link.replace("/share/", "/download/"));
            const file = path.join(tmp, "shared.xlsx");
            fs.writeFileSync(file, await answer.body());
            for (const [when, name] of [["as made", file], ["recalculated", recalculated(file)]]) {
                const book = Object.values(read(name));
                const cells = ["A3", "B3", "A4", "B4"].map((xc) => book.at(-1)[xc]);
                same(`the filters in the xlsx, ${when}`, cells.map((c) => c?.value), wanted);
                same("texts", cells.every((c) => c.type === "s" || c.type === "f"), true);
                const texts = Object.values(book[0])
                    .filter(({type}) => type === "s" || type === "f")
                    .map(({value}) => value);
                same(`names that changed in the xlsx, ${when}`, ODD.filter((n) => !texts.includes(n)), []);
            }
            noErrors(page);
        } finally {
            await admin.rpc("spreadsheet.dashboard", "unlink", [[copy]]);
            await page.rpc("sale.order", "unlink", [quotations]);
            await admin.rpc("res.partner", "unlink", [partners]);
        }
    },
    async "purchases of two companies: in the currency of the one in front, once"() {
        for (const companies of [
            [id.dollar, id.euro],
            [id.euro, id.dollar],
            [id.euro],
        ]) {
            const [front] = companies;
            const [[wanted]] = sql(`SELECT SUM(l.price_subtotal / COALESCE(o.currency_rate, 1)
                    / CASE WHEN o.company_id = ${front} THEN 1 ELSE (
                        SELECT rate FROM res_currency_rate r
                        WHERE r.company_id = ${front} AND r.name <= CURRENT_DATE AND r.currency_id = (
                            SELECT currency_id FROM res_company WHERE id = o.company_id)
                        ORDER BY r.name DESC LIMIT 1) END)
                FROM purchase_order_line l JOIN purchase_order o ON o.id = l.order_id
                WHERE o.state = 'purchase' AND o.company_id IN (${companies})`);
            same("there are purchases", Number(wanted) > 0, true);
            const page = await e2e.user("e2e_boss", {companies});
            for (const view of ["pivot", "graph"]) {
                await page.evaluate(
                    (v) =>
                        odoo.__WOWL_DEBUG__.root.env.services.action.doAction(
                            {
                                type: "ir.actions.act_window",
                                name: `E2E purchases ${v}`,
                                res_model: "purchase.report",
                                views: [[false, v]],
                                domain: [["state", "=", "purchase"]],
                                context: {
                                    pivot_measures: ["untaxed_total"],
                                    pivot_row_groupby: ["company_id"],
                                    pivot_column_groupby: [],
                                    graph_measure: "untaxed_total",
                                    graph_groupbys: ["company_id"],
                                },
                            },
                            {clearBreadcrumbs: true}
                        ),
                    view
                );
                await page.waitForSelector(".o_pivot table, .o_graph_renderer canvas");
                await toSpreadsheet(page);
                await insert(page);
                const found = await page.evaluate(() => {
                    const {getters} = window.sheet;
                    const sheetId = getters.getActiveSheetId();
                    const [chart] = getters.getChartIds(sheetId);
                    if (chart) {
                        const {data} = getters.getChartRuntime(chart).chartJsConfig;
                        return data.datasets.flatMap((set) => set.data).reduce((a, b) => a + (b || 0), 0);
                    }
                    const values = [...getters.getEvaluatedCells(sheetId)].map((c) => c.value);
                    return Math.max(...values.filter((v) => typeof v === "number"));
                });
                close(`${view}, company ${companies}`, found, wanted, 0.5);
            }
            noErrors(page);
        }
    },
    async "a list put in a spreadsheet that is there already"() {
        const page = await e2e.user("e2e_boss", {companies: [id.dollar]});
        const sheet = await create(page, {name: "E2E there already"});
        await e2e.editSheet(page, sheet);
        await type(page, "A1", "mine");
        await stored(page);
        await act(page, {
            type: "ir.actions.act_window",
            name: "E2E added",
            res_model: "sale.order",
            views: [[false, "list"]],
        });
        await page.waitForSelector(".o_data_row");
        await toSpreadsheet(page);
        await page.locator(".modal", {hasText: "Add to spreadsheet"}).waitFor();
        await page.locator(".modal").getByText("Add to spreadsheet", {exact: true}).click();
        const field = page.locator(".modal .o_field_widget[name=spreadsheet_id] input");
        await field.fill("E2E there already");
        await page.locator(".o-autocomplete--dropdown-item", {hasText: "E2E there already"}).first().click();
        await insert(page);
        same("on a sheet of its own", await holds(page), [2, 0, 1, 0]);
        same("what was there", await cell(page, "Sheet1", "A1"), "mine");
        await stored(page);
        await page.reload();
        await e2e.grab(page);
        await e2e.settle(page);
        same("after a refresh", await holds(page), [2, 0, 1, 0]);
        await page.rpc("spreadsheet.spreadsheet", "unlink", [[sheet]]);
        noErrors(page);
    },
    async "upload an xlsx, and files that are none"() {
        const page = await e2e.user("e2e_boss");
        const good = path.join(tmp, "good.xlsx");
        execFileSync("python3", ["-I", "-c", `
import sys, openpyxl
b = openpyxl.Workbook(); s = b.active; s.title = "Data"; s["A1"] = "büro 🚀"; s["B1"] = 2; s["B2"] = "=B1*21"
for i, text in enumerate(sys.argv[2:]):
    c = s.cell(3 + i, 1); c.value = text; c.data_type = "s"
b.save(sys.argv[1])`, good, ...ODD, "0612345678", "10-12"]);
        const files = {
            "empty.xlsx": "",
            "text.xlsx": "this is no spreadsheet",
            "half.xlsx": fs.readFileSync(good).subarray(0, 900),
        };
        const list = async () => {
            await page.goto(`${e2e.URL_}/odoo/action-spreadsheet_oca.spreadsheet_spreadsheet_act_window?view_type=list`);
            await page.waitForSelector(".o_list_view, .o_kanban_view");
            if (await page.locator(".o_switch_view.o_list").count()) {
                await page.locator(".o_switch_view.o_list").click();
            }
            await page.waitForSelector(".o_button_upload_spreadsheet");
        };
        await list();
        await page.locator(".spreadsheet_file_uploader, input[type=file]").first().setInputFiles(good);
        await page.waitForSelector(".o_form_view", {timeout: 20000});
        await page.locator("button", {hasText: "Edit"}).first().click();
        await page.waitForSelector(".o-grid", {timeout: 30000});
        await e2e.grab(page);
        await e2e.settle(page);
        same("the text", await cell(page, "Data", "A1"), "büro 🚀");
        same("the formula", await cell(page, "Data", "B2"), 42);
        const texts = [...ODD, "0612345678", "10-12"];
        const found = await Promise.all(texts.map((_, i) => cell(page, "Data", `A${3 + i}`)));
        same("texts that look like something else", found, texts);
        noErrors(page);
        for (const [name, content] of Object.entries(files)) {
            const file = path.join(tmp, name);
            fs.writeFileSync(file, content);
            await list();
            page.errors.length = 0;
            await page.locator(".spreadsheet_file_uploader, input[type=file]").first().setInputFiles(file);
            await page.waitForTimeout(2500);
            const said = (await page.locator(".modal, .o_notification").allInnerTexts()).join(" ");
            await e2e.shot(page, `upload-${name}`);
            same(`${name}: a message people understand (${said.slice(0, 120)})`, /not an Excel file|is empty/i.test(said), true);
            same(`${name}: no traceback`, /Traceback|Oops/i.test(said), false);
        }
    },
    async "copy, archive, restore and delete"() {
        const page = await e2e.user("e2e_boss");
        const sheet = await create(page, {name: "E2E whole"});
        await e2e.editSheet(page, sheet);
        await type(page, "A1", "all of it");
        await stored(page);
        const [copy] = await page.rpc("spreadsheet.spreadsheet", "copy", [[sheet]]).then((r) => [].concat(r));
        await page.rpc("spreadsheet.spreadsheet", "action_archive", [[sheet]]);
        await page.rpc("spreadsheet.spreadsheet", "action_unarchive", [[sheet]]);
        await page.rpc("spreadsheet.spreadsheet", "unlink", [[sheet]]);
        const other = await e2e.user("e2e_boss");
        await e2e.editSheet(other, copy);
        same("the copy", await cell(other, "Sheet1", "A1"), "all of it");
        const [[left]] = sql(`SELECT COUNT(*) FROM spreadsheet_oca_revision
            WHERE model = 'spreadsheet.spreadsheet' AND res_id = ${sheet}`);
        same("no changes left of the deleted one", Number(left), 0);
        // Who still has the deleted one open types on: a message, not silence.
        await type(page, "A2", "too late");
        await until("a message", async () => {
            const said = await page.locator(".o_notification, .modal").allInnerTexts();
            return said.some((t) => t.trim()) || said;
        });
        await e2e.shot(page, "sheet-deleted");
    },
    async "archived while a colleague types"() {
        const page = await e2e.user("e2e_boss");
        const sheet = await create(page, {name: "E2E archived"});
        await e2e.editSheet(page, sheet);
        await type(page, "A1", "one");
        await stored(page);
        const other = await e2e.user("admin");
        await other.rpc("spreadsheet.spreadsheet", "action_archive", [[sheet]]);
        await type(page, "A2", "two");
        await stored(page);
        await other.rpc("spreadsheet.spreadsheet", "action_unarchive", [[sheet]]);
        await e2e.editSheet(other, sheet);
        same("both cells", [await cell(other, "Sheet1", "A1"), await cell(other, "Sheet1", "A2")], ["one", "two"]);
        noErrors(page);
    },
    async "a dashboard edited: readers see it, a filter added works"() {
        const page = await e2e.user("admin");
        const copy = [].concat(await page.rpc("spreadsheet.dashboard", "copy", [[id.sales]]))[0];
        await e2e.editSheet(page, copy, "spreadsheet.dashboard");
        await type(page, "A45", "edited by hand");
        await page.evaluate(() => {
            const {getters} = window.sheet;
            const matching = Object.fromEntries(
                getters.getPivotIds().map((pivotId) => [
                    pivotId,
                    getters.getPivotCoreDefinition(pivotId).model.startsWith("sale")
                        ? {chain: "user_id", type: "many2one"}
                        : {},
                ])
            );
            window.sheet.dispatch("ADD_GLOBAL_FILTER", {
                filter: {id: "e2e", type: "relation", label: "Seller", modelName: "res.users"},
                pivot: matching,
            });
        });
        await stored(page);
        const [[seller, orders]] = sql(`SELECT user_id, COUNT(*) FROM sale_order
            WHERE ${SALE}1 AND user_id IS NOT NULL GROUP BY 1 ORDER BY 2 LIMIT 1`);
        const reader = await e2e.user("admin");
        await e2e.openDashboard(reader, copy);
        same("the text", (await e2e.table(reader, "A45", 1, 1))[0][0], "edited by hand");
        await e2e.period(reader, undefined);
        await reader.evaluate((who) => {
            window.sheet.dispatch("SET_GLOBAL_FILTER_VALUE", {id: "e2e", value: {operator: "in", ids: [who]}});
        }, Number(seller));
        await reader.waitForTimeout(400);
        await e2e.settle(reader);
        close("orders of the seller", (await e2e.figures(reader)).Orders, orders);
        await page.rpc("spreadsheet.dashboard", "unlink", [[copy]]);
    },
};

e2e.run(TESTS, async () => {
    e2e.prepare();
    Object.assign(id, e2e.ids());
});
