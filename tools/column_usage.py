"""Column and measure usage matrix for a Tabular model and the live-connected reports that use it.

A column is USED when a report uses it directly, when a measure a report uses depends on it (transitively,
including report-level measures), or when it is a relationship key or the sort-by column of a used column.
Columns referenced only by measures no report uses are flagged separately: removing them means removing those
measures too.

Inputs
  model   TMSL script or .bim (JSON; "create" wrapper optional)
  usage   output of report_field_usage.py
  sizes   optional column_sizes.csv from aggregate_sizes.py (adds MB, cardinality, encoding)
Outputs (in --out, default .)
  column_usage.csv, measure_usage.csv

Caveat: "unused" means unused by the reports you parsed. Excel users and other reports are invisible here:
check a server trace (QueryEnd events) before deleting anything.

usage: python -I column_usage.py <model.bim> <usage.json> [--sizes column_sizes.csv] [--out DIR]
"""
import argparse
import collections
import csv
import json
import os
import re
import sys

REF = re.compile(r"(?:'([^']+)'|\b([A-Za-z_][A-Za-z0-9_]*))?\s*\[([^\]]+)\]")


def expr(x):
    return x if isinstance(x, str) else "\n".join(x or [])


def strip(text):
    text = re.sub(r"//[^\n]*|--[^\n]*|/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r'"[^"]*"', '""', text)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model"); ap.add_argument("usage")
    ap.add_argument("--sizes"); ap.add_argument("--out", default=".")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    d = json.load(open(a.model, encoding="utf-8-sig"))
    m = (d.get("create", {}).get("database") or d)["model"]
    rep = json.load(open(a.usage, encoding="utf-8"))

    cols = {}                                    # (table_lower, col_lower) -> info
    for t in m["tables"]:
        for c in t.get("columns", []):
            if c.get("type") == "rowNumber" or c["name"].startswith("RowNumber-"):
                continue
            cols[(t["name"].lower(), c["name"].lower())] = {"table": t["name"], "column": c["name"],
                                                            "dataType": c.get("dataType"), "why": set()}
    measures = {}                                # name_lower -> (table, name, expression, defined_in)
    for t in m["tables"]:
        for x in t.get("measures", []):
            measures[x["name"].lower()] = (t["name"], x["name"], expr(x["expression"]), "model")
    for r, v in rep.items():
        for x in v.get("report_measures", []):
            measures.setdefault(x["name"].lower(), (x["table"], x["name"], x.get("expression") or "", "report:" + r))

    def deps(table, text):
        c_out, m_out = set(), set()
        for q, u, name in REF.findall(strip(text)):
            tbl, key = (q or u).lower(), name.lower()
            if tbl and (tbl, key) in cols:
                c_out.add((tbl, key))
            elif key in measures:
                m_out.add(key)
            elif not tbl and (table.lower(), key) in cols:
                c_out.add((table.lower(), key))
        return c_out, m_out

    users = collections.defaultdict(set)

    def visit(mk, who, seen):
        if mk in seen or mk not in measures:
            return
        seen.add(mk); users[mk].add(who)
        t, _, e, _ = measures[mk]
        c, ms = deps(t, e)
        for k in c:
            cols[k]["why"].add("measure-dep:" + who)
        for x in ms:
            visit(x, who, seen)

    for r, v in rep.items():
        seen = set()
        for f in v["fields"]:
            k = (f["table"].lower(), str(f["field"]).lower())
            if f["kind"] == "Measure":
                visit(k[1], r, seen)
            elif k in cols:
                cols[k]["why"].add("report:" + r)
            else:
                print("WARN field not in model:", r, f["table"], f["field"])
    for rl in m.get("relationships", []):
        for tk, ck in ((rl["fromTable"], rl["fromColumn"]), (rl["toTable"], rl["toColumn"])):
            cols[(tk.lower(), ck.lower())]["why"].add("relationship")
    for t in m["tables"]:
        for c in t.get("columns", []):
            k = (t["name"].lower(), c["name"].lower())
            if c.get("sortByColumn") and k in cols and cols[k]["why"]:
                cols[(k[0], c["sortByColumn"].lower())]["why"].add("sort-by-of-used")
        for h in t.get("hierarchies", []):
            for lv in h.get("levels", []):
                cols[(t["name"].lower(), lv["column"].lower())]["why"].add("user-hierarchy")
    for mk, (t, _, e, src) in measures.items():
        if src == "model" and mk not in users:
            for k in deps(t, e)[0]:
                cols[k]["why"].add("unused-measure-only")

    sizes = {}
    if a.sizes:
        for r in csv.DictReader(open(a.sizes, encoding="utf-8-sig")):
            sizes[(r["DIMENSION_NAME"].lower(), r["ATTRIBUTE_NAME"].lower())] = r
    os.makedirs(a.out, exist_ok=True)
    rows = []
    for k, info in cols.items():
        s = sizes.get(k, {})
        why = info["why"]
        used = any(w != "unused-measure-only" for w in why)
        verdict = "USED" if used else ("UNUSED_EXCEPT_UNUSED_MEASURES" if why else "UNUSED")
        rows.append([info["table"], info["column"], info["dataType"], s.get("enc", ""), s.get("cardinality", ""),
                     s.get("total_MB", ""), s.get("dict_MB", ""), s.get("data_MB", ""), s.get("hier_MB", ""),
                     verdict, ";".join(sorted(why))])
    rows.sort(key=lambda r: -float(r[5] or 0))
    with open(os.path.join(a.out, "column_usage.csv"), "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.writer(fp)
        w.writerow(["table", "column", "dataType", "enc", "cardinality", "total_MB", "dict_MB", "data_MB", "hier_MB", "verdict", "reasons"])
        w.writerows(rows)
    with open(os.path.join(a.out, "measure_usage.csv"), "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.writer(fp)
        w.writerow(["table", "measure", "defined_in", "used_by", "expression"])
        for mk, (t, n, e, src) in sorted(measures.items(), key=lambda kv: (kv[1][3], kv[1][0], kv[1][1])):
            w.writerow([t, n, src, ";".join(sorted(users.get(mk, []))), e.strip()])

    un = [r for r in rows if r[9] != "USED"]
    mb = lambda rs: sum(float(r[5] or 0) for r in rs)
    print(f"columns: {len(rows)} | used: {len(rows) - len(un)} | unused: {len(un)}" + (f" ({mb(un):.1f} of {mb(rows):.1f} MB)" if sizes else ""))
    per = collections.Counter(r[0] for r in un)
    for t, n in per.most_common():
        print(f"   {t:<32} {n:>4} unused" + (f"  {mb([r for r in un if r[0] == t]):9.1f} MB" if sizes else ""))
    mm = [k for k, v in measures.items() if v[3] == "model"]
    print(f"model measures: {len(mm)} | used by reports: {sum(1 for k in mm if k in users)} | unused: {sum(1 for k in mm if k not in users)}")


if __name__ == "__main__":
    main()
