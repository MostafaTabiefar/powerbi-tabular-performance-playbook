"""Static lint of Tabular model scripts (.bim / TMSL .xmla): the traps that real reviews found, without a server.

usage: python -I model_lint.py <model.bim | folder of .bim/.xmla> ... [--today YYYYMMDD] [--horizon-days 45]
                               [--csv findings.csv] [--json findings.json]

A folder is scanned for *.bim and *.xmla (for example an export of every database on an instance), so the same
checks run across a whole fleet. Output: one finding per line: severity, check, model, object, message.

Checks (see docs/CHECKLIST.md and patterns/):
  PART_TEMPLATE    a table mixes unfiltered and filtered partitions: refreshing the table loads the rows twice
  PART_OVERLAP     two partitions of one table have overlapping date ranges (watch inclusive BETWEEN)
  PART_GAP         dates between two consecutive partitions are in no partition
  PART_HORIZON     the last partition ends before today + horizon: create the next period's partitions first
  REL_TYPE         relationship columns have different data types
  REL_BIDI         bidirectional relationship (cost and ambiguity; keep only with a reason)
  COMPAT_HINT      encodingHint set below compatibility 1400 (ignored), or compatibility < 1400 (no hints)
  CALC_NOW         calculated column uses NOW()/TODAY()/UTCNOW(): it is the process time, not a data watermark
  COL_DOUBLE       double column that is summed: consider Int64 in the smallest unit or Fixed Decimal
  M_REMOVE_COLS    partition reads a table and drops columns in M: candidate for a source view
  SQL_SELECT_STAR  partition query uses SELECT *: the cube's column contract is invisible
  DAX_*            measure smells: SUMMARIZE with extended columns, IF inside an iterator, FILTER over a
                   fact table, FORMAT as the result, CROSSFILTER(..., Both)

Standard library only. Heuristic: every finding is a question to verify, not a verdict.
"""
import argparse, csv, datetime as dt, glob, json, os, re, sys

SEV_ORDER = {"error": 0, "warn": 1, "info": 2}


def text(x):
    return "\n".join(x) if isinstance(x, list) else (x or "")


def load_model(path):
    d = json.load(open(path, encoding="utf-8-sig"))
    db = d.get("create", {}).get("database") or d.get("createOrReplace", {}).get("database") or d
    return db.get("name") or os.path.splitext(os.path.basename(path))[0], db.get("compatibilityLevel"), db.get("model") or {}


def to_day(n):
    """yyyymmdd int -> date ordinal; other ints stay ints (then ranges are plain integer ranges)."""
    s = str(n)
    if len(s) == 8:
        try:
            return dt.date(int(s[:4]), int(s[4:6]), int(s[6:])).toordinal()
        except ValueError:
            pass
    return int(n)


def fmt_day(o):
    try:
        return dt.date.fromordinal(o).strftime("%Y%m%d") if o > 700000 else str(o)
    except ValueError:
        return str(o)


CMP = re.compile(r"(>=|<=|>|<)\s*(\d{6,8})\b")
BETWEEN = re.compile(r"\bBETWEEN\s+(\d{6,8})\s+AND\s+(\d{6,8})\b", re.I)


def date_range(q):
    """[lo, hi) as day ordinals from the first range filter in a partition query, or None."""
    m = BETWEEN.search(q)
    if m:
        return to_day(m.group(1)), to_day(m.group(2)) + 1
    lo = hi = None
    for op, v in CMP.findall(q):
        d = to_day(v)
        if op == ">=": lo = d
        elif op == ">": lo = d + 1
        elif op == "<": hi = d
        elif op == "<=": hi = d + 1
    return (lo, hi) if lo is not None and hi is not None else None


def is_filtered(q):
    return bool(date_range(q) or re.search(r"\bWHERE\b|Table\.SelectRows|\bfilter\b", q, re.I))


def lint_model(name, compat, m, today, horizon):
    out = []
    add = lambda sev, check, obj, msg: out.append({"severity": sev, "check": check, "model": name, "object": obj, "message": msg})
    tables = {t["name"]: t for t in m.get("tables", [])}
    col_type = {(t, c["name"]): c.get("dataType", "") for t, tt in tables.items() for c in tt.get("columns", [])}

    compat = int(compat or 0)
    if compat and compat < 1400:
        hinted = [f"{t}[{c['name']}]" for t, tt in tables.items() for c in tt.get("columns", []) if c.get("encodingHint")]
        if hinted:
            add("error", "COMPAT_HINT", ", ".join(hinted[:5]), f"encodingHint needs compatibility >= 1400 (model is {compat})")
        else:
            add("info", "COMPAT_HINT", "model", f"compatibility {compat}: EncodingHint is not available; upgrading is a separate decision")

    for tn, t in tables.items():
        parts = []
        for p in t.get("partitions", []):
            src = p.get("source", {})
            q = text(src.get("query") or src.get("expression"))
            parts.append((p["name"], q, src.get("type", "")))
            if re.search(r"Table\.RemoveColumns", q):
                add("info", "M_REMOVE_COLS", f"{tn}/{p['name']}", "drops columns in M: read a view with only the used columns (patterns/cube-source-views.md)")
            if re.search(r"SELECT\s+\*", q, re.I):
                add("info", "SQL_SELECT_STAR", f"{tn}/{p['name']}", "SELECT *: list the columns the model keeps")
        data_parts = [x for x in parts if x[2] not in ("calculated", "calculationGroup")]
        if len(data_parts) > 1:
            unf = [n for n, q, _ in data_parts if not is_filtered(q)]
            if unf and len(unf) < len(data_parts):
                add("warn", "PART_TEMPLATE", f"{tn}/{', '.join(unf)}",
                    "unfiltered partition next to filtered ones: never refresh this table as a whole; check its rows "
                    "(patterns/partition-template-frameworks.md)")
            ranges = sorted((r[0], r[1], n) for n, q, _ in data_parts for r in [date_range(q)] if r)
            for (lo1, hi1, n1), (lo2, hi2, n2) in zip(ranges, ranges[1:]):
                if lo2 < hi1:
                    add("warn", "PART_OVERLAP", f"{tn}/{n1} & {n2}", f"ranges overlap from {fmt_day(lo2)} to {fmt_day(min(hi1, hi2) - 1)}")
                elif lo2 > hi1:
                    add("info", "PART_GAP", f"{tn}/{n1} -> {n2}", f"no partition holds {fmt_day(hi1)} .. {fmt_day(lo2 - 1)}")
            ops = [{op for op, _ in CMP.findall(q)} for _, q, _ in data_parts]
            open_ended = any(o & {">=", ">"} and not o & {"<", "<="} for o in ops)   # e.g. "date >= X": takes new rows
            if ranges and today is not None and not open_ended:
                last = max(r[1] for r in ranges)
                if last < 700000:
                    pass
                elif last <= today + horizon:
                    old = last < today - 365          # long past: an archive, or a table nobody loads any more
                    add("info" if old else "warn", "PART_HORIZON", tn, f"last partition ends {fmt_day(last - 1)}: rows after that date have no partition"
                        + (" (over a year ago: archive or abandoned load?)" if old else ""))
        for c in t.get("columns", []):
            if c.get("type") == "calculated" and re.search(r"\b(NOW|TODAY|UTCNOW|UTCTODAY)\s*\(", text(c.get("expression")), re.I):
                add("info", "CALC_NOW", f"{tn}[{c['name']}]", "value = time of processing, not the source's last change; do not use it as a watermark")
            if c.get("dataType") == "double" and c.get("summarizeBy", "sum") == "sum" and c.get("type") != "calculated":
                add("info", "COL_DOUBLE", f"{tn}[{c['name']}]", "double: poor compression; Int64 in the smallest unit (money) or Fixed Decimal (<= 4 decimals, watch SUM overflow ~9.2e14)")
        fact_like = [x for x in tables if x.lower().startswith(("fact", "vw_fact"))]
        for ms in t.get("measures", []):
            e = text(ms.get("expression"))
            obj = f"{tn}[{ms['name']}]"
            if re.search(r"SUMMARIZE\s*\((?:[^()]|\([^()]*\))*?,\s*\"", e, re.I):
                add("warn", "DAX_SUMMARIZE_EXT", obj, "SUMMARIZE with an extended column: use VALUES/ADDCOLUMNS + CALCULATE (patterns/dax-rewrites.md)")
            if re.search(r"\b(SUMX|AVERAGEX|MAXX|MINX|COUNTX|FILTER)\s*\((?:[^()]|\([^()]*\))*?\b(IF|SWITCH|IFERROR)\s*\(", e, re.I):
                add("info", "DAX_IF_ITERATOR", obj, "IF/SWITCH inside an iterator: CallbackDataID; split into filtered CALCULATEs")
            for f in fact_like:
                if re.search(r"\bFILTER\s*\(\s*'?" + re.escape(f) + r"'?\s*,", e, re.I):
                    add("info", "DAX_FILTER_TABLE", obj, f"FILTER over the whole table {f}: filter columns instead")
                    break
            if re.match(r"\s*FORMAT\s*\(", e, re.I):
                add("info", "DAX_FORMAT_RESULT", obj, "returns text: use a format string")
            if re.search(r"CROSSFILTER\s*\([^)]*\bBoth\b", e, re.I):
                add("info", "DAX_CROSSFILTER_BOTH", obj, "bidirectional filter inside a measure: costly; change only with an output-identical proof")

    for r in m.get("relationships", []):
        a, b = (r["fromTable"], r["fromColumn"]), (r["toTable"], r["toColumn"])
        ta, tb = col_type.get(a), col_type.get(b)
        obj = f"{a[0]}[{a[1]}] -> {b[0]}[{b[1]}]"
        if ta and tb and ta != tb:
            add("warn", "REL_TYPE", obj, f"data types differ ({ta} vs {tb}): align them in the source views")
        if r.get("crossFilteringBehavior") == "bothDirections":
            add("info", "REL_BIDI", obj, "bidirectional: keep only with a reason and a low-cardinality key")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--today", help="YYYYMMDD (default: today)")
    ap.add_argument("--horizon-days", type=int, default=45)
    ap.add_argument("--csv")
    ap.add_argument("--json")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    today = to_day(a.today) if a.today else dt.date.today().toordinal()
    files = []
    for p in a.paths:
        files += sorted(glob.glob(os.path.join(p, "**", "*.bim"), recursive=True) + glob.glob(os.path.join(p, "**", "*.xmla"), recursive=True)) if os.path.isdir(p) else [p]
    findings = []
    for f in files:
        try:
            name, compat, m = load_model(f)
        except (ValueError, KeyError, AttributeError) as e:      # non-JSON (multidimensional ASSL) or broken file
            print(f"skip {f}: {e.__class__.__name__}", file=sys.stderr)
            continue
        findings += lint_model(name, compat, m, today, a.horizon_days)
    findings.sort(key=lambda x: (x["model"], SEV_ORDER[x["severity"]], x["check"], x["object"]))
    for x in findings:
        print(f"{x['severity']:<5} {x['check']:<20} {x['model']} | {x['object']} | {x['message']}")
    counts = {}
    for x in findings:
        counts[x["check"]] = counts.get(x["check"], 0) + 1
    print(f"\n{len(files)} model file(s), {len(findings)} finding(s): " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if a.csv:
        with open(a.csv, "w", encoding="utf-8", newline="") as fp:
            w = csv.DictWriter(fp, fieldnames=["severity", "check", "model", "object", "message"])
            w.writeheader(); w.writerows(findings)
    if a.json:
        json.dump({"files": len(files), "findings": findings}, open(a.json, "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
