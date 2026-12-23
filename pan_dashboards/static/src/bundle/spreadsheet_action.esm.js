// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {ActionSpreadsheetOca} from "@spreadsheet_oca/spreadsheet/bundle/spreadsheet_action.esm";
import {onMounted} from "@odoo/owl";
import {patch} from "@web/core/utils/patch";

// The address of an editor held the id of the record it was opened from: after a
// refresh that is another spreadsheet, when it was a dashboard or a list that was
// just put in a new spreadsheet. So the address says which one is open.
patch(ActionSpreadsheetOca.prototype, {
    setup() {
        const {params} = this.props.action;
        if (params?.spreadsheet_model) {
            params.model = params.spreadsheet_model;
        }
        super.setup();
        if (this.spreadsheetId) {
            this.props.updateActionState?.({
                spreadsheet_id: this.spreadsheetId,
                spreadsheet_model: this.model,
            });
        }
        // Its name in the breadcrumbs and the browser tab, not "Unnamed".
        onMounted(() => this.env.config.setDisplayName?.(this.record.name || ""));
    },
    /** Once: whoever comes back through the breadcrumbs has it already. */
    async importData(model) {
        const {params} = this.props.action;
        await super.importData(model);
        if (params) {
            delete params.import_data;
        }
    },
});
