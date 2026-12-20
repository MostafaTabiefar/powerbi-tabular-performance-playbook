# Lessons learned (living log)

Each entry comes from a real model review and is written generically: no company, server, database or person names. Newest first. When a lesson repeats, promote it to `CHECKLIST.md` or a file in `patterns/` and link it here.

Format: `### YYYY-MM-DD: short title`, followed by **Seen**, **Why**, **Do**, and **Evidence** (numbers that made it convincing).

---

### 2026-12-15: DAX folklore checked on a 2M-row synthetic table (SSAS 2022)
- **`MEDIANX` counts blank rows, `AVERAGEX` skips them.** Rewriting `SUMMARIZE(fact, …)` to `VALUES(dim_date[date])` changed 41 of 60 cells, because days without facts became blank rows. **Do:** iterate the *fact's* date column: `MEDIANX(VALUES(fact[date]), …)`.
- **`DIVIDE` per row is the expensive one:** 1,352 ms against 214 ms for `/` on a card, 2.1x to 6.3x over three shapes. Filter the zeros, then use `/`.
- **A simple `IF` in `SUMX` was not slower** than two `CALCULATE`s (94 / 84 ms card, 714 / 738 ms by day x type). Measure before applying rewrite 2 of `patterns/dax-rewrites.md`; its gain depends on the model and the engine version.
- **A measure reference per fact row:** 34,000 ms against 71 ms for the plain sum.

### 2026-12-08: Lessons from four more reviews (generic summary)
- **Extreme dictionary bloat.** Seen: two Double forecast columns took about 80% of a model over 140 GB. Their storage cardinality was 28–55× the DAX `DISTINCTCOUNT`, and larger than the table's row count, which proves stale entries. **Do:** offer `defragment` as a first, separate, low-change step: it does not re-read the source and must not change any check sum. Measure afterwards. Proportional savings estimates are scenarios, not predictions.
- **Double money columns on a big model.** Seen: dozens of Double amount columns with dictionaries of tens of GB. Fixed Decimal was not an option because a single column's SUM (~3×10¹⁵) exceeded its ~9.2×10¹⁴ limit. **Do:** `ROUND` + `BIGINT` in the source view, Int64 in the model, and an expected check-sum tolerance of at most rows × 0.5 unit. A data type change leaves the table unqueryable from the metadata save until its full reload, so it needs a maintenance window.
- **IsAvailableInMDX at scale.** About 100 sum-only numeric fact columns held e.g. 7 GB of attribute hierarchies on a ~130 GB model. Keep relationship keys, sort-by targets, hierarchy levels, `*_id` / `*_code` / flag and date columns, and put high-cardinality IDs behind a switch.
- **Compatibility 1200** has no `EncodingHint`. Several older models in one estate were at 1200. Upgrading is its own decision. Don't ship hints that will be ignored (`tools/model_lint.py` reports it).
- **Oversized dimension behind a slicer.** → `patterns/cube-source-views.md` ("Dimensions: only the members the facts can reference").
- **Template partitions: rows ≠ values.** → `patterns/partition-template-frameworks.md`, Edge 1. A template in one table had 2 rows more than its dated partitions. A blind `clearValues` would have deleted them.
- **Inclusive ranges, re-cut boundaries, missing horizon, name ≠ ID, framework counters.** → `patterns/partition-template-frameworks.md`, Edges 5–6. A static lint across one estate's 120+ model scripts found overlapping and gapped ranges, unfiltered templates and relationship type mismatches (int64 key → string key) in live models.
- **Freshness is the max date, not RefreshedTime.** Seen: a partition's metadata was recent, but two facts' data had stopped months (and years) earlier because their ETL config was disabled, and visuals still read them. **Do:** per fact, `MAX(date)` vs the expected latency; read the framework's active/inactive flags.
- **Reconciliation pitfalls.** An inactive relationship makes a calendar-grouped check use the *other* date: filter the fact's own date column. `COUNTROWS` over an empty set is BLANK while SQL returns 0. A calculated column `= NOW()` is the processing time, not a source watermark.
- **Comparing results.** Hash typed, full-precision values with SHA256, plus the row count. BLANK ≠ 0. Allow a tolerance only on Double sums (for example `max(1, |old| × 1e-12)`) and write it down. Never round to 4 decimals to accept a DAX rewrite. Two rewrites that matched on cards differed on the monthly shape and were rejected. Use a timeout (for example 90 s): a baseline that does not finish is "not measured", not a win (`tools/Compare-Measures.ps1`).
- **Timing words.** A first run without a cache clear is "first observed", not "cold". Client wall clock includes result transfer. For refresh durations, pair runs at the same scheduled time on the day before and after a change; load differs by time of day.
- **Tooling:** the TE2 CLI `-B` save failed on a model whose name and ID differed only by case. Workaround: append a few lines to the script that serialize the TOM database with `JsonSerializer.SerializeDatabase` to the output path (`tools/Test-TeScript.ps1` does it).

### 2026-12-07: Check compatibility and numeric type before recommending encoding hints
- **Seen:** a legacy query-partition model had two Double forecast columns consuming most of its memory. Storage cardinality was many times the actual DISTINCTCOUNT, with dictionaries retaining values from repeated processing.
- **Do:** separate dictionary, segment and hierarchy bytes; compare storage cardinality with current DAX distinct values. Consider defragmentation independently of schema changes. EncodingHint requires compatibility 1400 or higher and is not a drop-in fix for a 1200 model. Do not change monetary precision or compatibility as an incidental optimization.
- **Evidence:** retain raw storage DMVs, current distinct-count queries, and explicitly qualified estimates. Measure reclamation only after a separately approved operation.

### 2026-12-07: A report parser needs explicit fact coverage and protected calculated dependencies
- **Seen:** a parser's default fact selection matched names starting with `fact` and omitted `vw_fact` tables. A simple unused-column matrix also omitted dependencies of calculated columns and persisted legacy report references.
- **Do:** pass the complete fact list, supplement report usage with server calculation dependencies, preserve existing formula/security/relationship/sort/hierarchy dependencies, and report unresolved references separately. Compile source projections and future partition filters without creating views; this establishes schema compatibility, not data equivalence. Test comparison tooling against itself and label that result separately from validation of the optimized model.
- **Do:** retain template metadata, identify each skipped template by name, and preserve the model's compatibility and SQL-versus-M partition type. A future whole-table refresh can repopulate an empty template.

### 2026-12-06: Integer money columns were 70% of the model because of HASH encoding
- **Seen:** 5 Int64 amount columns (in a currency with large unit values) took 1.6 GB of a 2.3 GB model. The engine had chosen HASH encoding: the dictionary was 4–10× the data.
- **Why:** with millions of distinct, widely spread values, the engine's sampling picks HASH. A HASH dictionary for Int64 costs about 35–45 bytes per distinct value.
- **Do:** `EncodingHint = Value` on additive amount columns. Estimate before changing: `rows × ceil(log2(max − min + 1)) / 8` bytes. The hint takes effect only after the column is emptied and reloaded (`clearValues` + `dataOnly`).
- **Evidence:** 411 → ~83 MB (37 bits), 359 → ~40 MB (36 bits), 184 → ~34 MB (30 bits) estimated. → `patterns/encoding-and-mdx.md`

### 2026-12-06: The dictionary grows with every partition reprocess
- **Seen:** the DMV cardinality of several fact columns was 23–37% higher than `DISTINCTCOUNT()` in DAX. The current partition was reprocessed every hour, and values that no longer existed stayed in the dictionary.
- **Do:** compare the DMV cardinality with DAX `DISTINCTCOUNT` for the top columns. Schedule `refresh type: defragment` (for example monthly) on tables with frequently reprocessed partitions.

### 2026-12-06: An unfiltered "template" partition can silently double a table
- **Seen:** an ETL framework creates dated partitions from a template partition named `Partition` whose M has no filter. A SQL Agent step refreshed the *whole table* every hour, so the template loaded every row a second time. Sums doubled; DISTINCTCOUNT measures hid the problem.
- **Do:**
  - Check rows per partition. If one partition's rows equal the sum of the others, that is the smoking gun.
  - Never refresh a templated table as a table; name the partitions.
  - Do **not** delete the template: the framework needs it. Fix the job, then `clearValues` the template.
- → `patterns/partition-template-frameworks.md`

### 2026-12-06: Read the framework before changing partition M
- **Seen:** the framework builds new partitions by *string-parsing* the template's M. It splits on `\nin\n`, assumes LF line endings, and only recognizes a column-removal step named exactly `#"Removed Columns"`.
- **Do:**
  - Remove columns with that exact step name, in the template and in every existing partition.
  - Simulate the framework's parsing on the new template (a read-only string script) and check the M it would generate for next season.
  - Existing partitions are not regenerated; only new ones are.

### 2026-12-06: A stopped "live" partition leaves stale duplicates forever
- **Seen:** a near-real-time partition returned `order_id > MAX(order_id)` of the warehouse table. Its refresh step was silently skipped for 5 months, so the 1,663 orders it held were also in the regular partition. The amount for that month was overstated and some orders were counted under two statuses.
- **Do:**
  - Compare each partition's `RefreshedTime` with the refresh cadence.
  - If the process might be switched back on, `clearValues` the partition instead of deleting it.
  - A live partition must be refreshed after every load of the main partition; otherwise the overlap returns.

### 2026-12-06: MEDIANX over SUMMARIZE is the classic hidden 25-second visual
- **Seen:** `MEDIANX(SUMMARIZE(fact, fact[date], "x", DISTINCTCOUNT(fact[id])), [x])` ran in 40 ms on a card and 25–28 s on a day × attribute visual.
- **Do:** `MEDIANX(VALUES(fact[date]), CALCULATE(DISTINCTCOUNT(fact[id])))`. It gave the same results on every shape and took 45 ms.
- **Evidence:** 28,453 → 45 ms, 24,175 → 52 ms, 14,855 → 91 ms (warm, same results). → `patterns/dax-rewrites.md`

### 2026-12-06: Test DAX rewrites at the grain the visual uses
- **Seen:** at card and month level the slow and the fast versions looked the same. Only the day-level shape showed the 600× gap.
- **Do:** give every pair at least 3 shapes (card, by month, by day × attribute) and compare results regardless of row order.

### 2026-12-06: Validate on a side-by-side copy, not in place
- **Seen:** the owner wanted to process and compare the optimized model themselves before replacing production.
- **Do:**
  1. Export the *current* definition from the server (TE CLI: `TabularEditor.exe "server" "db" -B live.bim`; no script on the server connection).
  2. Diff it against the last export after normalizing volatile metadata. Expressions can be a string or a line array, and there are timestamps and `RowNumber-…` columns. Only real changes should remain.
  3. Apply the change script offline (`live.bim -S changes.csx -B optimized.bim`). Run it twice; the second run must report 0 changes.
  4. Generate the deploy script with `-D server newDb -C -P -S -R -M -X out.json` (`-X` writes the script and does not deploy). Change `createOrReplace` to **`create`** so it can never overwrite an existing database. Execute it, read the definition back and diff against the file (expected: 0 differences). All partitions should be `NoData`.
  5. Ship a process script that **skips template partitions**: "Process Database" on a templated model doubles the facts.
  6. Ship a read-only comparison script that runs the same checks on both databases. Limit it to closed days (`date_id < today`), because production keeps loading.
  7. Self-test the comparison script by pointing both sides at production: every row must say OK.
- **Replacing:** applying the same script to the original database keeps its name, ID, roles, report connections and the partitions the ETL framework created since. Renaming the copy loses those. Drop the copy afterwards to free memory.
- → `templates/compare_databases.template.ps1`

### 2026-12-07: Measured result of one review (side-by-side copy, closed days identical)
- **Memory:** 2,325 → 1,184.5 MB (−49%). Largest fact 1,451 → 613 MB (−58%), from dropped columns plus VALUE encoding on two amounts. Payments fact 750 → 447 MB (−40%), from the source-view status filter (−32% rows).
- **Estimate vs. reality:** the estimate was about −71%. The gap is two 36-bit money columns that stayed HASH (see the next lesson). Estimate VALUE encoding only for columns whose range fits in 32 bits.
- **Speed:** a day × attribute visual with two medians took 79–85 s on the original. On the copy it took 14 s cold (just processed) and 0.1 s warm.
- **Processing:** the whole copy, processed from the views (templates skipped), took under 2 minutes.
- **Correctness:** 30 of 31 checks equal; the 31st is the intended difference (rows removed by the view filter). All 36 months equal.

### 2026-12-07: EncodingHint=Value is ignored when the range needs more than 32 bits
- **Seen:** `order_commission_fee` (range 0 … 873M, 29.7 bits) and `order_vat_amount` (26.4 bits) became VALUE. `order_total_amount` and `payment_amount` (0 … 65 billion, 35.9 bits) stayed HASH with a 320 MB dictionary each. Only 8,699 of 9.4M rows were above 2³².
- **Do:**
  - Compute `LOG2(MAX - MIN + 1)` per candidate column before estimating.
  - Above 32 bits, split the column into hi/lo parts in the source view and rewrite the measures.
  - Or ask whether the few huge values are real (test or outlier rows).

### 2026-12-07: People will press "Process Database" on the copy
- **Seen:** the side-by-side copy was processed as a whole the morning after it was created. Every template partition loaded the full source and all three facts were exactly doubled (rows = 2 × distinct keys). The comparison would have shown every number ×2.
- **Do:**
  - Make the process script start with `clearValues` on the template partitions. Then the same script both fixes a wrong process and loads correctly.
  - Before comparing, check `COUNTROWS(fact) = DISTINCTCOUNT(fact[key])` on both sides.
  - Change an already processed copy **incrementally** (TOM: set `MPartitionSource.Expression`, remove columns, `SaveChanges()`), not with `createOrReplace` of the database. Dry-run it, refuse any other database name, and rerun to see 0 changes.
  - Check the original's `StructureModifiedTime` afterwards to prove it was not touched.

### 2026-12-07: A filter on every visual belongs in the source view
- **Seen:**
  - The facts read whole tables (or a wide view) and dropped columns with `Table.RemoveColumns`.
  - Of the 2 visuals that read the payments fact, both filtered `status IN (succeeded, processing)`. 32% of the largest fact's rows were never shown.
  - Filters on the other facts were not universal: one "Total requests" card had no status filter; one ratio measure reached the orders fact from a page with no status filter.
- **Do:**
  - One view per fact with only the used columns, the partition column and the filter every visual applies (`patterns/cube-source-views.md`). Run `tools/report_filters.py` and read its CHECK list (measures that remove filters).
  - Prove the filter on the current cube: `CALCULATE(COUNTROWS(fact), <report filter>)` = `COUNT(*)` of the view (here 12,868,607 = 12,868,607).
  - Filter by key. The status name had trailing spaces in the database but not in the model.
  - Keep keys to dimensions the refresh job processes by name: dropping the dimension would break the job.
  - Rewrite every partition (template and dated) to read the view, in the framework's own text. The simulated next partition must be the same text.
  - After the switch, checks over all rows differ by design. Compare under the report's own filter.

### 2026-12-07: A covering index on the partition date cuts reads 15-18x; measure time the way the cube reads
- A season was ~20% of each fact. Without a covering index, every partition query scanned the whole clustered index.
- Covering index (key = partition date, INCLUDE = the other view columns, PAGE compression, ONLINE):
  - orders: 175,529 -> 9,623 logical reads (18x); index 324 MB (estimate 400 MB). An existing plain date index was widened with `DROP_EXISTING`, and an exact duplicate (329 MB, 2 seeks) was dropped: the table got smaller overall.
  - payment: 147,548 -> 9,559 logical reads (15x); index 283 MB (estimate 415 MB).
  - The builds took seconds to a minute each on 9-19M rows.
- **Time is not reads.** With fewer pages the plan went serial (scan count 1 instead of 7). A test that assigns every column to variables is CPU-bound, and it got slower (orders 2.8 s -> 8.2 s, on a busy server). Compare time on the cube's own partition process, which reads one stream per partition, not with a variable-assignment test.
- **`DROP INDEX ... WITH (ONLINE = ON)` works only for a clustered index** (Msg 3745). Dropping a nonclustered index is a metadata change: use `SET LOCK_TIMEOUT` so it does not wait behind (and block) a running load. Run DDL scripts with `sqlcmd -b`, so the first error stops the rest.
- An index covers only the view it was built for. The old view with more columns still scans the table until the cube switches to the new view.

### 2026-12-06: Tooling gotchas
- **DMV SELECT** (`$SYSTEM.TMSCHEMA_*`) has no `GROUP BY`; aggregate client-side.
- **Execution policy:** `powershell -Command "& .\x.ps1"` can be blocked; call the script from an already-running PowerShell session or use `-ExecutionPolicy Bypass` for that process only.
- **ADOMD.NET from SSMS 21/22:** `Add-Type -Path` fails with ReflectionTypeLoadException; use `[Reflection.Assembly]::LoadFrom()`.
- **DAX variable names** must not collide with function names: `VAR lastDate` is a syntax error (LASTDATE).
- **sqlcmd:** `-W` and `-h` are both incompatible with `-y 0` (needed for long text). Pass long literals by generating the `.sql` file, not via `-v` (quotes break it).
- **`.pbix` Layout** is UTF-16LE JSON, and most of its interesting content is JSON *inside strings* (`config`, `filters`, `query`). Report-level measures sit in `config.modelExtensions`.
- **Python on Windows:** run with `-I`, and `sys.stdout.reconfigure(encoding="utf-8")` before printing non-Latin text.

### 2026-12-07: Cached archive data and retired empty partitions need a snapshot-preserving copy

- A model can contain hundreds of millions of cached archive rows even though its original SQL object is no longer readable. A BIM/create-only package copies metadata, not that data. Check the actual source endpoint and resolved server identity before recommending a full rebuild; distinguish missing objects from inaccessible objects.
- Use a human-run backup/restore to a separate catalog when cached data must survive. Apply metadata edits incrementally, and verify preserved partition rows, states and refresh timestamps before refreshing anything. Stop if an unavailable-source table loses its cache.
- Empty historical partitions may intentionally be inactive and NoData. A full reload can silently introduce years of history and alter report results. Compare partition predicates, source history and active process configuration; exclude those partitions explicitly.
- When the baseline template is already empty, named dataOnly refreshes need no blanket table-level clearValues. Preserve the baseline unloaded states. Template repair after an accidental full process is a separate recovery operation.
- Keep calculated tables out of dataOnly and calculate at the end. If an optional source-view change also affects a previously unchanged table, include that table in the optional refresh list.
- Store a fresh restored-copy baseline, fail on drift, and keep consumer validation, source-snapshot reconciliation and measured memory improvements separate from offline metadata checks.