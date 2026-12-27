#!/usr/bin/env bash
# A change to a module needs a higher manifest version, or no host runs
# -u and the change never reaches a database. BASE_REF: the branch to
# compare against (default origin/main).
set -euo pipefail
base="${BASE_REF:-origin/main}"
ver() { python3 -c "import ast,sys;print(ast.literal_eval(sys.stdin.read())['version'])"; }
failed=0
for module in pan_*/; do
  module="${module%/}"
  git diff --quiet "$base" -- "$module" && { echo "$module unchanged."; continue; }
  new="$(ver < "$module/__manifest__.py")"
  old="$(git show "$base:$module/__manifest__.py" 2>/dev/null | ver 2>/dev/null || echo none)"
  [[ "$old" == none ]] && { echo "New module $module at $new."; continue; }
  if python3 -c "import sys;a,b=(tuple(map(int,v.split('.'))) for v in sys.argv[1:]);sys.exit(0 if b>a else 1)" "$old" "$new"; then
    echo "$module $old -> $new."
  else
    echo "$module changed but its version did not go up ($old -> $new)."
    failed=1
  fi
done
exit "$failed"
