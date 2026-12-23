# Tracing SSAS Tabular: slow queries and slow processing

How to capture what the server really does, export it, and rank it with the two parsers in `tools/`.
Applies to SQL Server Analysis Services 2016–2022 Tabular and Azure Analysis Services (Extended Events are not
available on Fabric/Power BI Premium). Event IDs, names and columns are from Microsoft Learn (links at the end).

**Starting a trace on a shared server is a change that needs approval** (see `docs/PLAYBOOK.md`, "Approval gate").
Overhead is low with the events below, but the trace writes files on the server and its owner should know.
A DAX Studio Server Timings trace of *your own* test query on a test copy needs no approval.

## 1. What to capture

| Purpose | Events (ID) | Key columns | Parser |
|---|---|---|---|
| Slow queries, SE/FE split | Query End (10), VertiPaq SE Query End (83), VertiPaq SE Query Cache Match (85) | Duration, CPUTime, EventSubclass (Query End: 0 MDX, 3 DAX; SE: 0 scan, 1 tabular query, 10/11 internal), TextData, SPID, StartTime, EndTime, DatabaseName | `tools/trace_queries.py` |
| Refresh timing | Progress Report End (6), Progress Report Error (8), Command End (16) | EventSubclass, ObjectPath, ObjectName, Duration, CPUTime, IntegerData (rows), StartTime, EndTime | `tools/trace_processing.py` |
| Who uses which columns (before deleting) | Query End, grouped by ApplicationName and database | TextData | `tools/trace_queries.py` measures/shapes output |

Do **not** add Query Subcube Verbose (12) or Get Data From Cache (61) on production: Microsoft marks them as having a
"negative impact on performance". Do not capture user names you do not need; the parsers ignore them.

## 2. Capture

**Extended Events (recommended):** fill `templates/xevents_query_trace.template.xmla` or
`templates/xevents_processing_trace.template.xmla` and run it in an SSMS XMLA window, or build the same session in
SSMS (*Management > Extended Events > Sessions > New Session*) and compare the generated script with the template.
Target `event_file` (`.xel`). Stop the session with the `Delete` block at the end of the template.
- Queries: run it during the busy hours of a normal day, or while someone clicks through the slow report.
- Processing: start it just before a scheduled refresh, stop it right after.

**SQL Server Profiler (legacy, still works):** new trace on the Analysis Services instance, select the same events
and columns, then *File > Save As > Trace XML File*. Profiler is deprecated for the database engine; for Analysis
Services Microsoft documents both Profiler and XEvents.

**One query on a test copy:** DAX Studio *Server Timings* gives the same SE/FE split interactively
(the `te query --trace` command of the Tabular Editor CLI is an optional alternative, see `docs/agent-tooling.md`).

## 3. Export (documented methods only)

| You have | Do | Feed the parser |
|---|---|---|
| `.xel` file(s) | Copy them off the server. Open in SSMS (*File > Open > File*, or drag in), then *Extended Events > Export to > CSV File* | the `.csv` |
| `.xel` on a machine with a SQL Server **database engine** | `SELECT CAST(event_data AS xml) FROM sys.fn_xe_file_target_read_file('C:\x\*.xel', NULL, NULL, NULL)`, save the XML values inside one `<events>` root | the `.xml` (format verified on synthetic files only; reading an Analysis Services `.xel` this way is **unverified**) |
| Profiler trace | *File > Save As > Trace XML File* | the `.xml` |

Exports contain query text, which can include filter values (customer names, amounts). Treat them like model files:
keep them in `traces/` or `out/` (git-ignored) and never paste them into public issues.

## 4. Rank slow queries

```powershell
python -I tools\trace_queries.py .\traces\queries.csv --top 20 --database Sales --out .\out\trace
```

For each query: duration, CPU, **SE time** (union of the SE scan intervals, so parallel scans are not double counted;
internal scans 10/11 are excluded because they run inside a user scan), **FE time** (= duration − SE time), FE %,
number of SE queries, SE cache hits, `CallbackDataID` scans and the largest estimated SE result. Queries that differ only
in literals share a **shape** id; shapes are ranked by total time, which is what users feel. Measures are ranked by the
total time of the queries that reference them (a heuristic: a query that references three measures counts for all three).

### Trace signal → likely cause

Adapted from Microsoft `skills-for-fabric`, `semantic-model-authoring/references/optimize-performance.md`
(MIT, © Microsoft Corporation) and the semantic-link-labs DAX rubric; thresholds are rules of thumb, not engine limits.

| Signal | Likely cause | First thing to try (then prove with Compare-Measures.ps1) |
|---|---|---|
| FE ≥ 70% of the duration | row-by-row work in the formula engine: context transition per row, iterating at a finer grain than needed | iterate the needed grain (`VALUES(col)`), variables, `patterns/dax-rewrites.md` |
| `CallbackDataID` in SE text | FE called from inside a scan: `IF`, `DIVIDE`, `SWITCH` inside an iterator | move the condition into a filter (`KEEPFILTERS`), precompute in a variable |
| ≥ 10 SE queries for one DAX query | fusion failed; sibling measures or branches scan separately | share filters, reduce `SWITCH` branches, calculation groups with care |
| SE returns far more rows than the result (large estimated size) | filtering whole tables instead of columns; a large intermediate table materialized | filter columns not tables, `TREATAS` instead of `FILTER`/`INTERSECT` |
| Few clean SE queries that are still slow | data layout: column cardinality, data types, relationship on a high-cardinality key | `docs/CHECKLIST.md` B/C: encoding, split columns, smaller keys |
| Expensive distinct count | `DISTINCTCOUNT` on a high-cardinality column | `COUNTROWS` when the key is unique by design |
| Fast alone, slow at busy hours | concurrency: CPU pressure, long queries blocking short ones | `docs/SERVER-CONFIG.md`: SchedulingBehavior, QueryMemoryLimit, scale-out |

Treat every rewrite chosen from a signal as a hypothesis. Measure warm and cold separately, repeat runs, compare medians,
and keep the result set: a faster version with different numbers is a regression.

## 5. Time a refresh

```powershell
python -I tools\trace_processing.py .\traces\refresh.csv --max-parallelism 4 --out .\out\refresh
```

It reports the refresh window and its phases (data load, post-load: hierarchies, relationships and calculations, commit),
every partition (duration, rows, rows/s, ExecuteSQL vs ReadData time, compression) and every table, the peak number of
partitions read at the same time, and hints. Partitions are the objects that have a ReadData (17) event; their table is
the last element of ObjectPath.

| What you see | Usually means | Where to look |
|---|---|---|
| ExecuteSQL (25) is a large part of ReadData (17) | the source query is slow to answer: the view, its indexes, folding, locks | `patterns/cube-source-views.md`; the source server's own tools |
| one partition is most of the window | the critical path; everything waits for it | split it by date, refresh closed periods less often |
| peak concurrent reads = 1 with many partitions | serial processing: `maxParallelism` 1, one TMSL command per table, or refresh types in an order that breaks parallelism | `templates/process_sequence.template.json` |
| peak = maxParallelism and the source has headroom | the limit, not the source, is the bottleneck | raise `maxParallelism` step by step, watch memory |
| long post-load phase | calculated columns/tables, many attribute hierarchies, a full `calculate` on a large database | `IsAvailableInMDX = false`, move calculated columns to the source |
| Progress Report Error | a failing partition; tuning comes later | the error text |

**Processing guidance (all changes go through the approval gate):**
- `maxParallelism` in a TMSL `sequence` caps the threads of the `refresh` operations inside it; the default is as much
  parallelism as possible. For the best parallelism, order the refreshes as clearValues → dataOnly → calculate/full;
  "any variation on this will break parallelism" (Microsoft Learn, Sequence command).
- Lower `maxParallelism` when the **source** or **memory** is the bottleneck, not to make the refresh "gentler" in general.
- Partition big facts by an immutable date, refresh only open periods, process data then one `calculate`. Design rules and
  traps: [tabular-model-toolkit, patterns/partitioning.md](../../../../tabular-model-toolkit/blob/main/patterns/partitioning.md)
  and `patterns/partition-template-frameworks.md` here.
- Processing needs memory for the old and the new copy of what is processed; see `docs/SERVER-CONFIG.md`.

## Sources
- [Monitor Analysis Services with SQL Server Extended Events](https://learn.microsoft.com/en-us/analysis-services/instances/monitor-analysis-services-with-sql-server-extended-events) (XMLA shape, event_file, commonly used events)
- [Queries Events Data Columns](https://learn.microsoft.com/en-us/analysis-services/trace-events/queries-events-data-columns) (Query End = 10, subclasses)
- [Query Processing Events Data Columns](https://learn.microsoft.com/en-us/analysis-services/trace-events/query-processing-events-data-columns) (VertiPaq SE Query End = 83, Cache Match = 85, costly events)
- [Progress Reports Data Columns](https://learn.microsoft.com/en-us/analysis-services/trace-events/progress-reports-data-columns) (Progress Report End = 6, subclass list)
- [View event data in SSMS / export](https://learn.microsoft.com/en-us/sql/relational-databases/extended-events/advanced-viewing-of-target-data-from-extended-events-in-sql-server)
- [Sequence command (TMSL)](https://learn.microsoft.com/en-us/analysis-services/tmsl/sequence-command-tmsl) (maxParallelism, refresh order)
- [DAX Studio Server Timings](https://daxstudio.org/docs/features/traces/server-timings-trace/)
- [microsoft/skills-for-fabric optimize-performance.md](https://github.com/microsoft/skills-for-fabric/blob/main/plugins/powerbi-authoring/skills/semantic-model-authoring/references/optimize-performance.md) (MIT)
