// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {onWillUnmount, useExternalListener, useSubEnv} from "@odoo/owl";
import {ChangeSender} from "./change_sender.esm";
import {ConfirmationDialog} from "@web/core/confirmation_dialog/confirmation_dialog";
import {SpreadsheetRenderer} from "@spreadsheet_oca/spreadsheet/bundle/spreadsheet_renderer.esm";
import {_t} from "@web/core/l10n/translation";
import {patch} from "@web/core/utils/patch";

const WAIT = 5000;

// Every change goes to the server as soon as it is made (models/spreadsheet_abstract.py),
// so there is nothing to write when an editor saves: only to wait for the last one. The
// last editor to leave sends the finished spreadsheet, in leaveSession.
patch(SpreadsheetRenderer.prototype, {
    setup() {
        super.setup();
        if (!this.props.res_id || this.spreadsheet_model.getters.isReadonly()) {
            return;
        }
        this.panSender = new ChangeSender(this.spreadsheet_model.session, {
            orm: this.orm,
            model: this.props.model,
            resId: this.props.res_id,
            notifications: this.notifications,
        });
        onWillUnmount(() => this.panSender.close());
        useSubEnv({saveSpreadsheet: () => this.panSave()});
        useExternalListener(window, "beforeunload", (ev) => {
            if (this.panSender.isWaiting) {
                ev.preventDefault();
                ev.returnValue = _t("Your last changes are not stored.");
            }
        });
    },
    async panSave() {
        if (!(await this.panSender.flush(WAIT)) && !this.panSender.problem) {
            this.notifications.add(_t("Your last changes are still being stored."), {
                type: "warning",
            });
        }
    },
    async onSpreadsheetSaved(options = {}) {
        if (!this.props.res_id) {
            return super.onSpreadsheetSaved();
        }
        this.panLeaving ||= this.panLeave(options).finally(() => {
            this.panLeaving = null;
        });
        return this.panLeaving;
    },
    async panLeave({forceLeave}) {
        const isStored = !this.panSender || (await this.panSender.flush(WAIT));
        if (!isStored && !forceLeave && !(await this.panLeaveWithout())) {
            return false;
        }
        try {
            await this.spreadsheet_model.leaveSession();
        } catch (error) {
            // The changes are stored one by one: without the finished spreadsheet
            // nothing is lost, so this keeps nobody here.
            console.warn("The finished spreadsheet was not stored", error);
        }
        this.spreadsheet_model.off("update", this);
        return true;
    },
    /** Asks what to do with changes that are not stored: true is to leave them. */
    panLeaveWithout() {
        return new Promise((resolve) => {
            this.dialog.add(
                ConfirmationDialog,
                {
                    title: _t("Your last changes are not stored"),
                    body: _t(
                        "%s\n\nIf you leave now, these changes are lost.",
                        this.panSender.problem?.text ||
                            _t("The server has not answered yet.")
                    ),
                    confirmLabel: _t("Stay"),
                    confirm: () => resolve(false),
                    cancelLabel: _t("Leave without them"),
                    cancel: () => resolve(true),
                    dismiss: () => resolve(false),
                },
                {onClose: () => resolve(false)}
            );
        });
    },
});
