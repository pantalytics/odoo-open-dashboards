#!/usr/bin/env bash
# Every end to end script against a running Odoo (see lib.cjs for the variables).
# apps.cjs uninstalls the helpdesk: use a database to throw away.
set -uo pipefail
cd "$(dirname "$0")"
failed=0
for script in numbers rights sheets screens ../browser_test apps; do
  echo "== $script"
  node "$script.cjs" || failed=1
done
exit $failed
