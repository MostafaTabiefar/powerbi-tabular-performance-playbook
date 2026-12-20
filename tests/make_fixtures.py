"""Builds the synthetic fixtures used by test_tools.py (a 3-table sales model and a live-connected report layout)."""
import json, os
here = os.path.dirname(os.path.abspath(__file__))
fx = os.path.join(here, "fixtures")
model = {"name": "DemoSales", "compatibilityLevel": 1500, "model": {
  "tables": [
    {"name": "fact_sales", "columns": [
        {"name": "sale_id", "dataType": "int64", "sourceColumn": "sale_id"},
        {"name": "date_id", "dataType": "int64", "sourceColumn": "date_id"},
        {"name": "customer_id", "dataType": "int64", "sourceColumn": "customer_id"},
        {"name": "amount", "dataType": "int64", "sourceColumn": "amount"},
        {"name": "discount", "dataType": "int64", "sourceColumn": "discount"},
        {"name": "audit_ts", "dataType": "dateTime", "sourceColumn": "audit_ts"}],
     "measures": [
        {"name": "Total Amount", "expression": "SUM ( fact_sales[amount] )"},
        {"name": "Net Amount", "expression": "[Total Amount] - SUM ( fact_sales[discount] )"},
        {"name": "Orders", "expression": "DISTINCTCOUNT ( 'fact_sales'[sale_id] )"},
        {"name": "Old Ratio", "expression": "DIVIDE ( [Total Amount], 1 ) // unused"}],
     "partitions": [{"name": "Partition", "source": {"type": "m", "expression": "let\n    Source = #\"SQL/dw;db\",\n    sales = Source{[Schema=\"dbo\",Item=\"fact_sales\"]}[Data]\nin\n    sales"}}]},
    {"name": "dim_date", "columns": [
        {"name": "date_id", "dataType": "int64", "sourceColumn": "date_id"},
        {"name": "month_name", "dataType": "string", "sourceColumn": "month_name", "sortByColumn": "month_no"},
        {"name": "month_no", "dataType": "int64", "sourceColumn": "month_no"},
        {"name": "week_name", "dataType": "string", "sourceColumn": "week_name"},
        {"name": "DayLag", "dataType": "int64", "sourceColumn": "DayLag"}]},
    {"name": "dim_customer", "columns": [
        {"name": "customer_id", "dataType": "int64", "sourceColumn": "customer_id"},
        {"name": "segment", "dataType": "string", "sourceColumn": "segment"},
        {"name": "email_hash", "dataType": "string", "sourceColumn": "email_hash"}]}],
  "relationships": [
    {"name": "r1", "fromTable": "fact_sales", "fromColumn": "date_id", "toTable": "dim_date", "toColumn": "date_id"},
    {"name": "r2", "fromTable": "fact_sales", "fromColumn": "customer_id", "toTable": "dim_customer", "toColumn": "customer_id"}]}}
json.dump(model, open(os.path.join(fx, "demo_model.bim"), "w", encoding="utf-8"), indent=1)

def col(alias, prop): return {"Column": {"Expression": {"SourceRef": {"Source": alias}}, "Property": prop}}
def mea(alias, prop): return {"Measure": {"Expression": {"SourceRef": {"Source": alias}}, "Property": prop}}
query = {"Version": 2, "From": [{"Name": "d", "Entity": "dim_date", "Type": 0}, {"Name": "f", "Entity": "fact_sales", "Type": 0}],
         "Select": [dict(col("d", "month_name"), Name="dim_date.month_name"), dict(mea("f", "Net Amount"), Name="fact_sales.Net Amount"),
                    dict(mea("f", "Today Orders"), Name="fact_sales.Today Orders")]}
visual = {"config": json.dumps({"singleVisual": {"visualType": "columnChart", "prototypeQuery": query}})}
slicer = {"config": json.dumps({"singleVisual": {"visualType": "slicer", "prototypeQuery": {"Version": 2,
          "From": [{"Name": "c", "Entity": "dim_customer", "Type": 0}], "Select": [dict(col("c", "SEGMENT"), Name="dim_customer.segment")]}}})}
report_measures = [{"name": "fact_sales", "measures": [
    {"name": "Today Orders", "expression": "CALCULATE ( [Orders], dim_date[DayLag] = 0 )"},
    {"name": "Unused Report Measure", "expression": "SUM ( fact_sales[audit_ts] )"}]}]
layout = {"config": json.dumps({"modelExtensions": [{"name": "extension", "entities": report_measures}]}),
          "sections": [{"displayName": "Overview", "visualContainers": [visual, slicer]}]}
raw = json.dumps(layout).encode("utf-16-le")
open(os.path.join(fx, "demo_report", "Report", "Layout"), "wb").write(raw)
print("fixtures written")
