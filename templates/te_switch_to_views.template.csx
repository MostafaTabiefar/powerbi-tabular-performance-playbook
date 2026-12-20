// Tabular Editor 2 script: point fact partitions at cube source views (patterns/cube-source-views.md).
// Run only after the views exist. Idempotent: a second run reports "TOTAL changes: 0".
//
// - Template partition ("Partition") and single-partition tables get:  Source -> view, nothing else.
// - Dated partitions keep their own range and get the date-filter text your framework writes for new partitions.
//   Adjust DatedM() to the exact text YOUR framework generates (compare with templates/framework_parse_simulation.example.sql).
// - A table is left untouched (BLOCKED) if a model column is not returned by its view, a dated partition has no
//   recognizable range filter, or a column to delete is still used.
// Offline test: TabularEditor.exe model.bim -S this.csx -B after.bim (twice).

// ---------------- CONFIG ----------------
var DS = "<data source name>";            // as in Source = #"<data source name>"
var SCHEMA = "<schema>";
var TEMPLATE_PARTITION = "Partition";
var specs = new List<Tuple<string, string, string[], string[]>> {
    //            cube table      view                      columns the view returns                        columns to delete from the model
    Tuple.Create("fact_sales", "vw_cube_fact_sales", new[] { "sale_id", "date_id", "customer_id", "amount", "discount" }, new[] { "audit_ts" }),
};
// ----------------------------------------

Func<string, string, string> TemplateM = (step, src) =>
    "let\n    Source = #\"" + DS + "\",\n    " + step + " = " + src + "\nin\n    " + step;
Func<string, string, string, string, string, string> DatedM = (step, src, col, from, to) =>
    "let\n Source = #\"" + DS + "\",\n " + step + " = " + src + ",\n    #\"Filtered Rows1\" = Table.SelectRows(" + step +
    " ,each [" + col + "]>=" + from + " and\n[" + col + "]<" + to + "  ) \nin\n    #\"Filtered Rows1\"";
var rx = new System.Text.RegularExpressions.Regex(@"\[(\w+)\]\s*>=\s*(\d+)\s*and\s*\[\w+\]\s*<\s*(\d+)");

var log = new System.Text.StringBuilder();
int changes = 0;
foreach (var s in specs) {
    string tn = s.Item1, view = s.Item2; var viewCols = new HashSet<string>(s.Item3); var drop = new HashSet<string>(s.Item4);
    if (!Model.Tables.Contains(tn)) { log.AppendLine("NOT FOUND table " + tn); continue; }
    var t = Model.Tables[tn];
    var blocked = new List<string>();
    foreach (var c in t.Columns.OfType<DataColumn>())
        if (!drop.Contains(c.Name) && !viewCols.Contains(c.SourceColumn))
            blocked.Add("model column " + c.Name + " (source " + c.SourceColumn + ") is not returned by " + view);
    foreach (var name in drop) {
        if (!t.Columns.Contains(name)) continue;
        var c = t.Columns[name];
        if (c.ReferencedBy.Count > 0) blocked.Add(name + " is referenced by " + c.ReferencedBy.Count + " object(s), e.g. " + c.ReferencedBy.First().ToString());
        if (c.UsedInRelationships.Any()) blocked.Add(name + " is used in a relationship");
        if (c.UsedInHierarchies.Any()) blocked.Add(name + " is used in a hierarchy");
        if (c.UsedInSortBy.Any()) blocked.Add(name + " is the sort-by of another column");
    }
    var step = SCHEMA + "_" + view;
    var src = "Source{[Schema=\"" + SCHEMA + "\",Item=\"" + view + "\"]}[Data]";
    var newM = new Dictionary<MPartition, string>();
    foreach (var p in t.Partitions.OfType<MPartition>()) {
        var old = p.Expression.Replace("\r\n", "\n");
        var m = rx.Match(old);
        string nw;
        if (p.Name == TEMPLATE_PARTITION || t.Partitions.Count == 1) {
            if (m.Success) { blocked.Add("partition " + p.Name + " is the template but has a range filter"); continue; }
            nw = TemplateM(step, src);
        } else {
            if (!m.Success) { blocked.Add("partition " + p.Name + " has no recognizable range filter"); continue; }
            if (!viewCols.Contains(m.Groups[1].Value)) { blocked.Add("partition " + p.Name + " filters on " + m.Groups[1].Value + ", not returned by the view"); continue; }
            nw = DatedM(step, src, m.Groups[1].Value, m.Groups[2].Value, m.Groups[3].Value);
        }
        if (old != nw) newM[p] = nw;
    }
    if (blocked.Count > 0) {
        log.AppendLine("BLOCKED " + tn + " (nothing changed in this table):");
        foreach (var b in blocked) log.AppendLine("   - " + b);
        continue;
    }
    foreach (var kv in newM) { kv.Key.Expression = kv.Value; changes++; log.AppendLine("M -> " + view + ": " + tn + " / " + kv.Key.Name); }
    foreach (var name in drop) {
        if (!t.Columns.Contains(name)) continue;
        t.Columns[name].Delete(); changes++; log.AppendLine("column deleted: " + tn + "[" + name + "]");
    }
}
log.AppendLine("TOTAL changes: " + changes);
Info(log.ToString());
