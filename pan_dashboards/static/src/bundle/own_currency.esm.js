// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
//
// A spreadsheet shows amounts in the currency of the company in front, but adds
// them up as they are: 100 euro and 100 dollar are 200 dollar, and a quotation of
// 100 euro is 100 dollar. Here a pivot and a chart get amounts in another currency
// converted, at the rate Odoo's own lists and pivots use.
import {ChartDataSource} from "@spreadsheet/chart/data_source/chart_data_source";
import {OdooPivotModel} from "@spreadsheet/pivot/pivot_model";
import {patch} from "@web/core/utils/patch";
import {user} from "@web/core/user";

/** The amounts of these are in the currency of the company in front already, while
 * their currency is that of the company of the record. */
const CONVERTED = new Set(["purchase.report"]);

/** The sums of amounts among `specs`, and what tells their currency. */
function amounts(specs, fields) {
    return specs.flatMap((spec) => {
        const [name, aggregator] = spec.split(":");
        const {type, currency_field: currency} = fields[name] || {};
        return aggregator === "sum" && type === "monetary" && currency
            ? {
                  spec,
                  converted: `${name}:sum_currency`,
                  currencies: `${currency}:array_agg_distinct`,
              }
            : [];
    });
}

/** Reads the groups (`read` gets the specs to ask for) with their amounts in the
 * currency of the company in front. */
async function readGroups(model, specs, fields, read) {
    const found = amounts(specs, fields);
    const more = found.flatMap(({converted, currencies}) => [converted, currencies]);
    const result = await read([...new Set([...specs, ...more])]);
    const groups = result.flat();
    const own = user.activeCompany?.currency_id;
    if (CONVERTED.has(model)) {
        // Odoo's own chart asks for the converted amount: that is the amount.
        for (const {spec, converted, currencies} of found) {
            for (const group of groups) {
                group[converted] = group[spec];
                group[currencies] = [own];
            }
        }
        return result;
    }
    // For all groups or for none: the rows add up to the total.
    const other = found.filter(({currencies}) =>
        groups.some((group) => group[currencies]?.some((id) => id && id !== own))
    );
    for (const {spec, converted, currencies} of other) {
        for (const group of groups) {
            group[spec] = group[converted];
            group[currencies] = [own];
        }
    }
    return result;
}

patch(OdooPivotModel.prototype, {
    setup() {
        super.setup(...arguments);
        const {orm} = this;
        this.orm = Object.create(orm);
        this.orm.formattedReadGroupingSets = (model, domain, sets, specs, kwargs) =>
            readGroups(model, specs, this.metaData.fields, (all) =>
                orm.formattedReadGroupingSets(model, domain, sets, all, kwargs)
            );
    },
});

patch(ChartDataSource.prototype, {
    get _orm() {
        const orm = super._orm;
        const own = Object.create(orm);
        own.formattedReadGroup = (model, domain, groupBy, specs, kwargs) =>
            readGroups(model, specs, this._metaData.fields || {}, (all) =>
                orm.formattedReadGroup(model, domain, groupBy, all, kwargs)
            );
        return own;
    },
});
