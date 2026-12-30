#!/usr/bin/env bash
# Install pan_dashboards in a fresh database with every app it has a
# dashboard for (Sales, CRM, Invoicing, the OCA helpdesk with SLAs), and run
# its tests and those of spreadsheet_dashboard_oca.
#
# Default: the official Odoo image, Docker only (CI and laptops).
# ODOO_SRC=/path/to/odoo ODOO_PYTHON=/path/to/python: a local Odoo instead,
#   against the Postgres in DB_HOST/DB_USER/DB_PASSWORD (default localhost,
#   odoo, odoo). For a cloud session without Docker.
# OCA_DIR: a folder holding checkouts of the OCA repositories below (named
#   as on GitHub), to use instead of cloning them. OCA_REF: the branch to
#   clone (default the series).
# ODOO_IMAGE / PG_IMAGE override the images (e.g. a registry mirror).
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
series="$(python3 -c "import ast;print('.'.join(ast.literal_eval(open('$here/pan_dashboards/__manifest__.py').read())['version'].split('.')[:2]))")"
# spreadsheet: spreadsheet_dashboard_oca, spreadsheet_oca. mis-builder:
# mis_builder, which needs date_range (server-ux) and report_xlsx
# (reporting-engine). helpdesk: only so the Helpdesk dashboard is checked.
repos=(spreadsheet mis-builder server-ux reporting-engine helpdesk)
work="$(mktemp -d)"
log="$work/odoo.log"
net="pan-dashboards-ci-$$"
db=""
cleanup() {
  if [[ -n "$db" ]]; then
    PGPASSWORD="${DB_PASSWORD:-odoo}" dropdb -h "${DB_HOST:-localhost}" -U "${DB_USER:-odoo}" --if-exists "$db" || true
  fi
  docker rm -f "$net-db" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

paths=()
for repo in "${repos[@]}"; do
  dir="${OCA_DIR:+$OCA_DIR/$repo}"
  if [[ -z "$dir" || ! -d "$dir" ]]; then
    dir="$work/oca/$repo"
    git init -q "$dir"
    git -C "$dir" fetch -q --depth 1 "https://github.com/OCA/$repo" "${OCA_REF:-$series}"
    git -C "$dir" checkout -q FETCH_HEAD
  fi
  echo "OCA/$repo at $(git -C "$dir" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  paths+=("$dir")
done

# Demo data, so the reports compute on figures and not only on nothing.
modules="pan_dashboards,sale_management,crm,helpdesk_mgmt_sla"
tags="/pan_dashboards,/spreadsheet_dashboard_oca"
odoo_args=(-i "$modules" --with-demo --test-enable --test-tags="$tags" --stop-after-init --log-level=test)

if [[ -n "${ODOO_SRC:-}" ]]; then
  db="dashboards_ci_$$"
  addons="$ODOO_SRC/addons,$(IFS=,; echo "${paths[*]}"),$here"
  "${ODOO_PYTHON:-python3}" "$ODOO_SRC/odoo-bin" -d "$db" \
    --db_host="${DB_HOST:-localhost}" --db_user="${DB_USER:-odoo}" --db_password="${DB_PASSWORD:-odoo}" \
    --addons-path="$addons" --http-port="${HTTP_PORT:-18669}" \
    "${odoo_args[@]}" 2>&1 | tee "$log" || true
else
  odoo_image="${ODOO_IMAGE:-odoo:$series}"
  pg_image="${PG_IMAGE:-postgres:16}"
  mounts=() addons="/usr/lib/python3/dist-packages/odoo/addons"
  for i in "${!repos[@]}"; do
    mounts+=(-v "${paths[$i]}:/mnt/oca/${repos[$i]}:ro")
    addons+=",/mnt/oca/${repos[$i]}"
  done
  docker network create "$net" >/dev/null
  docker run -d --name "$net-db" --network "$net" \
    -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres "$pg_image" >/dev/null
  for _ in $(seq 1 30); do docker exec "$net-db" pg_isready -U odoo >/dev/null 2>&1 && break; sleep 1; done
  # The image's entrypoint takes the database from HOST / USER / PASSWORD.
  docker run --rm --network "$net" -v "$here:/mnt/extra-addons:ro" "${mounts[@]}" \
    -e HOST="$net-db" -e USER=odoo -e PASSWORD=odoo "$odoo_image" \
    odoo -d ci --addons-path="$addons,/mnt/extra-addons" \
    "${odoo_args[@]}" 2>&1 | tee "$log" || true
fi

summary="$(grep -E "[0-9]+ failed, [0-9]+ error\(s\) of [0-9]+ tests" "$log" | tail -1 || true)"
echo "summary: ${summary:-none}"
[[ -n "$summary" ]] || { echo "No test summary: the tests did not run."; exit 1; }
[[ "$summary" =~ \ 0\ failed,\ 0\ error ]] || exit 1
[[ ! "$summary" =~ of\ 0\ tests ]] || { echo "Zero tests ran."; exit 1; }
grep -q "pan_dashboards.tests" "$log" || { echo "pan_dashboards' own tests did not run."; exit 1; }
