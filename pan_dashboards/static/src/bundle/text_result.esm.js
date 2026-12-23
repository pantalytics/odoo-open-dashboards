// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
//
// A shared copy and an xlsx hold the result of a pivot or a list instead of its
// formula. A result that is a text is written as it is, and is then read as what it
// looks like: the reference 00123 as the number 123, the name "=1+1 Trading" as a
// formula. Here such a text is written as a formula that gives that text.
import {helpers, registries} from "@odoo/o-spreadsheet";
import {OdooCoreViewPlugin} from "@spreadsheet/plugins";
import {SpreadsheetDashboardAction} from "@spreadsheet_dashboard/bundle/dashboard_action/dashboard_action";
import {patch} from "@web/core/utils/patch";

const {toCartesian} = helpers;
const READ_AS_SOMETHING_ELSE = /^\s*=|^[^\p{L}]*\d[^\p{L}]*$|^\s*(true|false)\s*$/iu;

/** A formula that gives the text. A quote and a backslash go in by number, since
 * Excel writes them another way, and Excel takes 255 characters between quotes. */
function asFormula(text) {
    const parts = text.match(/["\\]|[^"\\]{1,200}/gsu).map((part) => {
        const isSpecial = part === '"' || part === "\\";
        return isSpecial ? `CHAR(${part.charCodeAt(0)})` : `"${part}"`;
    });
    return `=${parts.join("&")}`;
}

/** Rewrites the cells of an exported sheet that hold a text as the result. */
function keepTexts(getters, sheet) {
    for (const [xc, content] of Object.entries(sheet.cells)) {
        if (typeof content !== "string" || !READ_AS_SOMETHING_ELSE.test(content)) {
            continue;
        }
        const position = {sheetId: sheet.id, ...toCartesian(xc)};
        const cell = getters.getCell(position);
        const isTyped = cell && !cell.isFormula && cell.content;
        if (!isTyped && getters.getEvaluatedCell(position).value === content) {
            sheet.cells[xc] = asFormula(content);
        }
    }
}

class TextResultPlugin extends OdooCoreViewPlugin {
    static getters = [];
    exportForExcel(data) {
        data.sheets.forEach((sheet) => keepTexts(this.getters, sheet));
    }
}
registries.coreViewsPluginRegistry.add("pan_text_result", TextResultPlugin);

patch(SpreadsheetDashboardAction.prototype, {
    shareSpreadsheet(data, excelExport) {
        const {getters} = this.loader.getActiveDashboard().model;
        const known = new Set(getters.getSheetIds());
        data.sheets
            .filter((sheet) => known.has(sheet.id))
            .forEach((sheet) => keepTexts(getters, sheet));
        return super.shareSpreadsheet(data, excelExport);
    },
});
