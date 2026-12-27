// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
//
// A figure in a table opens the records it counts when somebody clicks it; one on a
// card does not, unless the card has a menu. Here a card opens the records of the
// pivot its figure comes from.
import "@spreadsheet/chart/odoo_menu/figure_component";
import {components, helpers} from "@odoo/o-spreadsheet";
import {
    SEE_RECORDS_PIVOT,
    SEE_RECORDS_PIVOT_VISIBLE,
} from "@spreadsheet/pivot/pivot_actions";
import {patch} from "@web/core/utils/patch";

const {toCartesian} = helpers;
const REFERENCE = /(?:(?:'([^']+)'|([\w.]+))!)?\$?([A-Z]{1,3})\$?(\d+)(?![\w(])/;
const PIVOT_CELL = /PIVOT\.VALUE\(/i;

/** The first cell with one figure of a pivot, from the cell of the card on: what is
 * shown is often a formula on a formula. A percentage opens what is divided. */
function pivotPosition(getters, sheetId, reference) {
    let next = reference;
    let sheet = sheetId;
    for (let step = 0; step < 6; step++) {
        const [, quoted, plain, col, row] = (next || "").match(REFERENCE) || [];
        if (!col) {
            return null;
        }
        sheet = quoted || plain ? getters.getSheetIdByName(quoted || plain) : sheet;
        if (!sheet) {
            return null;
        }
        const position = {sheetId: sheet, ...toCartesian(`${col}${row}`)};
        if (SEE_RECORDS_PIVOT_VISIBLE(position, getters)) {
            return position;
        }
        const content = getters.getCell(position)?.content || "";
        if (!content.startsWith("=") || PIVOT_CELL.test(content)) {
            return null;
        }
        // Not what is between quotes: the name of a field may look like a cell.
        next = content.replace(/"[^"]*"/g, '""');
    }
    return null;
}

patch(components.ScorecardChart.prototype, {
    get panPivotPosition() {
        const {getters} = this.env.model;
        const {keyValue} = getters.getChartDefinition(this.props.chartId);
        const sheetId = getters.getActiveSheetId();
        return this.env.isDashboard() && pivotPosition(getters, sheetId, keyValue);
    },
    get hasOdooMenu() {
        return super.hasOdooMenu || Boolean(this.panPivotPosition);
    },
    async navigateToOdooMenu(newWindow) {
        const position = !super.hasOdooMenu && this.panPivotPosition;
        if (position) {
            return SEE_RECORDS_PIVOT(position, this.env, newWindow);
        }
        return super.navigateToOdooMenu(newWindow);
    },
});
