#!/usr/bin/env bash
# Every check of the project in one run.
#
#   tools/checks.sh
#
# Syntax, imports, the pytest suite, pylint, a short CLI run and the security
# tools. The Qt interface is tested offscreen, so no display is needed. The
# optional steps (npx for the Markdown) run when their tool is installed; when
# one is missing the script names the package that brings it instead of failing.
#
# Everything happens in the project folder and a temp dir - your own settings,
# rules, logs and backups stay untouched.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# The project venv when it exists - pylint and the rest live there, and this way
# nothing has to be activated first.
if [ -x "$ROOT/.venv/bin/python3" ]; then
    PATH="$ROOT/.venv/bin:$PATH"
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/sortiton-checks-XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

# Keep the CLI runs away from the real settings, rules and logs.
export SORTITON_SETTINGS="$WORK/settings.ini"
export SORTITON_RULES="$WORK/my_rules.ini"
export SORTITON_LOG_DIR="$WORK/logs"
export SORTITON_BACKUP_DIR="$WORK/backups"
unset SORTITON_LANG

passed=0
failed=0
skipped=0

have() {
    command -v "$1" >/dev/null 2>&1
}

# Python tools are checked as modules, not as scripts: a virtualenv that was
# moved after creation has stale script shebangs, but `python -m` still works.
have_module() {
    python3 -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('$1') else 1)"
}

# Every Python file of the project. --others also picks up files that are not
# committed yet (a new module gets checked right away), --exclude-standard keeps
# .venv out. In a clean checkout this equals `git ls-files`.
py_files() {
    # --cached also lists files deleted in the working tree; skip those so a
    # removed module does not break compileall before the deletion is committed.
    git ls-files --cached --others --exclude-standard '*.py' | while IFS= read -r file; do
        [ -f "$file" ] && printf '%s\n' "$file"
    done
}

run() {
    local name="$1"
    shift
    printf '\n== %s ==\n' "$name"
    if "$@"; then
        printf '   ok: %s\n' "$name"
        passed=$((passed + 1))
    else
        printf '   FAILED: %s\n' "$name"
        failed=$((failed + 1))
    fi
}

skip() {
    local name="$1"
    local reason="$2"
    printf '\n== %s ==\n' "$name"
    printf '   SKIPPED: %s\n' "$reason"
    skipped=$((skipped + 1))
}

# detect-secrets itself never fails - hence this wrapper.
secrets_scan() {
    python3 -m detect_secrets scan > "$WORK/secrets.json" || return 1
    python3 - "$WORK/secrets.json" <<'PY'
import json
import sys

findings = json.load(open(sys.argv[1], encoding="utf-8"))["results"]
for path, items in sorted(findings.items()):
    print("   %s: %s" % (path, ", ".join(item["type"] for item in items)))
print("   %d file(s) with findings" % len(findings))
sys.exit(1 if findings else 0)
PY
}

run "syntax (compileall)" python3 -m compileall -q $(py_files)
run "imports" python3 -c "import sortiton, sortiton.cli, sortiton.gui_qt.launch"
if have_module pytest; then
    # The Qt interface runs offscreen, so no display is needed.
    run "pytest (offscreen)" python3 -m pytest -q
else
    skip "pytest" "not installed - run: pip install -r requirements-dev.txt"
fi
run "cli: --help" python3 sortiton.py --help
run "cli: rules" python3 sortiton.py rules
run "cli: export --help" python3 sortiton.py export --help
run "cli: fixes --help" python3 sortiton.py fixes --help
run "cli: dedupe --help" python3 sortiton.py dedupe --help
# Writes and undoes real tags with the checkout - the only check that proves
# the tag writer and the journal work together.
if have ffmpeg && have ffprobe; then
    run "roundtrip (write + undo)" tools/roundtrip.sh "$ROOT/sortiton.py"
else
    skip "roundtrip" "ffmpeg/ffprobe not installed"
fi

if have_module pylint; then
    # Two runs: astroid mixes sortiton.py and sortiton/ up when both are in one
    # invocation (E0611). The long version is in CONTRIBUTING.md.
    run "pylint (package, gui, tests, tools)" python3 -m pylint sortiton sortiton_qt.py tests tools
    run "pylint (entry script)" python3 -m pylint sortiton.py
else
    skip "pylint" "not installed - run: pip install -r requirements-dev.txt"
fi

if have_module bandit; then
    # -ll = medium and above. The low findings are the subprocess calls and
    # try/except-pass blocks the program is built from, so they stay unreported.
    run "bandit (source)" python3 -m bandit -r sortiton sortiton.py sortiton_qt.py tests tools -ll
else
    skip "bandit" "not installed - run: pip install -r requirements-dev.txt"
fi

if have_module pip_audit; then
    # Talks to the PyPI advisory database, so it needs the network.
    run "pip-audit (dependencies)" python3 -m pip_audit -r requirements.txt -r requirements-dev.txt --strict
else
    skip "pip-audit" "not installed - run: pip install -r requirements-dev.txt"
fi

if have_module detect_secrets; then
    run "detect-secrets (credentials)" secrets_scan
else
    skip "detect-secrets" "not installed - run: pip install -r requirements-dev.txt"
fi

if have npx; then
    run "markdownlint" npx --yes markdownlint-cli2 README.md CONTRIBUTING.md
else
    skip "markdownlint" "npx not installed - install nodejs"
fi

printf '\n%s\n' "=============================================================="
printf 'checks: %d passed, %d failed, %d skipped\n' "$passed" "$failed" "$skipped"
if [ "$skipped" -gt 0 ]; then
    printf 'note: skipped checks did not run - see the SKIPPED lines above\n'
fi
if [ "$failed" -gt 0 ]; then
    printf 'RESULT: FAILED\n'
    exit 1
fi
printf 'RESULT: ok\n'
