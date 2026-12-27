// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
//
// A spreadsheet asks for its figures once. When one request did not arrive (a phone
// between two masts, a server that restarts), the figure stayed an error until
// somebody reloaded the page: another period does not ask again for what has no
// period. Here it is asked again, a few times. Only reading goes through here.
import {OdooDataProvider} from "@spreadsheet/data_sources/odoo_data_provider";
import {ConnectionLostError} from "@web/core/network/rpc";
import {patch} from "@web/core/utils/patch";

const WAITS = [500, 1500, 3000];

function askAgain(orm) {
    return Object.assign(Object.create(orm), {
        async call(...args) {
            for (const wait of WAITS) {
                try {
                    // With `this`: orm.cache() and orm.silent are made from it.
                    return await orm.call.apply(this, args);
                } catch (error) {
                    if (!(error instanceof ConnectionLostError)) {
                        throw error;
                    }
                }
                await new Promise((resolve) => setTimeout(resolve, wait));
            }
            return orm.call.apply(this, args);
        },
    });
}

patch(OdooDataProvider.prototype, {
    // The constructor sets it, before anything reads it.
    set orm(orm) {
        this.panOrm = askAgain(orm);
    },
    get orm() {
        return this.panOrm;
    },
});
