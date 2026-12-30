// The dashboards while apps come and go. This uninstalls the helpdesk and puts it
// back without its tickets: run it last, or on a database to throw away.
//
//   ODOO_URL=... ODOO_PSQL=... ODOO_SHELL=... node tools/e2e/apps.cjs [name]
const e2e = require("./lib.cjs");
const {same, sql, until} = e2e;

const id = {};
const state = (key) =>
    sql(`SELECT is_published FROM spreadsheet_dashboard WHERE id = ${id[key]}`)[0]?.[0];

async function module(page, name, method) {
    const found = await page.rpc("ir.module.module", "search", [[["name", "=", name]]]);
    await page.rpc("ir.module.module", method, [found]).catch((error) => {
        // Odoo loads itself again; the answer may get lost.
        console.log(`      ${error.message.slice(0, 120)}`);
    });
    const wanted = method === "button_immediate_install" ? "installed" : "uninstalled";
    await until(`${name} is ${wanted}`, async () => {
        const [[now]] = sql(`SELECT state FROM ir_module_module WHERE name = '${name}'`);
        return now === wanted || now;
    }, 240000);
}

const TESTS = {
    async "a company without a single record: zeros, no errors"() {
        const page = await e2e.user("admin");
        const [[known]] = [...sql(`SELECT id FROM res_company WHERE name = 'E2E Empty'`), [null]];
        const [[admin]] = sql(`SELECT id FROM res_users WHERE login = 'admin'`);
        const company =
            Number(known) ||
            [].concat(await page.rpc("res.company", "create", [[{name: "E2E Empty"}]]))[0];
        await page.rpc("res.users", "write", [[Number(admin)], {company_ids: [[4, company]]}]);
        const other = await e2e.user("admin", {companies: [company]});
        for (const key of ["sales", "receivables", "crm"]) {
            await e2e.openDashboard(other, id[key]);
            same(`${key}: errors`, await e2e.errorsIn(other), []);
            const numbers = Object.values(await e2e.figures(other)).filter((v) => v);
            same(`${key}: figures`, numbers, []);
        }
        await e2e.shot(other, "empty-company");
        same("no errors", other.errors, []);
    },
    async "an administrator deletes a dashboard and brings it back"() {
        const page = await e2e.user("admin");
        await page.rpc("spreadsheet.dashboard", "unlink", [[id.crm]]);
        await page.goto(`${e2e.URL_}/odoo/dashboards?dashboard_id=${id.crm}`);
        await page.waitForTimeout(2500);
        await e2e.shot(page, "dashboard-deleted");
        const {made} = await page.rpc("spreadsheet.dashboard", "pan_refresh_dashboards");
        same("made", made, ["Pipeline"]);
        same("again: nothing to make", (await page.rpc("spreadsheet.dashboard", "pan_refresh_dashboards")).made, []);
        Object.assign(id, e2e.ids());
        await e2e.openDashboard(page, id.crm);
        same("no cell has an error", await e2e.errorsIn(page), []);
    },
    async "the helpdesk is uninstalled under its dashboard, and comes back"() {
        const page = await e2e.user("admin");
        await e2e.openDashboard(page, id.helpdesk);
        const helper = await e2e.user("admin");
        await module(helper, "helpdesk_mgmt_sla", "button_immediate_uninstall");
        await module(helper, "helpdesk_mgmt", "button_immediate_uninstall");
        same("unpublished", state("helpdesk"), "f");
        await page.goto(`${e2e.URL_}/odoo/dashboards`);
        await e2e.grab(page);
        await e2e.settle(page);
        const names = await page.locator(".o_spreadsheet_dashboard_search_panel").innerText();
        same("not in the list", /Helpdesk/.test(names), false);
        same("the others are", /Sales[\s\S]*Pipeline/.test(names), true);
        same("no cell has an error", await e2e.errorsIn(page), []);
        await e2e.openDashboard(page, id.sales);
        same("sales still works", await e2e.errorsIn(page), []);
        const again = await e2e.user("admin");
        await module(again, "helpdesk_mgmt_sla", "button_immediate_install");
        await until("published", async () => state("helpdesk") === "t" || state("helpdesk"));
        const last = await e2e.user("admin");
        await e2e.openDashboard(last, id.helpdesk);
        same("no cell has an error after that", await e2e.errorsIn(last), []);
        await e2e.shot(last, "helpdesk-back");
        same("no errors", last.errors, []);
    },
    async "Dashboards Pro itself is uninstalled and installed again"() {
        const page = await e2e.user("admin");
        const count = () => {
            const [[found]] = sql(`SELECT COUNT(*) FROM ir_model_data
                WHERE module = 'pan_dashboards' AND model = 'spreadsheet.dashboard'`);
            return Number(found);
        };
        const before = count();
        await module(page, "pan_dashboards", "button_immediate_uninstall");
        same("none left", count(), 0);
        await module(await e2e.user("admin"), "pan_dashboards", "button_immediate_install");
        same("made again", count(), before);
        Object.assign(id, e2e.ids());
        const last = await e2e.user("admin");
        for (const key of ["sales", "receivables", "crm", "helpdesk"]) {
            await e2e.openDashboard(last, id[key]);
            same(`${key}: errors`, await e2e.errorsIn(last), []);
        }
        same("no errors", last.errors, []);
    },
};

e2e.run(TESTS, async () => {
    e2e.prepare();
    Object.assign(id, e2e.ids());
});
