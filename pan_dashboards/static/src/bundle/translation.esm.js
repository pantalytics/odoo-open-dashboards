// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
//
// Whoever edits one of our dashboards reads its titles in their own language, as whoever
// opens it does. Odoo translates them when it knows the module they are of, which the
// editor of spreadsheet_oca does not say. What is stored stays as it is.
import {onWillUnmount, useSubEnv} from "@odoo/owl";
import {SpreadsheetRenderer} from "@spreadsheet_oca/spreadsheet/bundle/spreadsheet_renderer.esm";
import {dynamicSpreadsheetTranslate} from "@spreadsheet/o_spreadsheet/translation";
import {patch} from "@web/core/utils/patch";
import {registries} from "@odoo/o-spreadsheet";

const {featurePluginRegistry, urlRegistry} = registries;
const VIEW_LINK = "OdooViewLink";
const Translation = featurePluginRegistry.get("dynamic_translate");
let editor = null;

featurePluginRegistry.replace(
    "dynamic_translate",
    class extends Translation {
        constructor(config) {
            super(config);
            this.translationNamespace ||= config.custom.env?.panTranslationNamespace;
        }
    }
);

/** The label of a link, which the engine reads without the spreadsheet it is in. */
function translateLinks() {
    const spec = urlRegistry.get(VIEW_LINK);
    if (spec.panTranslates) {
        return;
    }
    urlRegistry.replace(VIEW_LINK, {
        ...spec,
        panTranslates: true,
        createLink(url, label) {
            const namespace = editor?.props.record.translation_namespace;
            return spec.createLink(
                url,
                namespace ? dynamicSpreadsheetTranslate(namespace, label) : label
            );
        },
    });
}

patch(SpreadsheetRenderer.prototype, {
    setup() {
        translateLinks();
        editor = this;
        onWillUnmount(() => {
            editor = editor === this ? null : editor;
        });
        useSubEnv({
            panTranslationNamespace: this.props.record.translation_namespace,
        });
        super.setup();
    },
});
