"""End-to-end test on synthetic fixtures: report_field_usage.py -> column_usage.py.  python -I tests/test_tools.py"""
import csv, json, os, subprocess, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__)); root = os.path.dirname(here); fx = os.path.join(here, "fixtures")
out = tempfile.mkdtemp()
run = lambda *a: subprocess.run([sys.executable, "-I", *a], check=True, capture_output=True, text=True).stdout
usage = os.path.join(out, "usage.json")
run(os.path.join(root, "tools", "report_field_usage.py"), os.path.join(fx, "demo_report"), "--out", usage)
u = json.load(open(usage, encoding="utf-8"))["demo_report"]
fields = {(f["table"], f["field"], f["kind"]) for f in u["fields"]}
assert ("dim_date", "month_name", "Column") in fields, fields
assert ("fact_sales", "Net Amount", "Measure") in fields
assert ("dim_customer", "SEGMENT", "Column") in fields          # alias resolved; case kept as written
assert {m["name"] for m in u["report_measures"]} == {"Today Orders", "Unused Report Measure"}
print(run(os.path.join(root, "tools", "column_usage.py"), os.path.join(fx, "demo_model.bim"), usage, "--out", out))
v = {(r["table"], r["column"]): r for r in csv.DictReader(open(os.path.join(out, "column_usage.csv"), encoding="utf-8-sig"))}
expect = {
    ("fact_sales", "amount"): "USED",            # [Net Amount] -> [Total Amount] -> amount (transitive)
    ("fact_sales", "discount"): "USED",
    ("fact_sales", "sale_id"): "USED",           # report measure Today Orders -> model measure [Orders] ('quoted' table)
    ("dim_date", "DayLag"): "USED",              # used only inside a report-level measure
    ("dim_date", "month_no"): "USED",            # sort-by of a used column
    ("dim_customer", "segment"): "USED",         # case-insensitive match (report wrote SEGMENT)
    ("fact_sales", "date_id"): "USED",           # relationship key
    ("dim_date", "week_name"): "UNUSED",
    ("dim_customer", "email_hash"): "UNUSED",
    ("fact_sales", "audit_ts"): "UNUSED",        # only in a report measure no visual uses
}
bad = {k: (v[k]["verdict"], e) for k, e in expect.items() if v[k]["verdict"] != e}
assert not bad, bad
m = {r["measure"]: r for r in csv.DictReader(open(os.path.join(out, "measure_usage.csv"), encoding="utf-8-sig"))}
assert m["Old Ratio"]["used_by"] == "" and m["Total Amount"]["used_by"] == "demo_report"
# report_filters.py: a filter every visual applies (on a related dim) is a candidate; one that a visual lacks is not
def flt(entity, prop, vals, neg=False):
    cond = {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": prop}}],
                   "Values": [[{"Literal": {"Value": f"'{x}'"}}] for x in vals]}}
    if neg: cond = {"Not": {"Expression": cond}}
    return {"name": prop, "type": "Categorical", "filter": {"Version": 2, "From": [{"Name": "d", "Entity": entity, "Type": 0}],
            "Where": [{"Condition": cond}]}}
def vis(measure, filters=()):
    q = {"Version": 2, "From": [{"Name": "f", "Entity": "fact_sales", "Type": 0}],
         "Select": [{"Measure": {"Expression": {"SourceRef": {"Source": "f"}}, "Property": measure}, "Name": "x"}]}
    return {"config": json.dumps({"singleVisual": {"visualType": "card", "prototypeQuery": q}}), "filters": json.dumps(list(filters))}
lay = {"config": "{}", "filters": "[]", "sections": [
    {"displayName": "A", "filters": json.dumps([flt("dim_customer", "segment", ["retail"])]),
     "visualContainers": [vis("Net Amount", [flt("dim_date", "month_name", ["Jan"])])]},
    {"displayName": "B", "filters": "[]",
     "visualContainers": [vis("Total Amount", [flt("dim_customer", "segment", ["retail", "vip"])])]}]}
rdir = os.path.join(out, "filters_report", "Report"); os.makedirs(rdir)
open(os.path.join(rdir, "Layout"), "wb").write(json.dumps(lay).encode("utf-16-le"))
fj = os.path.join(out, "filters.json")
run(os.path.join(root, "tools", "report_filters.py"), os.path.dirname(rdir), "--model", os.path.join(fx, "demo_model.bim"),
    "--facts", "fact_sales", "--json", fj)
r = json.load(open(fj, encoding="utf-8"))["facts"]["fact_sales"]
assert r["visuals"] == 2, r
assert r["candidate_view_filters"] == [{"column": "dim_customer[segment]", "keep_values": ["retail", "vip"]}], r
assert "dim_date[month_name]" in r["not_possible_because_unfiltered_visuals"], r
print("OK: report_filters")
# model_lint.py: template, overlap (inclusive BETWEEN), gap, horizon, type mismatch, compat, NOW(), DAX smells
def mpart(n, cond):
    return {"name": n, "source": {"type": "query", "query": "SELECT order_id, date_id, amount FROM dbo.fact_orders" + (" WHERE " + cond if cond else "")}}
lint_model = {"name": "LintDemo", "compatibilityLevel": 1200, "model": {
    "tables": [
        {"name": "fact_orders", "columns": [
            {"name": "order_id", "dataType": "int64", "sourceColumn": "order_id"},
            {"name": "customer_id", "dataType": "int64", "sourceColumn": "customer_id"},
            {"name": "amount", "dataType": "double", "sourceColumn": "amount", "encodingHint": "Value"},
            {"name": "loaded_at", "dataType": "dateTime", "type": "calculated", "expression": "NOW()"}],
         "measures": [
            {"name": "Median Orders", "expression": "MEDIANX ( SUMMARIZE ( fact_orders, fact_orders[date_id], \"n\", DISTINCTCOUNT ( fact_orders[order_id] ) ), [n] )"},
            {"name": "Signed", "expression": "SUMX ( fact_orders, IF ( fact_orders[amount] > 0, 1, -1 ) )"}],
         "partitions": [mpart("Partition", ""),
                        mpart("2025 Q1", "date_id BETWEEN 20250101 AND 20250331"),
                        mpart("2025 Q2", "date_id >= 20250331 AND date_id < 20250701"),
                        mpart("2025 Q4", "date_id >= 20251001 AND date_id < 20260101")]},
        {"name": "dim_customer", "columns": [{"name": "customer_id", "dataType": "string", "sourceColumn": "customer_id"}]}],
    "relationships": [{"name": "r", "fromTable": "fact_orders", "fromColumn": "customer_id", "toTable": "dim_customer", "toColumn": "customer_id",
                       "crossFilteringBehavior": "bothDirections"}]}}
lint_dir = os.path.join(out, "lint"); os.makedirs(lint_dir)
json.dump(lint_model, open(os.path.join(lint_dir, "lint_demo.bim"), "w", encoding="utf-8"))
lj = os.path.join(out, "lint.json")
run(os.path.join(root, "tools", "model_lint.py"), lint_dir, "--today", "20251215", "--json", lj)
got = {(x["check"], x["severity"]) for x in json.load(open(lj, encoding="utf-8"))["findings"]}
for want in [("PART_TEMPLATE", "warn"), ("PART_OVERLAP", "warn"), ("PART_GAP", "info"), ("PART_HORIZON", "warn"), ("REL_TYPE", "warn"),
             ("REL_BIDI", "info"), ("COMPAT_HINT", "error"), ("CALC_NOW", "info"), ("COL_DOUBLE", "info"),
             ("DAX_SUMMARIZE_EXT", "warn"), ("DAX_IF_ITERATOR", "info")]:
    assert want in got, (want, got)
lint_full = json.load(open(lj, encoding="utf-8"))["findings"]
assert [x["message"] for x in lint_full if x["check"] == "PART_OVERLAP"] == ["ranges overlap from 20250331 to 20250331"], lint_full
assert [x["message"] for x in lint_full if x["check"] == "PART_GAP"] == ["no partition holds 20250701 .. 20250930"], lint_full
print("OK: model_lint")
print("OK: all assertions passed")
