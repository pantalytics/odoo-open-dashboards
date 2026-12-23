// What happens to typed changes when the connection or the server fails, in
// Chromium against a running Odoo with pan_dashboards. Each editor has its own
// small proxy, which is the network that fails.
//
//   ODOO_URL=http://127.0.0.1:8069 ODOO_RESTART="docker restart odoo" \
//     node tools/browser_test.cjs [name of a test ...]
//
// Needs Playwright, and a database with the administrator admin / admin. It
// makes the users pan_ann and pan_bob and spreadsheets named "Browser test".
const http = require("http");
const net = require("net");
const {exec} = require("child_process");
const {chromium} = require("playwright");

const ODOO = new URL(process.env.ODOO_URL || "http://127.0.0.1:8069");
const SEND = "/send_spreadsheet_message";
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** A connection that can fail: `net.fail(body)` names what goes wrong with a
 * change: "drop" (never reaches Odoo), "silence" (that, and nobody says so) or
 * "answer" (stored, no answer). */
function network() {
    const sockets = new Set();
    const self = {bus: true, up: true, fail: () => false, changes: 0};
    const server = http.createServer((req, res) => {
        const chunks = [];
        req.on("data", (chunk) => chunks.push(chunk));
        req.on("end", () => {
            const body = Buffer.concat(chunks);
            const change = req.url.endsWith(SEND) && !/"CLIENT_/.test(body);
            self.changes += change;
            const wrong = change && self.fail(body.toString());
            if (wrong === "silence") {
                return;
            }
            if (!self.up || wrong === "drop") {
                return req.socket.destroy();
            }
            const options = {method: req.method, path: req.url, headers: req.headers};
            const up = http.request(ODOO, options, (answer) => {
                if (wrong === "answer") {
                    answer.resume();
                    return answer.on("end", () => req.socket.destroy());
                }
                res.writeHead(answer.statusCode, answer.headers);
                answer.pipe(res);
            });
            up.on("error", () => req.socket.destroy());
            up.end(body);
        });
    });
    server.on("upgrade", (req, socket) => {
        if (!self.bus || !self.up) {
            return socket.destroy();
        }
        const up = net.connect(ODOO.port || 80, ODOO.hostname, () => {
            const headers = Object.entries(req.headers).map(([k, v]) => `${k}: ${v}`);
            up.write(`GET ${req.url} HTTP/1.1\r\n${headers.join("\r\n")}\r\n\r\n`);
            up.pipe(socket).pipe(up);
        });
        for (const [one, other] of [
            [up, socket],
            [socket, up],
        ]) {
            one.on("error", () => other.destroy());
            one.on("close", () => other.destroy());
        }
        sockets.add(socket);
    });
    self.cut = (bus, up = true) => {
        Object.assign(self, {bus, up});
        for (const socket of bus && up ? [] : sockets) {
            socket.destroy();
        }
    };
    self.close = () => server.close();
    return new Promise((resolve) => {
        server.listen(0, "127.0.0.1", () => {
            self.url = `http://127.0.0.1:${server.address().port}`;
            resolve(self);
        });
    });
}

let browser = null;
const open = [];

async function user(login) {
    const net_ = await network();
    const context = await browser.newContext({viewport: {width: 1440, height: 900}});
    const page = await context.newPage();
    page.net = net_;
    page.errors = [];
    page.on("pageerror", (error) => page.errors.push(error.message));
    await page.goto(`${net_.url}/web/login`);
    await page.fill("input[name=login]", login);
    await page.fill("input[name=password]", login);
    await page.click("button[type=submit]");
    await page.waitForSelector(".o_navbar", {timeout: 60000});
    page.rpc = (model, method, args, kwargs = {}) =>
        page.evaluate(
            async ([m, f, a, k]) => {
                const {orm} = odoo.__WOWL_DEBUG__.root.env.services;
                try {
                    return await orm.call(m, f, a, k);
                } catch (error) {
                    throw new Error(error.data?.message || error.message);
                }
            },
            [model, method, args, kwargs]
        );
    open.push(page);
    return page;
}

/** Opens a spreadsheet from the list of the app, as people do. */
async function edit(login, id) {
    const page = await user(login);
    await page.evaluate(async (sheet) => {
        const {action} = odoo.__WOWL_DEBUG__.root.env.services;
        await action.doAction("spreadsheet_oca.spreadsheet_spreadsheet_act_window");
        const params = {spreadsheet_id: sheet, model: "spreadsheet.spreadsheet"};
        await action.doAction({
            type: "ir.actions.client",
            tag: "action_spreadsheet_oca",
            name: "Browser test",
            params,
        });
    }, id);
    await page.waitForSelector(".o-grid", {timeout: 60000});
    await page.evaluate(() => {
        const find = (node) => {
            const model = node.component.spreadsheet_model;
            return model || Object.values(node.children).map(find).find(Boolean);
        };
        window.sheet = find(odoo.__WOWL_DEBUG__.root.__owl__);
    });
    await page.waitForTimeout(1500);
    return page;
}

async function type(page, xc, text, enter = true) {
    const [col, row] = [xc.charCodeAt(0) - 65, Number(xc.slice(1)) - 1];
    await page.evaluate(([c, r]) => window.sheet.selection.selectCell(c, r), [col, row]);
    await page.waitForTimeout(120);
    await page.keyboard.type(text);
    if (enter) {
        await page.keyboard.press("Enter");
    }
}

const cells = (page) =>
    page.evaluate(() => {
        const {getters} = window.sheet;
        const sheetId = getters.getActiveSheetId();
        const found = [];
        for (let row = 0; row < 12; row++) {
            for (let col = 0; col < 5; col++) {
                const text = getters.getCellText({sheetId, col, row});
                if (text) {
                    found.push(`${"ABCDE"[col]}${row + 1}=${text}`);
                }
            }
        }
        return found.sort().join(" ");
    });

const undo = async (page) => {
    await page.keyboard.press("Control+z");
    await page.waitForTimeout(500);
};
const waiting = (page) =>
    page.evaluate(() => !window.sheet.getters.isFullySynchronized());
const messages = (page) => page.locator(".o_notification").allInnerTexts();
const grids = (page) => page.locator(".o-grid").count();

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

function same(what, found, wanted) {
    if (JSON.stringify(found) !== JSON.stringify(wanted)) {
        throw new Error(
            `${what}\n      found  ${JSON.stringify(found)}\n      wanted ${JSON.stringify(wanted)}`
        );
    }
}

const says = (page, words) =>
    until(`says "${words}"`, async () => {
        const found = await messages(page);
        return found.some((text) => text.includes(words)) || found;
    });
const silent = (page) =>
    until("no message is left", async () => {
        const found = (await messages(page)).filter((t) => !/again|online/i.test(t));
        return !found.length || found;
    });
const stored = (page) =>
    until("all is stored", async () => !(await waiting(page)) || (await messages(page)));

const BACK = ".o_back_button";
const LIST = ".o_kanban_view";
const leave = async (page) => {
    await page.locator(BACK).click();
    await page.waitForSelector(LIST);
};
const shot = (page, name) =>
    process.env.SHOTS && page.screenshot({path: `${process.env.SHOTS}/${name}.png`});
const LOST = "No connection to the server";
let admin = null;
let ann = 0;
let bob = 0;

async function prepare() {
    admin = await user("admin");
    const ids = [];
    for (const login of ["pan_ann", "pan_bob"]) {
        const [found] = await admin.rpc("res.users", "search", [[["login", "=", login]]]);
        const groups = [];
        for (const name of ["base.group_user", "spreadsheet_oca.group_user"]) {
            const [module, xmlid] = name.split(".");
            const [data] = await admin.rpc("ir.model.data", "search_read", [
                [
                    ["module", "=", module],
                    ["name", "=", xmlid],
                ],
                ["res_id"],
            ]);
            groups.push(data.res_id);
        }
        const vals = {name: login, login, password: login, group_ids: [[6, 0, groups]]};
        ids.push(found || (await admin.rpc("res.users", "create", [[vals]]))[0]);
    }
    [ann, bob] = ids;
}

async function sheet() {
    const vals = {name: "Browser test", owner_id: ann, contributor_ids: [[6, 0, [bob]]]};
    return (await admin.rpc("spreadsheet.spreadsheet", "create", [[vals]]))[0];
}

/** What somebody finds who opens it now. */
async function opened(id, login = "pan_bob") {
    const page = await edit(login, id);
    const found = await cells(page);
    await page.context().close();
    return found;
}

const TESTS = {
    async "a change that does not reach the server"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        await type(a, "A1", "one");
        await stored(a);
        let times = 0;
        a.net.fail = () => times++ < 2 && "drop";
        await type(a, "A2", "two");
        await says(a, LOST);
        await shot(a, "lost");
        await type(a, "A3", "three");
        await stored(a);
        await silent(a);
        same("the server has all", await opened(id), "A1=one A2=two A3=three");
        same("no error for the user", a.errors, []);
    },
    async "the answer is lost after storing"(bus = true) {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        await type(a, "A1", "one");
        await type(a, "A2", "two");
        await stored(a);
        a.net.cut(bus);
        let times = 0;
        a.net.fail = () => times++ < 1 && "answer";
        // Applied twice, this gives two empty rows.
        await a.evaluate(() => {
            const {getters} = window.sheet;
            const sheetId = getters.getActiveSheetId();
            const sheetName = getters.getSheetName(sheetId);
            const add = {dimension: "ROW", position: "before", base: 1, quantity: 1};
            window.sheet.dispatch("ADD_COLUMNS_ROWS", {...add, sheetId, sheetName});
        });
        await type(a, "A5", "five");
        await stored(a);
        const all = "A1=one A3=two A5=five";
        same("on the screen", await cells(a), all);
        same("the server has all, once", await opened(id), all);
        // The same for an undo.
        times = 0;
        await undo(a);
        await stored(a);
        await type(a, "B1", "after");
        await stored(a);
        const undone = "A1=one A3=two B1=after";
        same("undone on the screen", await cells(a), undone);
        same("undone on the server", await opened(id), undone);
    },
    async "the answer and the message of the bus are lost"() {
        await TESTS["the answer is lost after storing"](false);
    },
    async "the server restarts while somebody types"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        await type(a, "A1", "before");
        await stored(a);
        const restart = new Promise((resolve, reject) => {
            const command = process.env.ODOO_RESTART;
            exec(command, (e) => (e ? reject(e) : resolve()));
        });
        const all = ["A1=before"];
        for (let i = 1; i <= 9; i++) {
            await type(a, `B${i}`, `n${i}`);
            all.push(`B${i}=n${i}`);
            await sleep(400);
        }
        await restart;
        await until("stored", async () => !(await waiting(a)), 60000);
        await silent(a);
        same("on the screen", await cells(a), all.join(" "));
        same("the server has all", await opened(id), all.join(" "));
    },
    async "two editors at once"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        const b = await edit("pan_bob", id);
        let n = 0;
        a.net.fail = () => [false, false, "drop", false, "answer"][n++ % 5];
        const all = [];
        for (let i = 1; i <= 8; i++) {
            await Promise.all([type(a, `A${i}`, `a${i}`), type(b, `B${i}`, `b${i}`)]);
            all.push(`A${i}=a${i}`, `B${i}=b${i}`);
        }
        await until("both stored", async () => !(await waiting(a)) && !(await waiting(b)));
        const wanted = all.sort().join(" ");
        for (const page of [a, b]) {
            await until("same screen", async () => {
                const found = await cells(page);
                return found === wanted || found;
            });
        }
        await a.context().close();
        same("the server has all", await opened(id), wanted);
    },
    async "two editors at once, nothing fails"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        const b = await edit("pan_bob", id);
        for (let i = 1; i <= 6; i++) {
            await Promise.all([type(a, `A${i}`, `a${i}`), type(b, `B${i}`, `b${i}`)]);
        }
        await stored(a);
        await stored(b);
        await undo(b);
        await stored(b);
        await sleep(500);
        const found = await cells(a);
        same("same screens", found, await cells(b));
        same("undone", found.includes("B6"), false);
        same("no messages", [...(await messages(a)), ...(await messages(b))], []);
        await leave(a);
        await type(b, "C1", "alone");
        await stored(b);
        await leave(b);
        const data = await admin.rpc("spreadsheet.spreadsheet", "get_spreadsheet_data", [
            [id],
        ]);
        same("the last to leave wrote the content", data.revisions, []);
        same("the server has all", await opened(id), `${found} C1=alone`);
    },
    async "a colleague was there while the connection was away"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        await type(a, "A1", "one");
        await stored(a);
        a.net.cut(false, false);
        await type(a, "A2", "two");
        await says(a, LOST);
        const b = await edit("pan_bob", id);
        await type(b, "B1", "colleague");
        await stored(b);
        await leave(b);
        await b.context().close();
        a.net.cut(false, true);
        await stored(a);
        const all = "A1=one A2=two B1=colleague";
        same("on the screen", await cells(a), all);
        same("the server has all", await opened(id), all);
    },
    async "other content was put in while the connection was away"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        a.net.cut(false, false);
        await type(a, "A2", "two");
        await says(a, LOST);
        const raw = {version: 1, revisionId: "other", sheets: [{id: "s", name: "S"}]};
        await admin.rpc("spreadsheet.spreadsheet", "write", [
            [id],
            {spreadsheet_raw: raw},
        ]);
        a.net.cut(false, true);
        await says(a, "replaced");
        const before = a.net.changes;
        await sleep(7000);
        same("not sent again", a.net.changes, before);
        same("what was typed is still there", await cells(a), "A2=two");
    },
    async "leaving with changes that are not stored"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        await type(a, "A1", "one");
        await stored(a);
        a.net.fail = () => "drop";
        await type(a, "A2", "two");
        await says(a, LOST);
        const back = a.locator(BACK);
        await back.click();
        const dialog = a.locator(".modal", {hasText: "not stored"});
        await dialog.getByText("Stay", {exact: true}).click({timeout: 9000});
        await sleep(500);
        same("still there", [await grids(a), await cells(a)], [1, "A1=one A2=two"]);
        await back.click();
        await dialog.getByText("Leave without them").click({timeout: 9000});
        await a.waitForSelector(LIST);
        await silent(a);
        const before = a.net.changes;
        await sleep(4000);
        same("nothing is sent after leaving", a.net.changes, before);
        // Stay, and it is stored: then leaving is as always.
        const c = await edit("pan_ann", id);
        let times = 0;
        c.net.fail = () => times++ < 1 && "drop";
        await type(c, "A3", "three");
        await says(c, LOST);
        await leave(c);
        same("the server has it", await opened(id), "A1=one A3=three");
    },
    async "leaving while the server stays away"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        await type(a, "A1", "one");
        await stored(a);
        a.net.cut(false, false);
        await type(a, "A2", "two");
        await says(a, LOST);
        await a.locator(BACK).click();
        await a.getByText("Leave without them").waitFor({timeout: 9000});
        await shot(a, "leaving");
        await a.getByText("Leave without them").click();
        await sleep(4000);
        await shot(a, "left");
        // Odoo cannot show the list either: it is there, or the sheet still is.
        const [list, grid] = [await a.locator(LIST).count(), await grids(a)];
        same("something is there", list + grid, 1);
        // Closing the browser always works.
        a.on("dialog", (dialog) => dialog.accept());
        await a.close({runBeforeUnload: true});
        await sleep(1000);
        same("closed", a.isClosed(), true);
        console.log(`      after leaving: ${list ? "the list" : "the spreadsheet"}`);
    },
    async "the server never answers"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        let times = 0;
        a.net.fail = () => times++ < 1 && "silence";
        await type(a, "A1", "one");
        await a.locator(BACK).click();
        const dialog = a.locator(".modal", {hasText: "has not answered"});
        await dialog.getByText("Stay", {exact: true}).click({timeout: 9000});
        await says(a, LOST);
        await stored(a);
        same("the server has it", await opened(id), "A1=one");
    },
    async "closing the browser with changes that are not stored"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        const asked = [];
        a.on("dialog", async (dialog) => {
            asked.push(dialog.type());
            await dialog.dismiss();
        });
        await type(a, "A1", "one");
        await stored(a);
        a.net.fail = () => "drop";
        await type(a, "A2", "two");
        await says(a, LOST);
        await a.close({runBeforeUnload: true});
        await sleep(1000);
        same("the browser asks", asked, ["beforeunload"]);
        a.net.fail = () => false;
        await stored(a);
        await a.close({runBeforeUnload: true});
        await sleep(1000);
        same("not when all is stored", [asked.length, a.isClosed()], [1, true]);
    },
    async "signed out while typing"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        await type(a, "A1", "one");
        await stored(a);
        await a.context().clearCookies();
        await type(a, "A2", "two");
        await says(a, "signed out");
        const before = a.net.changes;
        await type(a, "A3", "three");
        await sleep(7000);
        same("not sent again and again", a.net.changes, before);
        same("no other dialog", await a.locator(".modal").count(), 0);
        const tab = await a.context().newPage();
        await tab.goto(`${a.net.url}/web/login`);
        await tab.fill("input[name=login]", "pan_ann");
        await tab.fill("input[name=password]", "pan_ann");
        await tab.click("button[type=submit]");
        await tab.waitForSelector(".o_navbar", {timeout: 60000});
        await a.getByRole("button", {name: "Try again"}).click();
        await stored(a);
        await silent(a);
        same("the server has all", await opened(id), "A1=one A2=two A3=three");
    },
    async "may no longer edit"() {
        const id = await sheet();
        const b = await edit("pan_bob", id);
        await type(b, "A1", "one");
        await stored(b);
        const gone = {contributor_ids: [[5]], reader_ids: [[6, 0, [bob]]]};
        await admin.rpc("spreadsheet.spreadsheet", "write", [[id], gone]);
        await type(b, "A2", "two");
        await says(b, "does not take your changes");
        const before = b.net.changes;
        await sleep(7000);
        same("not sent again and again", b.net.changes, before);
        await b.locator(BACK).click();
        await b.getByText("Leave without them").click({timeout: 9000});
        await b.waitForSelector(LIST);
    },
    async "undo after saving"() {
        const id = await sheet();
        const a = await edit("pan_ann", id);
        await type(a, "A1", "one");
        await type(a, "A2", "two");
        await a.locator(".o-topbar-menu", {hasText: "File"}).first().click();
        await a.locator(".o-menu-item", {hasText: /^\s*Save\s*$/}).first().click();
        await sleep(1000);
        await a.locator(".o-grid").first().click({position: {x: 400, y: 300}});
        await undo(a);
        await stored(a);
        same("undone", await cells(a), "A1=one");
        await a.keyboard.press("Control+y");
        await stored(a);
        await sleep(500);
        same("redone", await cells(a), "A1=one A2=two");
        same("on the server", await opened(id), "A1=one A2=two");
        same("no messages", await messages(a), []);
    },
    async "a sheet with an undo of a change that is gone"() {
        const id = await sheet();
        const [found] = await admin.rpc("spreadsheet.spreadsheet", "read", [
            [id],
            ["spreadsheet_raw"],
        ]);
        const sheetId = found.spreadsheet_raw.sheets[0].id;
        let at = "START_REVISION";
        const send = async (next, vals) => {
            const message = {version: 1, clientId: "x", ...vals};
            Object.assign(message, {serverRevisionId: at, nextRevisionId: next});
            const args = [[id], message];
            const model = "spreadsheet.spreadsheet";
            same(next, await admin.rpc(model, "send_spreadsheet_message", args), true);
            at = next;
        };
        const cell = (row, content) => ({
            type: "REMOTE_REVISION",
            commands: [{type: "UPDATE_CELL", sheetId, col: 0, row, content}],
        });
        const undone = (rev) => ({type: "REVISION_UNDONE", undoneRevisionId: rev});
        const redone = (rev) => ({type: "REVISION_REDONE", redoneRevisionId: rev});
        await send("r1", cell(0, "one"));
        await send("u1", undone("gone"));
        await send("r2", cell(1, "two"));
        await send("u2", undone("u1"));
        await send("u3", redone("gone"));
        await send("u4", undone("r2"));
        await send("u5", redone("r2"));
        await send("u6", undone("r1"));
        for (const login of ["pan_ann", "pan_bob"]) {
            same(login, await opened(id, login), "A2=two");
        }
        const a = await edit("pan_ann", id);
        await type(a, "A3", "three");
        await undo(a);
        await stored(a);
        await type(a, "A4", "four");
        await stored(a);
        same("goes on", await opened(id), "A2=two A4=four");
    },
};

(async () => {
    browser = await chromium.launch();
    await prepare();
    const names = process.argv.slice(2);
    let failed = 0;
    for (const [name, run] of Object.entries(TESTS)) {
        if (names.length && !names.includes(name)) {
            continue;
        }
        const start = Date.now();
        try {
            await run();
            console.log(`ok    ${name} (${Math.round((Date.now() - start) / 1000)} s)`);
        } catch (error) {
            failed++;
            console.log(`FAIL  ${name}\n      ${error.message.slice(0, 900)}`);
            if (process.env.SHOTS) {
                const page = open.at(-1);
                const path = `${process.env.SHOTS}/${name.replace(/\W+/g, "-")}.png`;
                await page.screenshot({path}).catch(() => null);
            }
        }
        while (open.length > 1) {
            const page = open.pop();
            await page.context().close();
            page.net.close();
        }
    }
    await browser.close();
    admin.net.close();
    console.log(`${failed} failed`);
    process.exit(failed ? 1 : 0);
})();
