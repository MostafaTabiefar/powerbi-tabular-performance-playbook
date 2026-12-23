# Tabular performance checklist

This is a condensed checklist for SQL Server Analysis Services Tabular (2019/2022, compat 1500–1600; Azure AS where noted). Power BI import models (`.pbix`) have their own kit, [powerbi-import-performance](../../../../powerbi-import-performance); the memory and DAX items below apply to them too. Every item links to its source; `docs/references.md` has the full source list. Items marked 🧪 were confirmed on a real model (see `LESSONS.md`).

## A. Correctness first
- [ ] 🧪 Rows per partition: no unfiltered partition duplicating the dated ones. `COUNTROWS(fact) = DISTINCTCOUNT(fact[key])`. → `patterns/partition-template-frameworks.md`
- [ ] 🧪 Every partition's `RefreshedTime` matches the refresh cadence (no forgotten live partitions).
- [ ] 🧪 Monthly totals reconcile with the source: count, sum of amount, sum of status id.
- [ ] Referential integrity: blank members on the one side per relationship (`ISBLANK(dim[key])`).
- [ ] 🧪 Freshness per fact: `MAX(date)` vs the expected latency. Recent partition metadata does not mean recent data.
- [ ] 🧪 Duplicate checks use a key that is really unique. An always-NULL column has `DISTINCTCOUNT = 1`.
- [ ] 🧪 Database name and ID confirmed; scripts target the ID, connections the name.

## B. Memory and columns
- [ ] Find the expensive columns with VertiPaq Analyzer or `tools/aggregate_sizes.py`, splitting each into dict, data and hierarchy. [SQLBI VertiPaq Analyzer](https://www.sqlbi.com/articles/data-model-size-with-vertipaq-analyzer/)
- [ ] 🧪 Remove columns no report, measure, relationship, sort-by or hierarchy uses. Check other consumers first with a server trace. [MS data reduction](https://learn.microsoft.com/en-us/power-bi/guidance/import-modeling-data-reduction)
- [ ] 🧪 **One source view per fact** (`<schema>.vw_cube_<fact>`) that returns only the columns the model keeps and only the rows a visual can show. Don't read the table and then drop columns in M. Find row filters that every visual applies with `tools/report_filters.py`. → `patterns/cube-source-views.md` · [MS data reduction](https://learn.microsoft.com/en-us/power-bi/guidance/import-modeling-data-reduction) · [MS query folding](https://learn.microsoft.com/en-us/power-query/query-folding-basics)
- [ ] Split or round high-cardinality columns: datetime into date + time, time to the minute, IDs into parts if they are not used for DISTINCTCOUNT. [SQLBI high cardinality](https://www.sqlbi.com/articles/optimizing-high-cardinality-columns-in-vertipaq/)
- [ ] 🧪 `EncodingHint = Value` on wide-range integer amounts that are HASH today, **only if max − min < 2³²**; otherwise split hi/lo. Estimate first; it takes effect after clear + reload. → `patterns/encoding-and-mdx.md`
- [ ] 🧪 `IsAvailableInMDX = false` on measure-only numeric columns that are not relationship keys, sort-by targets, hierarchy levels or Excel axes. [SQLBI](https://docs.sqlbi.com/dax-internals/optimization-notes/isavailableinmdx-property) · [Chris Webb](https://blog.crossjoin.co.uk/2018/07/02/isavailableinmdx-ssas-tabular/)
- [ ] 🧪 DMV cardinality ≈ DAX `DISTINCTCOUNT`; otherwise defragment. [MS TMSL refresh](https://learn.microsoft.com/en-us/analysis-services/tmsl/refresh-command-tmsl)
- [ ] Data types: Int64 for keys and money in the smallest unit; Fixed Decimal for ≤ 4 decimals (watch for overflow on sums); avoid Double. [SQLBI numeric types](https://www.sqlbi.com/articles/choosing-numeric-data-types-in-dax/)
- [ ] Compute columns in SQL or M, not in DAX calculated columns. [SQLBI](https://www.sqlbi.com/articles/comparing-dax-calculated-columns-with-power-query-computed-columns/)
- [ ] 🧪 Scope oversized dimensions to the keys their facts reference (`EXISTS` over the fact views), once the report owners accept the change in meaning. → `patterns/cube-source-views.md`
- [ ] 🧪 Huge storage cardinality vs `DISTINCTCOUNT` (or above the row count): run `defragment` alone first and measure.
- [ ] Trim wide dimensions (date and time dimensions with 30–100 attributes) to what reports use plus a deliberate self-service set.

## C. Relationships and model design
- [ ] 🧪 Relationship columns have the same data type on both sides (`tools/model_lint.py` REL_TYPE).
- [ ] Star schema, one-to-many, single direction. Use bidirectional only with a reason and on low-cardinality keys. [MS bidirectional](https://learn.microsoft.com/en-us/power-bi/guidance/relationships-bidirectional-filtering)
- [ ] Relationship cost grows with the cardinality of the one side: watch above 200k and be careful above several million. [SQLBI relationships](https://www.sqlbi.com/articles/costs-of-relationships-in-dax/)
- [ ] No implicit measures in reports. Move logic that repeats across reports from report-level measures into the model.
- [ ] Run the Best Practice Analyzer rules (performance category). [MS BPA rules](https://github.com/microsoft/Analysis-Services/tree/master/BestPracticeRules) · [TE BPA rules](https://github.com/TabularEditor/BestPracticeRules)

## D. Partitions and processing
- [ ] Partition big facts by an **immutable** date. A status-change date moves rows between partitions. → `patterns/partition-template-frameworks.md`
- [ ] 🧪 Partition ranges are half-open, with no overlaps, no gaps, and next period's partitions created before the boundary (`tools/model_lint.py`). → `patterns/partition-template-frameworks.md`
- [ ] 🧪 Before clearing a loaded template, count the source rows outside every dated range.
- [ ] Use as few partitions as needed. Segments hold about 8M rows by default on SSAS (DefaultSegmentRowCount). [MS partitions](https://learn.microsoft.com/en-us/analysis-services/tabular-models/partitions-ssas-tabular)
- [ ] Refresh `dataOnly` on the changed partitions and the changed dimensions only, then one `calculate`, all in one `sequence`. Avoid one TMSL per table, each with its own recalc. [MS sequence](https://learn.microsoft.com/en-us/analysis-services/tmsl/sequence-command-tmsl) · [MS process](https://learn.microsoft.com/en-us/analysis-services/tabular-models/process-database-table-or-partition-analysis-services)
- [ ] 🧪 Never refresh a table whose template partition is unfiltered. Name the partitions.
- [ ] Throttle with `maxParallelism` when the source is the bottleneck. [MS parallel processing](https://learn.microsoft.com/en-us/archive/blogs/analysisservices/parallel-partition-processing-available-for-tabular-models-in-sql-server-2016-preview)
- [ ] Time every partition from a Progress Report End trace (`tools/trace_processing.py`): window, phases, ExecuteSQL vs ReadData, peak parallelism. → `docs/TRACING.md` · [MS progress report events](https://learn.microsoft.com/en-us/analysis-services/trace-events/progress-reports-data-columns)
- [ ] Refresh order clearValues → dataOnly → calculate inside one `sequence`; any other order breaks parallelism. [MS sequence](https://learn.microsoft.com/en-us/analysis-services/tmsl/sequence-command-tmsl)
- [ ] Visualize the refresh (job graph or timeline from `RefreshedTime`) before changing it. [Chris Webb job graphs](https://blog.crossjoin.co.uk/2024/01/07/visualising-power-bi-import-mode-refresh-job-graphs/) · [Phil Seamark](https://dax.tips/2021/02/15/visualise-your-power-bi-refresh/)

## E. DAX
- [ ] Start from a trace of real use: Query End + VertiPaq SE Query End, ranked by total time per query shape (`tools/trace_queries.py`), not from the measures that look slow. → `docs/TRACING.md` · [MS XEvents for AS](https://learn.microsoft.com/en-us/analysis-services/instances/monitor-analysis-services-with-sql-server-extended-events) · [MS query events](https://learn.microsoft.com/en-us/analysis-services/trace-events/query-processing-events-data-columns)
- [ ] No Query Subcube Verbose or Get Data From Cache events in production traces (documented performance impact). [MS query events](https://learn.microsoft.com/en-us/analysis-services/trace-events/query-processing-events-data-columns)
- [ ] Triage with Server Timings: FE-bound (≥ 70% FE) means rewrite the DAX; SE-bound means cardinality or volume; ≥ 10 SE queries means fusion failed. [DAX Studio](https://daxstudio.org/docs/features/traces/server-timings-trace/) · [semantic-link-labs rubric](https://github.com/microsoft/semantic-link-labs)
- [ ] Remove CallbackDataID causes: `IF` / `IFERROR` / `SWITCH` inside iterators. [SQLBI FE/SE](https://www.sqlbi.com/articles/formula-engine-and-storage-engine-in-dax/) · [SQLBI IF/SWITCH](https://www.sqlbi.com/articles/optimizing-if-and-switch-expressions-using-variables/)
- [ ] Filter columns, not tables. [SQLBI](https://www.sqlbi.com/articles/filter-columns-not-tables-in-dax/) · [MS](https://learn.microsoft.com/en-us/dax/best-practices/dax-avoid-avoid-filter-as-filter-argument)
- [ ] 🧪 No `SUMMARIZE` with extended columns inside `MEDIANX`, `AVERAGEX` and similar. → `patterns/dax-rewrites.md`
- [ ] DISTINCTCOUNT on very high-cardinality columns is expensive. Consider `COUNTROWS` when the key is unique by design. [SQLBI DISTINCTCOUNT](https://www.sqlbi.com/articles/analyzing-distinctcount-performance-in-dax/)
- [ ] 🧪 Prove rewrites at the visual grain, output-identical (`tools/Compare-Measures.ps1`).

## F. Reports (live connect)
- [ ] Fewer visuals per page; Top N on table visuals; no `+ 0` to force zero rows.
- [ ] Return numbers from measures and format them with format strings, not `FORMAT()`.
- [ ] Excel pivots: switch off subtotals and grand totals you don't need. [Chris Webb](https://blog.crossjoin.co.uk/2019/10/27/excel-pivottable-query-performance-with-analysis-services-power-pivot-and-power-bi-revisited)

## G. Server (SSAS)
Full checklist with defaults per version: `docs/SERVER-CONFIG.md`.
- [ ] Set the memory limits deliberately (`TotalMemoryLimit`, `HardMemoryLimit`, `VertiPaqPagingPolicy`). Processing needs headroom for the old and new copy of what is processed. [MS memory properties](https://learn.microsoft.com/en-us/analysis-services/server-properties/memory-properties) · [SQLBI memory settings](https://www.sqlbi.com/articles/memory-settings-in-tabular-instances-of-analysis-services/)
- [ ] `VertiPaqMemoryLimit` (default 60) caps the dictionaries locked during processing; `VertiPaqPagingPolicy` 1 (SSAS default) pages instead of failing. Choose deliberately. [MS memory properties](https://learn.microsoft.com/en-us/analysis-services/server-properties/memory-properties)
- [ ] `QueryMemoryLimit`: SSAS 2019 limits DAX memory spools only; 2022+ with `ResourceTrackingEnabled` all DAX/MDX query memory. [MS memory properties](https://learn.microsoft.com/en-us/analysis-services/server-properties/memory-properties)
- [ ] Thread pools: leave the defaults unless counters show queued work with idle CPU; `IOProcess`/`PerNumaNode` are multidimensional only. [MS thread pools](https://learn.microsoft.com/en-us/analysis-services/server-properties/thread-pool-properties)
- [ ] Separate processing from querying when refresh hurts users: Azure AS scale-out (up to 7 replicas, separate processing server), on-premises Synchronize Database to query instances. [MS AAS scale-out](https://learn.microsoft.com/en-us/azure/analysis-services/analysis-services-scale-out) · [MS synchronize](https://learn.microsoft.com/en-us/analysis-services/multidimensional-models/synchronize-analysis-services-databases)
- [ ] For many concurrent users, use short-query bias (`ThreadPool\SchedulingBehavior`: 0 FIFO is the SSAS 2019 default, 3 the 2022+ default; restart needed) and set `QueryMemoryLimit`. [MS query interleaving](https://learn.microsoft.com/en-us/analysis-services/tabular-models/query-interleaving)

## H. Measuring
- [ ] Baseline before and after: model MB from DMVs, the refresh duration from job logs, and the slowest visual queries (warm and cold).
- [ ] Compare medians over several runs, change one thing at a time, and record the numbers in the change README.
- [ ] Every change goes through the approval gate: change package with what, why, expected gain, measured evidence, risk and rollback; DAX only with `same_result = True`. → `docs/PLAYBOOK.md` · [MS skills-for-fabric optimize-performance (MIT)](https://github.com/microsoft/skills-for-fabric/blob/main/plugins/powerbi-authoring/skills/semantic-model-authoring/references/optimize-performance.md)
