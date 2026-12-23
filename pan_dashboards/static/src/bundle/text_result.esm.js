// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
//
// A shared copy and an xlsx hold the result of a pivot or a list instead of its
// formula. A result that is a text is written as it is, and is then read as what it
// looks like: the reference 00123 as the number 123, the name "=1+1 Trading" as a
// formula. Here such a text is written as a formula that gives that text.
import {constants, helpers, registries} from "@odoo/o-spreadsheet";
import {OdooCoreViewPlugin} from "@spreadsheet/plugins";
import {SpreadsheetDashboardAction} from "@spreadsheet_dashboard/bundle/dashboard_action/dashboard_action";
import {patch} from "@web/core/utils/patch";

const {isDateTime, isNumber, toCartesian, toXC} = helpers;
const {DEFAULT_LOCALE} = constants;

const isDate = (text, locales) => locales.some((locale) => isDateTime(text, locale));

/** Whether the engine reads this text as something else, in one of the notations a
 * spreadsheet may be opened with. */
function isReadAsSomethingElse(text, locales) {
    return (
        /^\s*=|^\s*(true|false)\s*$/i.test(text) ||
        (!text.includes("\n") && (isNumber(text, DEFAULT_LOCALE) || isDate(text, locales)))
    );
}

/** A formula that gives the text. A quote and a backslash go in by number, since
 * Excel writes them another way, and Excel takes 255 characters between quotes. A
 * date or a time goes in by the character: in an xlsx the engine writes one between
 * quotes another way. */
function asFormula(text, locales) {
    const parts = text.match(/["\\]|[^"\\]{1,200}/gsu).flatMap((part) => {
        if (part === '"' || part === "\\") {
            return `CHAR(${part.charCodeAt(0)})`;
        }
        const pieces = isDate(part, locales) ? [...part] : [part];
        return pieces.map((piece) => `"${piece}"`);
    });
    return `=${parts.join("&")}`;
}

/** The cells with a text on the sheet of filters Odoo adds to an export. */
function filterTexts(getters) {
    const cells = [];
    let row = 1;
    for (const {label} of getters.getGlobalFilters()) {
        cells.push(toXC(0, row));
        const columns = getters.getFilterDisplayValue(label);
        columns.forEach((values, col) =>
            values.forEach(({value}, i) => {
                if (typeof value === "string") {
                    cells.push(toXC(col + 1, row + i));
                }
            })
        );
        row += columns[0].length;
    }
    return cells;
}

/** Rewrites the cells of an export that hold a text as the result. */
function keepTexts(getters, sheets) {
    const locales = [DEFAULT_LOCALE, getters.getLocale()];
    const known = new Set(getters.getSheetIds());
    const isText = (sheet, xc, content) => {
        const position = {sheetId: sheet.id, ...toCartesian(xc)};
        const cell = getters.getCell(position);
        const isTyped = cell && !cell.isFormula && cell.content;
        return !isTyped && getters.getEvaluatedCell(position).value === content;
    };
    for (const sheet of sheets) {
        const filters = known.has(sheet.id) ? null : new Set(filterTexts(getters));
        for (const [xc, content] of Object.entries(sheet.cells)) {
            if (
                typeof content === "string" &&
                isReadAsSomethingElse(content, locales) &&
                (filters ? filters.has(xc) : isText(sheet, xc, content))
            ) {
                sheet.cells[xc] = asFormula(content, locales);
                if (sheet.cellValues) {
                    sheet.cellValues[xc] = content;
                }
            }
        }
    }
}

class TextResultPlugin extends OdooCoreViewPlugin {
    static getters = [];
    exportForExcel(data) {
        for (const sheet of data.sheets) {
            // The sheet of filters has none: it holds no formulas until now.
            sheet.formulaSpillRanges ??= {};
        }
        keepTexts(this.getters, data.sheets);
    }
}
registries.coreViewsPluginRegistry.add("pan_text_result", TextResultPlugin);

patch(SpreadsheetDashboardAction.prototype, {
    shareSpreadsheet(data, excelExport) {
        keepTexts(this.loader.getActiveDashboard().model.getters, data.sheets);
        return super.shareSpreadsheet(data, excelExport);
    },
});
