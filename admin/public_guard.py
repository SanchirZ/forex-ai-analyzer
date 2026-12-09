"""Guard for the public admin report (admin/status.json on the public `data` branch).

The repository is public, so anything written to the `data` branch can be read by anyone.
Live (open) trades are for paying users only: their side, entry, stop loss, targets and the
pre-signal setup must never appear in the report. This module checks a report before it is
written and the written file again before it is pushed:

  - only known keys may appear (an allowlist: a new field must be added here on purpose)
  - the per-market numbers must be numbers
  - no text may mention an open trade, a side (BUY/SELL) or trade levels

Messages name only the place and the rule, never the offending value, because the GitHub
Actions log of a public repository is public too.

Usage (in the workflow, before the commit):  python admin/public_guard.py data/admin/status.json
Exit code 0 = safe, 1 = unsafe or unreadable.

Standard library only, so the workflow can run it without the backend's packages.
"""
import json
import re
import sys

TOP_KEYS = {"updated", "employees"}
EMPLOYEE_KEYS = {"id", "name", "role", "every", "status", "items", "markets"}
ITEM_KEYS = {"ok", "level", "text"}
MARKET_KEYS = {"market", "days", "signals", "closed", "wins", "total_r"}
MARKET_NUMBERS = MARKET_KEYS - {"market"}

# Words that only appear when a trade itself is described. Matched case-insensitively,
# as whole words, in every string of the report.
FORBIDDEN_TEXT = [
    (re.compile(r"нээлттэй", re.IGNORECASE), "open trade"),
    (re.compile(r"(?<![A-Za-z])(buy|sell)(?![A-Za-z])", re.IGNORECASE), "trade side"),
    (re.compile(r"(?<![A-Za-z])(entry|stop[\s_-]*loss|take[\s_-]*profit|tp\d?|sl)(?![A-Za-z])", re.IGNORECASE),
     "trade level"),
]


def _strings(obj, path):
    """(path, string) for every string value and key inside obj."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield f"{path}.{k}", str(k)
            yield from _strings(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(obj, str):
        yield path, obj


def _keys(obj, allowed, path, out):
    if not isinstance(obj, dict):
        out.append(f"{path}: not an object")
        return False
    for k in obj:
        if k not in allowed:
            out.append(f"{path}: unexpected key '{k}'" if k.isidentifier() and len(k) <= 30
                       else f"{path}: unexpected key")
    return True


def violations(report):
    """Problems that make `report` unsafe to publish; [] if it is safe."""
    out = []
    if not _keys(report, TOP_KEYS, "report", out):
        return out
    employees = report.get("employees", [])
    if not isinstance(employees, list):
        out.append("report.employees: not a list")
        employees = []
    for i, e in enumerate(employees):
        p = f"employees[{i}]"
        if not _keys(e, EMPLOYEE_KEYS, p, out):
            continue
        items = e.get("items", [])
        if not isinstance(items, list):
            out.append(f"{p}.items: not a list")
            items = []
        for j, it in enumerate(items):
            _keys(it, ITEM_KEYS, f"{p}.items[{j}]", out)
        markets = e.get("markets", [])
        if not isinstance(markets, list):
            out.append(f"{p}.markets: not a list")
            markets = []
        for j, m in enumerate(markets):
            q = f"{p}.markets[{j}]"
            if not _keys(m, MARKET_KEYS, q, out):
                continue
            for k in MARKET_NUMBERS & set(m):
                if isinstance(m[k], bool) or not isinstance(m[k], (int, float)):
                    out.append(f"{q}.{k}: must be a number")
    for path, s in _strings(report, "report"):
        for rx, rule in FORBIDDEN_TEXT:
            if rx.search(s):
                out.append(f"{path}: {rule}")
    return out


def check_file(path):
    """0 if the file at `path` is a safe report, else 1 (problems printed without their values)."""
    try:
        with open(path, encoding="utf-8") as f:
            report = json.load(f)
    except (OSError, ValueError) as exc:
        print(f"public guard: cannot read {path}: {type(exc).__name__}")
        return 1
    bad = violations(report)
    if bad:
        print(f"public guard: {path} is NOT safe to publish ({len(bad)} problem(s)):")
        for b in bad[:50]:
            print("  -", b)
        return 1
    print(f"public guard: {path} OK")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python admin/public_guard.py <status.json>")
        sys.exit(2)
    sys.exit(check_file(sys.argv[1]))
