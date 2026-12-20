// Tabular model optimization - Tabular Editor 2/3 C# script TEMPLATE (fill the CONFIG block, then test offline:
//   TabularEditor.exe model.bim -S te_model_changes.template.csx -B after.bim   (twice: the 2nd run must report 0 changes)
// Live: File > Open > From DB -> C# Script -> paste -> F5 -> Ctrl+S, then run the process sequence (encoding and removed
// columns take effect after clearValues + dataOnly).
// Idempotent: a second run changes nothing. 
//
// If an in-house refresh framework builds partitions from a TEMPLATE partition (see patterns/partition-template-frameworks.md): New dated partitions
// may be parsed as text; the framework in that pattern only understood a column-removal step
// named exactly #"Removed Columns". Do not delete or rename the template partitions, and do not rename that step.

// ---------------- switches ----------------
bool A_REMOVE_UNUSED_FACT_COLUMNS = true;   // columns no report, measure used by a report, relationship or sort uses
bool B_VALUE_ENCODING             = true;   // EncodingHint = Value on wide-range integer amounts that are HASH today
bool C_HIDE_FROM_MDX              = true;   // IsAvailableInMDX = false on measure-only fact numeric columns

bool D_REWRITE_MEASURES           = true;   // output-identical versions, proven with tools/Compare-Measures.ps1
bool E_TRIM_DIMENSIONS            = false;  // optional: keep-lists for wide dimensions (decide them with the business first)

int changes = 0;
var log = new System.Text.StringBuilder();
Action<string> L = s => { log.AppendLine(s); };

// Adds  #"Removed Columns" = Table.RemoveColumns(<source step>,{...})  right after the  X = Source{...}[Data]  step
// and re-points the next step (Table.SelectRows) or the final "in" line to it. Same text layout as the framework (LF only).
Func<string, string[], string> AddRemovedColumns = (expr, cols) => {
    if (expr.Contains("#\"Removed Columns\"")) return expr;
    var lines = expr.Replace("\r\n", "\n").Split('\n').ToList();
    int i = lines.FindIndex(l => l.Contains("}[Data]"));
    if (i < 0) throw new Exception("No [Data] step in: " + expr);
    string step = lines[i].Trim().Split('=')[0].Trim();
    bool hasMoreSteps = lines[i].TrimEnd().EndsWith(",");
    if (!hasMoreSteps) lines[i] = lines[i].TrimEnd() + ",";
    string list = string.Join(", ", cols.Select(c => "\"" + c + "\""));
    lines.Insert(i + 1, "    #\"Removed Columns\" = Table.RemoveColumns(" + step + ",{" + list + "})" + (hasMoreSteps ? "," : ""));
    for (int k = i + 2; k < lines.Count; k++) {
        lines[k] = lines[k].Replace("SelectRows(" + step + " ", "SelectRows(#\"Removed Columns\" ")
                           .Replace("SelectRows(" + step + ",", "SelectRows(#\"Removed Columns\",");
        if (lines[k].Trim() == step) lines[k] = "    #\"Removed Columns\"";
    }
    return string.Join("\n", lines);
};

// ---------------- A) unused fact columns ----------------
if (A_REMOVE_UNUSED_FACT_COLUMNS) {
    var remove = new Dictionary<string, string[]> {          // CONFIG: table -> unused columns (from tools/column_usage.py)
        { "fact_sales", new[] { "audit_ts", "legacy_flag" } }
    };
    var dropMeasures = new[] { "Old Ratio" };                // CONFIG: unused measures that reference those columns
    foreach (var t in Model.Tables.Where(t => remove.ContainsKey(t.Name)))
        foreach (var mName in dropMeasures)
            if (t.Measures.Contains(mName)) { t.Measures[mName].Delete(); changes++; L("A  measure deleted: " + t.Name + "[" + mName + "]"); }
    foreach (var kv in remove) {
        var t = Model.Tables.FirstOrDefault(x => x.Name == kv.Key);
        if (t == null) { L("A  TABLE NOT FOUND, skipped: " + kv.Key); continue; }
        var srcCols = new List<string>();
        foreach (var c in kv.Value) {
            if (!t.Columns.Contains(c)) continue;
            srcCols.Add((t.Columns[c] as DataColumn).SourceColumn);
            t.Columns[c].Delete(); changes++; L("A  column deleted: " + t.Name + "[" + c + "]");
        }
        var all = srcCols.ToArray();
        if (all.Length == 0) continue;                          // source names, removed in M with the exact step name #"Removed Columns"
        foreach (var p in t.Partitions.OfType<MPartition>()) {
            var before = p.Expression; var after = AddRemovedColumns(before, all);
            if (after != before) { p.Expression = after; changes++; L("A  M step added: " + t.Name + " / " + p.Name); }
        }
    }
}

// ---------------- B) VALUE encoding ----------------
if (B_VALUE_ENCODING) {
    foreach (var tc in new[] { "fact_sales|amount", "fact_sales|discount" }) {   // CONFIG: table|column
        var t0 = Model.Tables.FirstOrDefault(x => x.Name == tc.Split('|')[0]);
        var c = t0 == null ? null : t0.DataColumns.FirstOrDefault(x => x.Name == tc.Split('|')[1]);
        if (c == null) { L("B  NOT FOUND, skipped: " + tc); continue; }
        if (c.EncodingHint != EncodingHintType.Value) { c.EncodingHint = EncodingHintType.Value; changes++; L("B  EncodingHint=Value: " + tc); }
    }
}

// ---------------- C) IsAvailableInMDX = false ----------------
if (C_HIDE_FROM_MDX) {
    var cols = new List<string> { "fact_sales|amount", "fact_sales|discount", "fact_sales|unit_price" };   // CONFIG: measure-only numeric columns
    foreach (var tc in cols) {
        var t0 = Model.Tables.FirstOrDefault(x => x.Name == tc.Split('|')[0]);
        var c = t0 == null ? null : t0.Columns.FirstOrDefault(x => x.Name == tc.Split('|')[1]);
        if (c == null) { L("C  NOT FOUND, skipped: " + tc); continue; }
        bool usedStructurally = Model.Relationships.Any(r => r.FromColumn == c || r.ToColumn == c)
                                || c.Table.Columns.Any(o => o.SortByColumn == c);
        if (usedStructurally) { L("C  SKIPPED (relationship / sort-by): " + tc); continue; }
        if (c.IsAvailableInMDX) { c.IsAvailableInMDX = false; changes++; L("C  IsAvailableInMDX=false: " + tc); }
    }
}

// ---------------- D) measure rewrites (same results, see README) ----------------
if (D_REWRITE_MEASURES) {
    var v2 = new Dictionary<string, string> {               // CONFIG: measure name -> proven rewrite (patterns/dax-rewrites.md)
        { "Median Daily Orders", @"MEDIANX ( VALUES ( fact_sales[date_id] ), CALCULATE ( DISTINCTCOUNT ( fact_sales[sale_id] ) ) )" },
        { "Net Qty",
@"CALCULATE ( SUM ( fact_sales[qty] ), KEEPFILTERS ( fact_sales[type_id] = 1 ) )
    - CALCULATE ( SUM ( fact_sales[qty] ), KEEPFILTERS ( fact_sales[type_id] <> 1 ) )" }
    };
    foreach (var kv in v2) {
        var m = Model.AllMeasures.FirstOrDefault(x => x.Name == kv.Key);
        if (m == null) { L("D  NOT FOUND, skipped: " + kv.Key); continue; }
        string want = kv.Value.Replace("\r\n", "\n").Trim();
        if (m.Expression.Replace("\r\n", "\n").Trim() != want) { m.Expression = want; changes++; L("D  measure rewritten: " + m.Table.Name + "[" + m.Name + "]"); }
    }
}

// ---------------- E) optional: trim wide dimensions ----------------
if (E_TRIM_DIMENSIONS) {
    var keep = new Dictionary<string, string[]> {             // CONFIG: table -> columns to KEEP (used + sort-by targets + agreed self-service set)
        { "dim_date", new[] { "date_id", "Date", "Year", "MonthNumber", "MonthName", "YearMonth", "DayLag", "MonthLag" } }
    };
    foreach (var kv in keep) {
        var t = Model.Tables.FirstOrDefault(x => x.Name == kv.Key);
        if (t == null) { L("E  TABLE NOT FOUND, skipped: " + kv.Key); continue; }
        foreach (var c in t.DataColumns.ToList())
            if (!kv.Value.Contains(c.Name)) {
                foreach (var o in t.Columns.Where(o => o.SortByColumn == c)) o.SortByColumn = null;
                c.Delete(); changes++;
            }
        foreach (var p in t.Partitions.OfType<MPartition>()) {
            if (p.Expression.Contains("Table.SelectColumns")) continue;
            var lines = p.Expression.Replace("\r\n", "\n").Split('\n').ToList();
            int i = lines.FindIndex(l => l.Contains("}[Data]"));
            string step = lines[i].Trim().Split('=')[0].Trim();
            lines[i] = lines[i].TrimEnd() + ",";
            lines.Insert(i + 1, "    #\"Kept Columns\" = Table.SelectColumns(" + step + ",{" + string.Join(", ", kv.Value.Select(x => "\"" + x + "\"")) + "})");
            int last = lines.FindLastIndex(l => l.Trim() == step);
            lines[last] = "    #\"Kept Columns\"";
            p.Expression = string.Join("\n", lines); changes++;
        }
        L("E  " + t.Name + ": kept " + t.DataColumns.Count() + " columns");
    }
}

L("TOTAL changes: " + changes);
Info(log.ToString());
