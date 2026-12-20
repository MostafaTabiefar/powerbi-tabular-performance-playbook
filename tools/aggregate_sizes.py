"""VertiPaq memory report from storage DMV exports (what VertiPaq Analyzer shows, as two CSVs).

Input folder (from Export-TabularDmvs.ps1):
    segments.csv          $SYSTEM.DISCOVER_STORAGE_TABLE_COLUMN_SEGMENTS
    storage_columns.csv   $SYSTEM.DISCOVER_STORAGE_TABLE_COLUMNS
    storage_tables.csv    $SYSTEM.DISCOVER_STORAGE_TABLES

Output (next to the input unless --out):
    table_sizes.csv   DIMENSION_NAME, rows, data_MB, dict_MB, hier_MB, rel_MB, parts, segs, total_MB
    column_sizes.csv  DIMENSION_NAME, ATTRIBUTE_NAME, DATATYPE, enc, cardinality, dict_MB, data_MB, hier_MB, total_MB

How the pieces map (TABLE_ID prefixes in the storage DMVs):
    <Table (id)>                   column data segments          -> data_MB per COLUMN_ID
    H$<Table (id)>$<Column (id)>   attribute hierarchy of a column -> hier_MB; its ROWS_COUNT ~ cardinality
    R$<Table (id)>$<...>           relationship index            -> rel_MB of the table
    U$<Table (id)>$<...>           user hierarchy                -> hier_MB of the table
Dictionary size comes from storage_columns (COLUMN_TYPE = BASIC_DATA). Standard library only.

    python aggregate_sizes.py <dmv_folder> [--out <folder>] [--top 25]
"""
import argparse
import csv
import os
from collections import defaultdict

MB = 1024 * 1024
ENCODING = {"1": "HASH", "2": "VALUE"}          # COLUMN_ENCODING in DISCOVER_STORAGE_TABLE_COLUMNS


def read(folder, name):
    with open(os.path.join(folder, name), encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def kind(table_id):
    return table_id[:2] if table_id[:2] in ("H$", "R$", "U$") else "data"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--out")
    ap.add_argument("--top", type=int, default=25)
    a = ap.parse_args()
    out = a.out or a.folder
    os.makedirs(out, exist_ok=True)

    seg, cols, tabs = read(a.folder, "segments.csv"), read(a.folder, "storage_columns.csv"), read(a.folder, "storage_tables.csv")

    # columns (data tables only)
    col = {}
    for c in cols:
        if kind(c["TABLE_ID"]) == "data" and c["COLUMN_TYPE"] == "BASIC_DATA" and not c["ATTRIBUTE_NAME"].startswith("RowNumber"):
            col[(c["DIMENSION_NAME"], c["COLUMN_ID"])] = {
                "DIMENSION_NAME": c["DIMENSION_NAME"], "ATTRIBUTE_NAME": c["ATTRIBUTE_NAME"], "DATATYPE": c["DATATYPE"],
                "enc": ENCODING.get(c["COLUMN_ENCODING"], c["COLUMN_ENCODING"]), "cardinality": 0, "dict": num(c["DICTIONARY_SIZE"]), "data": 0.0, "hier": 0.0}

    # cardinality from the H$ attribute-hierarchy tables
    rows_by_table = defaultdict(float)
    for t in tabs:
        k = kind(t["TABLE_ID"])
        if k == "data":
            rows_by_table[t["DIMENSION_NAME"]] = max(rows_by_table[t["DIMENSION_NAME"]], num(t["ROWS_COUNT"]))
        elif k == "H$":
            key = (t["DIMENSION_NAME"], t["TABLE_ID"].split("$")[-1])
            if key in col:
                col[key]["cardinality"] = max(col[key]["cardinality"], int(num(t["ROWS_COUNT"])))

    # segment sizes
    tab = defaultdict(lambda: {"data": 0.0, "dict": 0.0, "hier": 0.0, "rel": 0.0, "parts": set(), "segs": set()})
    for s in seg:
        dim, tid, size = s["DIMENSION_NAME"], s["TABLE_ID"], num(s["USED_SIZE"])
        k = kind(tid)
        if k == "data":
            tab[dim]["data"] += size
            tab[dim]["parts"].add(s["TABLE_PARTITION_NUMBER"])
            tab[dim]["segs"].add((s["TABLE_PARTITION_NUMBER"], s["SEGMENT_NUMBER"]))
            if (dim, s["COLUMN_ID"]) in col:
                col[(dim, s["COLUMN_ID"])]["data"] += size
        elif k == "H$":
            tab[dim]["hier"] += size
            key = (dim, tid.split("$")[-1])
            if key in col:
                col[key]["hier"] += size
        elif k == "U$":
            tab[dim]["hier"] += size
        else:
            tab[dim]["rel"] += size
    for c in col.values():
        tab[c["DIMENSION_NAME"]]["dict"] += c["dict"]

    r2 = lambda b: round(b / MB, 2)
    table_rows = sorted(({"DIMENSION_NAME": d, "rows": int(rows_by_table.get(d, 0)), "data_MB": r2(v["data"]), "dict_MB": r2(v["dict"]),
                          "hier_MB": r2(v["hier"]), "rel_MB": r2(v["rel"]), "parts": len(v["parts"]), "segs": len(v["segs"]),
                          "total_MB": r2(v["data"] + v["dict"] + v["hier"] + v["rel"])} for d, v in tab.items()),
                        key=lambda r: -r["total_MB"])
    col_rows = sorted(({"DIMENSION_NAME": c["DIMENSION_NAME"], "ATTRIBUTE_NAME": c["ATTRIBUTE_NAME"], "DATATYPE": c["DATATYPE"], "enc": c["enc"],
                        "cardinality": c["cardinality"], "dict_MB": r2(c["dict"]), "data_MB": r2(c["data"]), "hier_MB": r2(c["hier"]),
                        "total_MB": r2(c["dict"] + c["data"] + c["hier"])} for c in col.values()), key=lambda r: -r["total_MB"])

    for name, rows in (("table_sizes.csv", table_rows), ("column_sizes.csv", col_rows)):
        with open(os.path.join(out, name), "w", encoding="utf-8", newline="") as fp:
            w = csv.DictWriter(fp, fieldnames=list(rows[0].keys()) if rows else [])
            w.writeheader()
            w.writerows(rows)

    total = sum(r["total_MB"] for r in table_rows)
    print(f"model total ~ {total:,.1f} MB in {len(table_rows)} tables, {len(col_rows)} columns")
    print(f"\nTop {a.top} columns by size:")
    for r in col_rows[:a.top]:
        share = r["total_MB"] / total * 100 if total else 0
        print(f"  {r['total_MB']:>9,.1f} MB {share:5.1f}%  card={r['cardinality']:>12,}  {r['enc']:<6} {r['DIMENSION_NAME']}[{r['ATTRIBUTE_NAME']}]")


if __name__ == "__main__":
    main()
