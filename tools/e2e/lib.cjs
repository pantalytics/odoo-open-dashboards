// What the end-to-end scripts share: a browser signed in to a running Odoo, the
// figures a dashboard shows, SQL next to it, and pass/fail lines.
//
//   ODOO_URL     http://127.0.0.1:8069
//   ODOO_PSQL    a command that reads SQL on stdin and prints bare rows, for
//                example: docker exec -i db psql -U odoo mydb -At
//   ODOO_SHELL   a command that runs Python on stdin in an Odoo shell
//   SHOTS        a folder for screenshots (none without it)
const {execSync} = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const {chromium} = require("playwright");

const URL_ = process.env.ODOO_URL || "http://127.0.0.1:8069";
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
let browser = null;

function sql(query) {
    const out = execSync(process.env.ODOO_PSQL, {input: `\\set ON_ERROR_STOP on\n${query};`}).toString().trim();
    return out ? out.split("\n").map((line) => line.split("|")) : [];
}

function shell(code) {
    const options = {input: code, maxBuffer: 1 << 26, stdio: ["pipe", "pipe", "pipe"]};
    try {
        return execSync(process.env.ODOO_SHELL, options).toString();
    } catch (error) {
        throw new Error(`${error.stdout}\n${error.stderr}`.slice(-3000));
    }
}

/** A folder for files, gone when the script ends. */
function folder() {
    const made = fs.mkdtempSync(path.join(os.tmpdir(), "e2e-dashboards-"));
    process.on("exit", () => fs.rmSync(made, {recursive: true, force: true}));
    return made;
}

/** The records every script reads: random, the same at every run (data.py, and
 * data_apps.py for the other apps that are there). */
function prepare() {
    for (const [file, ready] of [
        ["data.py", "E2E-DATA-READY"],
        ["data_apps.py", "E2E-APPS-READY"],
    ]) {
        const out = shell(fs.readFileSync(path.join(__dirname, file)).toString());
        if (!out.includes(ready)) {
            throw new Error(`No test data:\n${out.slice(-3000)}`);
        }
    }
}

/** The two companies and the Management dashboards. */
function ids() {
    const found = {};
    for (const [name, value] of sql(
        `SELECT name, id FROM res_company WHERE name LIKE 'E2E%'`
    )) {
        found[name === "E2E Dollar" ? "dollar" : "euro"] = Number(value);
    }
    for (const [name, value] of sql(
        `SELECT name, res_id FROM ir_model_data WHERE module = 'pan_dashboards'
            AND name LIKE 'dashboard\\_%' AND model = 'spreadsheet.dashboard'`
    )) {
        found[name.replace("dashboard_", "")] = Number(value);
    }
    return found;
}

async function user(login, options = {}) {
    browser ||= await chromium.launch();
    const context = await browser.newContext({
        viewport: {width: 1440, height: 1000},
        acceptDownloads: true,
        ...options,
    });
    const page = await context.newPage();
    page.errors = [];
    page.on("pageerror", (error) => page.errors.push(error.message));
    page.on("response", async (answer) => {
        const type = answer.headers()["content-type"] || "";
        if (answer.status() >= 500) {
            page.errors.push(`${answer.status()} ${answer.url()}`);
        } else if (answer.request().method() === "POST" && /json/.test(type)) {
            const {error} = await answer.json().catch(() => ({}));
            if (error) {
                page.errors.push(error.data?.message || error.message);
            }
        }
    });
    if (options.companies) {
        await context.addCookies([
            {name: "cids", value: options.companies.join("-"), url: URL_},
        ]);
    }
    if (login) {
        await page.goto(`${URL_}/web/login`);
        await page.fill("input[name=login]", login);
        await page.fill("input[name=password]", login);
        await page.click("button[type=submit]");
        await page.waitForSelector(".o_web_client, .o_portal", {timeout: 60000});
        await page.waitForFunction(() => odoo.__WOWL_DEBUG__?.root, null, {timeout: 60000});
    }
    page.rpc = (model, method, args = [], kwargs = {}) =>
        page.evaluate(
            async ([m, f, a, k]) => {
                const answer = await fetch(`/web/dataset/call_kw/${m}/${f}`, {
                    method: "POST",
                    headers: {"Content-Type": "application/json"},
                    body: JSON.stringify({
                        jsonrpc: "2.0",
                        method: "call",
                        params: {model: m, method: f, args: a, kwargs: k},
                    }),
                });
                const {result, error} = await answer.json();
                if (error) {
                    throw new Error(error.data?.message || error.message);
                }
                return result;
            },
            [model, method, args, kwargs]
        );
    return page;
}

/** Finds an object by the name of the property that holds it, in the tree of
 * components: the spreadsheet of an editor, or the one of an open dashboard. */
async function grab(page) {
    await page.waitForFunction(
        () => {
            const find = (node) => {
                const {component} = node;
                const model =
                    component.spreadsheet_model ||
                    component.loader?.getActiveDashboard?.()?.model;
                return model || Object.values(node.children).map(find).find(Boolean);
            };
            const root = odoo.__WOWL_DEBUG__?.root;
            window.sheet = root && find(root.__owl__);
            return Boolean(window.sheet);
        },
        null,
        {timeout: 60000}
    );
}

/** Waits until no cell of the spreadsheet is loading any more. */
async function settle(page) {
    await page.waitForFunction(
        () => {
            const {getters} = window.sheet;
            let busy = false;
            for (const sheetId of getters.getSheetIds()) {
                for (const cell of getters.getEvaluatedCells(sheetId)) {
                    busy ||= /^Loading/.test(String(cell.message || cell.value));
                }
            }
            window.quiet = busy ? 0 : (window.quiet || 0) + 1;
            return window.quiet > 4;
        },
        null,
        {timeout: 60000, polling: 200}
    );
}

async function openDashboard(page, id) {
    await page.goto(`${URL_}/odoo/dashboards?dashboard_id=${id}`);
    await grab(page);
    await settle(page);
}

async function editSheet(page, id, model = "spreadsheet.spreadsheet") {
    await page.evaluate(
        async ([sheet, m]) => {
            const {action} = odoo.__WOWL_DEBUG__.root.env.services;
            await action.doAction({
                type: "ir.actions.client",
                tag: "action_spreadsheet_oca",
                name: "E2E",
                params: {spreadsheet_id: sheet, model: m},
            });
        },
        [id, model]
    );
    await page.waitForSelector(".o-grid", {timeout: 60000});
    await grab(page);
    await settle(page);
    await page.waitForTimeout(500);
}

/** The value (or the shown text) of one cell, by sheet name. */
const cell = (page, sheetName, xc, shown = false) =>
    page.evaluate(
        ([name, ref, text]) => {
            const {getters} = window.sheet;
            const sheetId = getters.getSheetIdByName(name);
            const col = ref.charCodeAt(0) - 65;
            const row = Number(ref.slice(1)) - 1;
            const found = getters.getEvaluatedCell({sheetId, col, row});
            return text ? found.formattedValue : found.value;
        },
        [sheetName, xc, shown]
    );

/** The figures on the Data sheet of a Management dashboard: {label: value}. */
const figures = (page) =>
    page.evaluate(() => {
        const {getters} = window.sheet;
        const sheetId = getters.getSheetIds()[1];
        const read = (col, row) => getters.getEvaluatedCell({sheetId, col, row}).value;
        const found = {};
        for (let row = 1; read(0, row); row++) {
            found[read(0, row)] = read(1, row);
        }
        return found;
    });

/** The rows of a table on the first sheet: from a cell down to the first empty. */
const table = (page, xc, width, height = 40) =>
    page.evaluate(
        ([ref, w, h]) => {
            const {getters} = window.sheet;
            const [sheetId] = getters.getSheetIds();
            const left = ref.charCodeAt(0) - 65;
            const top = Number(ref.slice(1)) - 1;
            const rows = [];
            for (let row = top; row < top + h; row++) {
                const values = [];
                for (let col = left; col < left + w; col++) {
                    values.push(getters.getEvaluatedCell({sheetId, col, row}).value);
                }
                if (values.every((v) => v === null || v === "")) {
                    break;
                }
                rows.push(values);
            }
            return rows;
        },
        [xc, width, height]
    );

/** The points of a chart: {label: value}, of a chart with more than one series
 * {label, series: value}. */
const chart = (page, title) =>
    page.evaluate((name) => {
        const {getters} = window.sheet;
        for (const sheetId of getters.getSheetIds()) {
            for (const figure of getters.getFigures(sheetId)) {
                const chartId = getters.getChartIds(sheetId).find((id) => {
                    const {title: t} = getters.getChartDefinition(id);
                    return t.text === name;
                });
                if (chartId && figure) {
                    const {data} = getters.getChartRuntime(chartId).chartJsConfig;
                    const many = data.datasets.length > 1;
                    return Object.fromEntries(
                        data.datasets.flatMap((set) =>
                            data.labels.map((label, i) => [
                                many ? `${label}, ${set.label}` : label,
                                set.data[i],
                            ])
                        )
                    );
                }
            }
        }
        return null;
    }, title);

/** Sets the Period filter of the open dashboard. */
async function period(page, value) {
    await page.evaluate((v) => {
        const [filter] = window.sheet.getters.getGlobalFilters();
        window.sheet.dispatch("SET_GLOBAL_FILTER_VALUE", {id: filter.id, value: v});
    }, value);
    await page.waitForTimeout(300);
    await settle(page);
}

const errorsIn = (page) =>
    page.evaluate(() => {
        const {getters} = window.sheet;
        const found = [];
        for (const sheetId of getters.getSheetIds()) {
            for (const position of getters.getEvaluatedCellsPositions(sheetId)) {
                const value = getters.getEvaluatedCell(position);
                if (value.type === "error") {
                    const {col, row} = position;
                    found.push(`${col},${row}: ${value.value} ${value.message || ""}`);
                }
            }
        }
        return found;
    });

function same(what, found, wanted) {
    if (JSON.stringify(found) !== JSON.stringify(wanted)) {
        throw new Error(
            `${what}\n      found  ${JSON.stringify(found)}\n      wanted ${JSON.stringify(wanted)}`
        );
    }
}

function close(what, found, wanted, margin = 0.011) {
    if (!(Math.abs(Number(found || 0) - Number(wanted || 0)) <= margin)) {
        throw new Error(`${what}: the screen says ${found}, SQL says ${wanted}`);
    }
}

async function until(what, check, ms = 20000) {
    const end = Date.now() + ms;
    let last = null;
    while (Date.now() < end) {
        last = await check();
        if (last === true) {
            return;
        }
        await sleep(150);
    }
    throw new Error(`${what}: ${JSON.stringify(last)}`);
}

const shot = async (page, name) =>
    process.env.SHOTS && page.screenshot({path: `${process.env.SHOTS}/${name}.png`});

/** Runs the scenarios (those named on the command line, or all), prints a line
 * for each and ends with 1 when one failed. */
async function run(tests, setup) {
    const only = process.argv.slice(2);
    let failed = 0;
    if (setup) {
        await setup();
    }
    for (const [name, test] of Object.entries(tests)) {
        if (only.length && !only.some((word) => name.includes(word))) {
            continue;
        }
        const start = Date.now();
        try {
            await test();
            console.log(`ok    ${name} (${Math.round((Date.now() - start) / 1000)} s)`);
        } catch (error) {
            failed++;
            console.log(`FAIL  ${name}\n      ${error.message}`);
        }
        for (const context of browser?.contexts() || []) {
            await context.close();
        }
    }
    await browser?.close();
    console.log(`${failed} failed`);
    process.exit(failed ? 1 : 0);
}

module.exports = {
    URL_, cell, chart, close, editSheet, errorsIn, figures, folder, grab, ids, openDashboard,
    period, prepare, run, same, settle, shell, shot, sleep, sql, table, until, user,
};
