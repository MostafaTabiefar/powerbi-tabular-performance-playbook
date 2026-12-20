# One source view per fact: only the columns and rows the reports can show

**Rule:** every fact table in the cube reads a view made for the cube, for example `<schema>.vw_cube_<fact name>`. The view returns
- only the columns the model keeps,
- only the rows that some visual can show.

It does not read the whole table and then drop columns in Power Query (`Table.RemoveColumns`).

## Why

| Read table + `Removed Columns` in M | View made for the cube |
|---|---|
| The unused columns are still read on the SQL side and sent over the wire. Whether M folds the removal into SQL depends on the M. | The SQL is exactly the columns and rows needed, with no folding guesswork. |
| Partitions carry a long M step that every new partition must copy. Frameworks that string-parse M make this brittle (`partition-template-frameworks.md`). | Short M: `Source{[Schema=…,Item=…]}[Data]`, plus the framework's date filter. |
| Rows no visual shows still take memory (dictionary and segments) and processing time. | Fewer rows: smaller dictionaries, faster processing, faster scans. |
| What the cube depends on is hidden in M. | The contract is visible in the database. A DBA can see it, review it, and add an index for it. |

## How to decide the columns
1. Run `tools/report_field_usage.py` and `tools/column_usage.py`. Keep the columns that are `USED`: by a visual, by a measure a visual uses (followed transitively), as a relationship key, as a sort-by column, or as a hierarchy level.
2. Keep the **partition column** the refresh framework filters on, even if no report uses it.
3. Keep the **relationship keys to dimensions the refresh job processes by name.** Removing a dimension table or its key can break a job that refreshes a fixed list of tables. Remove those only together with the job's configuration.
4. Use the same column names and types the model columns use today (`sourceColumn`). Then the model only needs new partition M, not column changes.

## How to decide the row filters
Run `tools/report_filters.py <reports> --model model.bim`. For each fact it lists:
- **CANDIDATE**: a column that *every* visual reading the fact filters with an IN list (report-level, page-level or visual-level filters). The view keeps the union of the allowed values.
- **not possible**: the visuals that do not filter that column. One unfiltered "Total" card is enough to rule out a row filter.
- **CHECK**: measures that remove filters (`ALL`, `REMOVEFILTERS`, `ALLEXCEPT`, `ALLSELECTED`, `CROSSFILTER`). Rows removed from the source can change their results, so review each one.

Then check by hand:
- **A visual "reads" a fact through measures too.** A measure stored in table A can read table B. The tool follows measure references; a quick eye-check of the result is still worth it.
- **Cumulative measures need all history.** Balances, assets under management and running totals rule out a date filter even if every page shows only the last 30 days.
- **The gain must be real.** Removing 5 rows of 9 million is not worth a contract. Removing 32% of the largest table is.
- **Filter by key, not by display name.** Verify that the key-to-name mapping is the same in the dimension the reports use. Names can differ in trailing spaces between the database and the model.
- **Prove it with the model:** `CALCULATE(COUNTROWS(fact), <the report filter>)` on the current cube must equal `COUNT(*)` of the view.
- **"Never shown" holds only for the reports you parsed.** Excel users and other reports may need other rows: trace first (`QueryEnd` per database), or skip the row filter.

## Dimensions: only the members the facts can reference
A dimension that loads the whole catalog for a fact that uses a fraction of it is often the largest table in the model.
- Seen once: a product dimension of e.g. 23M rows (about three quarters of the model, mostly the name column's dictionary) behind a fact that referenced e.g. 180K products. A slicer listing product names took e.g. 16 s on first open and 2–3 s on repeats. A single-direction relationship does **not** shrink the slicer's list, and a Top N on the chart does not help the slicer.
- Scope the dimension view to the keys of the fact views that relate to it:
  ```sql
  CREATE VIEW <schema>.vw_cube_dim_product AS
  SELECT p.product_id, p.product_name, p.category_id             -- the same columns, names and types as today
  FROM <schema>.dim_product AS p
  WHERE EXISTS (SELECT 1 FROM <schema>.vw_cube_fact_sales AS f WHERE f.product_id = p.product_id);
  ```
  - `EXISTS`, not a join: a join multiplies members when the fact has several rows per key.
  - If the fact view has a coverage start, write it as a fixed literal (`WHERE date_id >= 20220101`), never `GETDATE()`-relative, and the dimension inherits it through `EXISTS`.
  - Include **every** fact that relates to the dimension (read the live relationships), not every table with a similarly named column.
- **This changes meaning.** Catalog browsing, "products with no sales" lists, Excel users and blank-member behaviour all lose the unreferenced members. Agree on it with the report owners. A same grand total does not prove the same behaviour.
- **Refresh order:** process the fact and the dimension in the same `sequence`. A fact row whose key arrived after the dimension was processed lands on the blank member.
- Validate before creating: rows = distinct keys, 0 NULL keys, 0 fact keys without a member, and all kept attributes identical to the source (`EXCEPT` both ways).
- Estimate the size proportionally only as a scenario. Name length, cardinality and encoding decide the real result; measure after processing.

## How to index the source for the partition queries
- The cube sends one query per partition: `SELECT <view columns> FROM view WHERE <partition date> >= X AND < Y`. An incremental refresh usually touches only the current period.
- **Measure what one period is.** At ~20% of the table, a plain index on the date costs one key lookup per row, so the optimizer scans the whole clustered index. Every partition then reads the whole table.
  - Measured once: 175K and 148K pages, the whole tables, for one season each.
- **Build a covering index:** key = partition date column; INCLUDE = the other columns of the view. The clustered key comes along automatically. Use the same compression as the table and `ONLINE = ON` on Enterprise.
  - If an index on the same key already exists, widen it with `DROP_EXISTING` and keep its name. Look for exact duplicates on the same key (`sys.dm_db_index_usage_stats`) and drop them.
  - Search the code for index hints first: `sys.sql_modules LIKE '%index name%'` in every database that has ETL code.
- **Avoid filtered indexes on tables loaded by ETL.** DML from a session with `QUOTED_IDENTIFIER` or ANSI options off fails with error 1934. Put the status column in INCLUDE instead.
- Measure before and after: `SET STATISTICS IO ON` on the period query, assigning every column to a variable so nothing is returned.
  - Measured once: 175K -> 9.6K and 148K -> 9.6K pages per season; indexes of 324 MB and 283 MB.
  - Reads are the reliable number. Elapsed time in that test is CPU-bound and can rise when the plan turns serial; judge time on the partition process itself.
- `DROP INDEX` with `ONLINE = ON` is only valid for a clustered index. Drop a nonclustered index plainly, under `SET LOCK_TIMEOUT`.

## How to switch the model
- Use `templates/te_switch_to_views.template.csx` (idempotent). It rewrites every partition's M to read the view.
  - Template partitions get only `Source` → view.
  - Dated partitions get the framework's own date-filter text, with each partition's existing range.
  - It refuses to touch a table (BLOCKED) if a model column is not returned by the view, if a dated partition has no recognizable filter, or if a column to delete is still referenced.
- Simulate the framework on the new template (`templates/framework_parse_simulation.example.sql`). The generated M for a future partition must be the same text the script wrote for the existing ones.
- Process into a side-by-side copy and compare (`templates/compare_databases.template.ps1`). Checks that include the removed rows are expected to differ; the same checks under the report's own filter must match.

## Template
`templates/cube_source_view.template.sql`
