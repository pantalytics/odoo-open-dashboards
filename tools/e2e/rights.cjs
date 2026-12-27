// Who sees what: a dashboard, its figures, a shared copy, the changes of a
// spreadsheet and the models behind it, as people without the rights.
//
//   ODOO_URL=... ODOO_PSQL=... ODOO_SHELL=... node tools/e2e/rights.cjs [name]
const e2e = require("./lib.cjs");
const {close, same, sql} = e2e;

const id = {};
const status = (page, url) =>
    page.evaluate(async (u) => (await fetch(u)).status, url);
const refused = async (what, call) => {
    let answer = null;
    try {
        answer = await call();
    } catch (error) {
        return error.message;
    }
    throw new Error(`${what}: not refused, got ${JSON.stringify(answer).slice(0, 200)}`);
};

/** Shares the open dashboard with the button, as people do. Returns the link. */
async function share(page, label = "Share") {
    const [made] = await Promise.all([
        page.waitForResponse((r) => r.url().includes("action_get_share_url")),
        page.locator(".o_control_panel button", {hasText: label}).click(),
    ]);
    // web.base.url may name another address of the same Odoo.
    return (await made.json()).result.replace(/^https?:\/\/[^/]+/, e2e.URL_);
}

/** Lets a group in to some dashboards while `call` runs. */
async function letIn(module, group, keys, call) {
    const [[who]] = sql(`SELECT res_id FROM ir_model_data
        WHERE module = '${module}' AND name = '${group}'`);
    const added = sql(`INSERT INTO res_groups_spreadsheet_dashboard_rel
            (spreadsheet_dashboard_id, res_groups_id)
        SELECT d, ${who} FROM unnest(ARRAY[${keys.map((key) => id[key])}]) d
        ON CONFLICT DO NOTHING RETURNING spreadsheet_dashboard_id`)
        .map(([found]) => found)
        .filter((found) => /^\d+$/.test(found));
    try {
        await call();
    } finally {
        if (added.length) {
            sql(`DELETE FROM res_groups_spreadsheet_dashboard_rel
                WHERE res_groups_id = ${who} AND spreadsheet_dashboard_id IN (${added})`);
        }
    }
}

const TESTS = {
    async "an employee has no Management dashboards"() {
        const page = await e2e.user("e2e_plain");
        const keys = Object.keys(id).filter((key) => !["dollar", "euro"].includes(key));
        same("every dashboard", keys.length, 11);
        const found = await page.rpc("spreadsheet.dashboard", "search_read", [
            [["id", "in", keys.map((key) => id[key])]],
            ["name"],
        ]);
        same("dashboards", found, []);
        for (const key of keys) {
            const code = await status(page, `/spreadsheet/dashboard/data/${id[key]}`);
            same(`the data of ${key}`, code === 403 || code === 404, true);
        }
        for (const model of [
            "pan.dashboards.receivable",
            "pan.dashboards.dso",
            "pan.dashboards.payable",
            "pan.dashboards.profit",
            "pan.dashboards.recurring",
        ]) {
            await refused(model, () => page.rpc(model, "search_read", [[], []]));
            await refused(model, () =>
                page.rpc(model, "formatted_read_group", [[], [], ["__count"]])
            );
        }
    },
    async "a dashboard given to an employee shows no figure they may not read"() {
        const closed = ["sales", "receivables", "finance", "contracts", "rental", "manufacturing"];
        await letIn("base", "group_user", closed, async () => {
            const page = await e2e.user("e2e_plain", {companies: [id.dollar, id.euro]});
            for (const key of closed) {
                await e2e.openDashboard(page, id[key]);
                const numbers = Object.entries(await e2e.figures(page)).filter(
                    ([, value]) => typeof value === "number"
                );
                same(`figures of ${key}`, numbers, []);
                await e2e.shot(page, `rights-${key}`);
            }
        });
    },
    async "a seller sees the totals of their own orders only"() {
        await letIn("sales_team", "group_sale_salesman", ["sales", "receivables"], async () => {
            const page = await e2e.user("e2e_seller", {companies: [id.dollar]});
            await e2e.openDashboard(page, id.sales);
            await e2e.period(page, undefined);
            const found = await e2e.figures(page);
            const count = (states) =>
                sql(`SELECT COUNT(*) FROM sale_order WHERE state IN (${states})
                    AND company_id = ${id.dollar}
                    AND user_id = (SELECT id FROM res_users WHERE login = 'e2e_seller')`)[0][0];
            close("orders", found.Orders, count("'sale'"));
            close("quotations", found["Open quotations (count)"], count("'draft', 'sent'"));
            // No receivables: an error, and not an empty bank beside it.
            await e2e.openDashboard(page, id.receivables);
            const numbers = Object.entries(await e2e.figures(page)).filter(
                ([, value]) => typeof value === "number"
            );
            same("no figure of the receivables", numbers, []);
        });
    },
    async "a company that is off is not in the figures"() {
        const page = await e2e.user("e2e_boss", {companies: [id.euro]});
        const found = await page.rpc(
            "pan.dashboards.receivable",
            "formatted_read_group",
            [[], ["company_id"], ["__count"]],
            {context: {allowed_company_ids: [id.euro]}}
        );
        same("companies", found.map((g) => g.company_id[0]), [id.euro]);
    },
    async "a shared copy: open with the link, not without, gone when revoked"() {
        const boss = await e2e.user("e2e_boss", {companies: [id.dollar]});
        await e2e.openDashboard(boss, id.sales);
        const {Orders: orders} = await e2e.figures(boss);
        const link = await share(boss);
        const [, shareId, token] = link.match(/share\/(\d+)\/(.+)$/);
        // Anybody with the link, not signed in: the figures of that moment.
        const visitor = await e2e.user(null);
        await visitor.goto(link);
        await visitor.waitForSelector(".o-spreadsheet, .o-figure", {timeout: 60000});
        await visitor.waitForTimeout(1500);
        await e2e.shot(visitor, "shared");
        const text = await (await visitor.request.get(`${e2e.URL_}/dashboard/data/${shareId}/${token}`)).text();
        same("the copy has the figure", text.includes(String(orders)), true);
        same("no pivot or list is left in it", /PIVOT\.VALUE|ODOO\.LIST/.test(text), false);
        same("no domain or model is left in it", /"domain"|resModel|account_type/.test(text), false);
        const wrong = await visitor.request.get(`${e2e.URL_}/dashboard/data/${shareId}/wrong`);
        same("another token", wrong.status(), 403);
        // Another user does not find the copy.
        const plain = await e2e.user("e2e_plain");
        const seen = await plain.rpc("spreadsheet.dashboard.share", "search_count", [
            [["id", "=", Number(shareId)]],
        ]);
        same("shares of others", seen, 0);
        await boss.rpc("spreadsheet.dashboard.share", "action_unshare", [[Number(shareId)]]);
        const after = await visitor.request.get(`${e2e.URL_}/dashboard/data/${shareId}/${token}`);
        same("after revoking", after.status(), 404);
    },
    async "who manages dashboards finds the shared copies they made, the administrator all"() {
        const model = "spreadsheet.dashboard.share";
        const made = {};
        const keeper = await e2e.user("e2e_keeper", {companies: [id.dollar]});
        const boss = await e2e.user("e2e_boss", {companies: [id.dollar]});
        for (const [who, page] of [["keeper", keeper], ["boss", boss]]) {
            await e2e.openDashboard(page, id.sales);
            made[who] = Number((await share(page)).match(/share\/(\d+)/)[1]);
        }
        const both = Object.values(made);
        const find = async (page) => {
            const found = await page.rpc(model, "search_read", [[["id", "in", both]], ["name"]]);
            const listed = await page.rpc(model, "action_get_dashboard_shares", [id.sales]);
            const ids = (rows) => rows.map((row) => row.id).filter((i) => both.includes(i)).sort((a, b) => a - b);
            same("listed as found", ids(listed), ids(found));
            return ids(found);
        };
        const admin = await e2e.user("admin");
        same("found", await find(keeper), [made.keeper]);
        same("found by the administrator", await find(admin), both);
        for (const [method, args] of [
            ["read", [["access_token", "full_url"]]],
            ["write", [{name: "x"}]],
            ["unlink", []],
            ["action_unshare", []],
        ]) {
            await refused(method, () => keeper.rpc(model, method, [[made.boss], ...args]));
        }
        const left = () =>
            sql(`SELECT id FROM spreadsheet_dashboard_share WHERE id IN (${both})`).map(([i]) => Number(i));
        await keeper.rpc(model, "action_unshare", [[made.keeper]]);
        same("left", left(), [made.boss]);
        await admin.rpc(model, "action_unshare", [[made.boss]]);
        same("left after the administrator", left(), []);
    },
    async "a shared copy stops when who shared it may no longer see the dashboard"() {
        const seller = await e2e.user("e2e_dutch", {companies: [id.dollar]});
        await e2e.openDashboard(seller, id.helpdesk);
        const link = (await share(seller, "Delen")).replace("/share/", "/data/");
        const visitor = await e2e.user(null);
        same("before", (await visitor.request.get(link)).status(), 200);
        const admin = await e2e.user("admin");
        const [[who]] = sql(`SELECT id FROM res_users WHERE login = 'e2e_dutch'`);
        const [[group]] = sql(`SELECT res_id FROM ir_model_data
            WHERE module = 'helpdesk_mgmt' AND name = 'group_helpdesk_manager'`);
        const set = (command) =>
            admin.rpc("res.users", "write", [
                [Number(who)],
                {group_ids: [[command, Number(group)]]},
            ]);
        await set(3);
        try {
            same("after", (await visitor.request.get(link)).status(), 403);
        } finally {
            await set(4);
        }
    },
    async "a spreadsheet that is not shared: no content, no changes, no messages"() {
        const boss = await e2e.user("e2e_boss");
        const [sheet] = await boss.rpc("spreadsheet.spreadsheet", "create", [[{name: "E2E secret"}]]);
        const plain = await e2e.user("e2e_plain");
        same("found", await plain.rpc("spreadsheet.spreadsheet", "search_count", [[["id", "=", sheet]]]), 0);
        const message = {type: "CLIENT_MOVED", version: 1, client: {id: "x", name: "x"}};
        for (const [method, args] of [
            ["get_spreadsheet_data", []],
            ["pan_changes_since", ["START_REVISION"]],
            ["send_spreadsheet_message", [message]],
            ["write", [{name: "mine"}]],
            ["copy", []],
            ["unlink", []],
        ]) {
            await refused(method, () => plain.rpc("spreadsheet.spreadsheet", method, [[sheet], ...args]));
        }
        same("revisions", await plain.rpc("spreadsheet.oca.revision", "search_count", [[]]), 0);
    },
    async "a reader opens a spreadsheet and changes nothing"() {
        const boss = await e2e.user("e2e_boss");
        const [[reader]] = sql(`SELECT id FROM res_users WHERE login = 'e2e_plain'`);
        const [sheet] = await boss.rpc("spreadsheet.spreadsheet", "create", [
            [{name: "E2E to read", reader_ids: [[6, 0, [Number(reader)]]]}],
        ]);
        const plain = await e2e.user("e2e_plain");
        await e2e.editSheet(plain, sheet);
        same("read only", await plain.evaluate(() => window.sheet.getters.isReadonly()), true);
        await refused("a change over the API", () =>
            plain.rpc("spreadsheet.spreadsheet", "send_spreadsheet_message", [
                [sheet],
                {type: "REMOTE_REVISION", version: 1, commands: [], serverRevisionId: "START_REVISION", nextRevisionId: "x"},
            ])
        );
        same("no errors", plain.errors.filter((e) => !/access|allowed|modify/i.test(e)), []);
    },
};

e2e.run(TESTS, async () => {
    e2e.prepare();
    Object.assign(id, e2e.ids());
});
