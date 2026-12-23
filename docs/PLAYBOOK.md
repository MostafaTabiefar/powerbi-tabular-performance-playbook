# Tabular performance review: the workflow

A repeatable review of a SQL Server Analysis Services Tabular model (2019/2022; Azure AS where noted) and the live-connected reports on top of it. Every step is read-only until the change package is approved (see **Approval gate** below). Each step lists the tool and the output to keep.

Power BI import models (`.pbix` files with their own data) have their own kit: [powerbi-import-performance](../../../../powerbi-import-performance). Most memory and DAX steps here apply to them too.

```
0 scope ─► 1 inventory ─► 2 memory ─► 3 correctness ─► 4 usage ─► 5 queries + DAX ─► 6 processing ─► 6b server ─► 7 change package ─► APPROVAL ─► 8 deploy + verify ─► 9 lessons
```

## 0. Scope and safety
- Get the server, the database, the reports (`.pbix` live-connected to the model) and the refresh mechanism (SQL Agent job, ETL framework, Fabric pipeline). Ask who else queries the model, such as Excel users or other reports.
- Production rule: DMV and DAX queries are fine. Anything that changes the model, the server or its load (TMSL, Tabular Editor save, `ClearCache`, processing, server properties, traces on a shared server) is prepared as a script and run by a human only after approval (see "Approval gate").
- Write dates in the time zone the business uses. `TMSCHEMA_PARTITIONS.RefreshedTime` is UTC.

## 1. Inventory the model
- Script the database to a file: SSMS *Script Database as CREATE*, or TOM `JsonSerializer.SerializeDatabase`. Keep it as a `.bim`; it is your offline test copy and your metadata rollback.
- `python -I tools/model_summary.py model.bim [--full]` lists tables, partitions with their M, columns with type/sort/encoding hints, relationships and roles.
- `python -I tools/model_lint.py model.bim` flags the static traps: unfiltered partitions next to dated ones, overlapping or gapped date ranges, a missing next-period partition, relationship type mismatches, compatibility < 1400, `NOW()` columns, Double sums and DAX smells.
- Confirm the database **name and ID**: TMSL targets the ID, connection strings use the name, and they can differ.
- Look first for:
  - **default `Partition` partitions without a filter next to dated partitions**: a duplication risk; see step 3.
  - **wide dimensions**: a date dimension with 100 columns is common.
  - **live/hot partitions**: who refreshes them?

## 2. Memory (VertiPaq)
- `tools/Export-TabularDmvs.ps1 -Server … -Database … -OutDir dmv`, then `python -I tools/aggregate_sizes.py dmv --top 40`.
- Read each top column as `dict + data + hierarchy`:
  - **dict ≫ data on an integer column**: HASH encoding of a high-cardinality number. `EncodingHint = Value` usually wins; see `patterns/encoding-and-mdx.md`.
  - **large `hier_MB`**: the attribute hierarchy. Use `IsAvailableInMDX = false` if the column is not an Excel axis.
  - **DMV cardinality > `DISTINCTCOUNT()` from DAX**: dictionary bloat from repeated partition reprocessing. Fix it with `refresh type: defragment`, or a clear and reload.

## 3. Correctness (always before tuning)
- Rows per partition: sum `RECORDS_COUNT` of the `RowNumber` column per `PARTITION_NAME` in `segments.csv`. Check:
  - **an unfiltered partition whose rows equal the sum of the dated ones**: every row is loaded twice.
  - **a partition whose `RefreshedTime` is months old** next to hourly ones: probably stale.
- In DAX, compare `COUNTROWS(fact)` with `DISTINCTCOUNT(fact[key])`. Find the duplicated keys and their dates.
- Reconcile with the source: group by month in SQL and in DAX (`SUMMARIZECOLUMNS` over the date dimension). Compare count, sum of amount, and sum of a status id (a cheap checksum for "status changed but partition not reprocessed").
- Referential integrity: `CALCULATE(COUNTROWS(fact), ISBLANK(dim[key]))` per relationship.

## 4. Usage: what do the reports really use?
- Unzip each `.pbix` (it is a zip). `python -I tools/report_field_usage.py <extracted_dir> ... --out usage.json` walks `Report/Layout` (UTF-16 JSON, with JSON strings nested inside), resolves query aliases and collects report-level measures.
- `python -I tools/column_usage.py model.bim usage.json --sizes dmv/column_sizes.csv` marks each column USED or UNUSED, with the reason and the MB. It follows measure dependencies transitively, including report-level measures, and keeps relationship keys, sort-by columns and hierarchy levels.
- `python -I tools/report_filters.py <report.pbix> ... --model model.bim` shows, per fact table, which filter every visual applies (report, page and visual level, including visuals that read the fact through measures stored in other tables). That filter and the used columns define the fact's **source view** (`patterns/cube-source-views.md`).
- "Unused" is only as good as the list of consumers. Before deleting columns, trace the server for a week or two (`QueryEnd` events on the database, grouped by application and user), or keep the column and only hide it.

## 5. Queries and DAX
- Find what is slow for users, not what looks slow: capture Query End + VertiPaq SE Query End for a normal busy day (`templates/xevents_query_trace.template.xmla`, approval needed on a shared server), export it and run `python -I tools/trace_queries.py <export> --out out/trace`. It ranks queries, query shapes and measures by duration with the SE/FE split and a likely cause per query. `docs/TRACING.md` has the capture, export and the signal → cause table.
- Then rank the measures that those queries use by how suspicious they are:
  - `MEDIANX(SUMMARIZE(…, "x", …))`
  - `SUMX(fact, IF(…))`
  - `FILTER(fact, …)` as a CALCULATE argument or iterator input
  - `MAXX(FILTER(fact, col = MAX(col)))`
  - text results (`FORMAT`) in measures that only need a format string
- Rewrite them using `patterns/dax-rewrites.md`. Prove every rewrite with `tools/Compare-Measures.ps1`: it runs `DEFINE MEASURE` queries in the shapes the visuals use (card, by month, by day × attribute) and compares the result sets regardless of row order. Accept only `same_result = True` on every shape.
- Use the visual grain for the test. Here, the slow medians were fine at month level and took 25 s at day × asset.

## 6. Processing
- Time the refresh: a Progress Report trace of one scheduled refresh (`templates/xevents_processing_trace.template.xmla`), then `python -I tools/trace_processing.py <export> --max-parallelism N`. It gives the window and its phases, every partition and table, the peak parallelism and hints (source-bound, critical path, serial loading, long post-load). Without a trace, rebuild the timeline from `RefreshedTime` per partition.
- Read the refresh job or ETL framework code:
  - **what is refreshed every run**: every dimension? whole tables?
  - **how many TMSL commands**: each one adds its own recalc.
  - **how new partitions are created**: is there a template partition, and does the framework parse its M?
- Measure durations from the trace or the job logs. Prioritize by total time per day, not per run.
- Processing order and parallelism: one `sequence`, clearValues → dataOnly → one calculate, `maxParallelism` set from the measured source and memory limits. Partition design: `patterns/partition-template-frameworks.md` and [tabular-model-toolkit, patterns/partitioning.md](../../../../tabular-model-toolkit/blob/main/patterns/partitioning.md).

## 6b. Server
- Record the instance's memory limits, paging policy, thread pools, `SchedulingBehavior`, `QueryMemoryLimit`, version/CU and what else runs on the host. Compare them with the model size, the refresh peak and the concurrency seen in the query trace. `docs/SERVER-CONFIG.md` is the checklist, with sources. Server changes affect every database on the instance: they go into their own change package for the server owner.

## 7. Change package
Use the same layout every time. Fill in the templates in `templates/`.

| File | Content |
|---|---|
| `00_backup.json` | TMSL backup (`.abf`) |
| `01_model_changes.csx` | Tabular Editor script with one switch per section: remove columns, encoding hints, IsAvailableInMDX, measure rewrites, optional dimension trims. It must be **idempotent**: `tools/Test-TeScript.ps1` runs it twice on the offline `.bim` and requires 0 changes on the second run |
| `02_process.json` | One `sequence` (one transaction): `clearValues` on the changed tables → `dataOnly` on named partitions → one `calculate` |
| `03_check_sums.dax` | Totals before and after. Write down the expected after-values up front; a known duplicate fix changes them by a known amount |
| `README.md` | From `templates/change_package.template.md`: what, why, expected gain, measured evidence, risk, rollback, run order, approval |

## Approval gate

Nothing in a change package runs until the owner approves it. The agent prepares; a human decides and runs.

1. **One package per change** (or per group that must ship together), from `templates/change_package.template.md`: **what** (object and change), **why** (the evidence that shows the problem), **expected gain** (the metric, its measured before value and the expected after value), **measured evidence** that it is safe, **risk** (blast radius) and a **rollback** script or exact steps.
2. **DAX changes pass `tools/Compare-Measures.ps1` first**: `same_result = True` on every query shape the visuals use, including the finest grain. No identical result, no approval request.
3. **Model scripts pass `tools/Test-TeScript.ps1`** on the offline `.bim`: N changes, then 0.
4. **Who approves:** the model owner for model and DAX changes; the server owner as well for server settings, traces on a shared server and processing outside the normal window.
5. **What needs approval** (agent stops and asks):

| Change | Approval |
|---|---|
| Measure rewrite with identical results | to deploy (testing it as `DEFINE MEASURE` needs none) |
| Query shape: grain, filters, blank handling, formats | yes: it changes what users see |
| Model: columns, types, encoding, relationships, partitions, roles | yes |
| Processing, refresh, `ClearCache`, deploy, restore, synchronize | yes, and a human runs it |
| Server properties, traces, restarts | yes, server owner |

6. **Record the decision** in the package (approver, date, conditions). A rejected package stays in the review folder with the reason.

## 8. Deploy and verify
- After approval, a human runs the package right after a scheduled refresh, with the next one paused.
- Re-export the DMVs: check the new encodings (`COLUMN_ENCODING` 2 = VALUE) and the total size against the estimate. Then run the check sums.
- Re-run `Compare-Measures.ps1` or the slowest visual queries and record the before and after numbers.

## 9. Lessons
Add every non-obvious finding to `docs/LESSONS.md` (generic wording, no names), and promote a lesson to the checklist or a pattern once it has repeated.
