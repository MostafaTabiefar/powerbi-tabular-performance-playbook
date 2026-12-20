# DAX rewrites that keep the result and remove the cost

Each rewrite below was proven output-identical with `tools/Compare-Measures.ps1` on a model of about 9M order rows (card, by month, and by day × attribute shapes). The timings are warm-cache client wall clock, in ms. Prove every rewrite again on your own model: semantics depend on blanks and on filters that already exist.

## 1. Median of a per-day aggregate: `MEDIANX(SUMMARIZE(… "x", …))`

```dax
-- before: SUMMARIZE adding a column (deprecated pattern), evaluated in an extra filter context
MEDIANX (
    SUMMARIZE ( fact, fact[date_id], "Daily Orders", DISTINCTCOUNT ( fact[order_id] ) ),
    [Daily Orders]
)
-- after
MEDIANX ( VALUES ( fact[date_id] ), CALCULATE ( DISTINCTCOUNT ( fact[order_id] ) ) )
```
| shape | before | after |
|---|---|---|
| card | 42 | 20 |
| day × attribute | **28,453** | **45** |

The same applies to a measure reference: `MEDIANX(VALUES(fact[date_id]), [New Users])`, which went from 14,855 to 91 ms.

## 2. Signed sum with `IF` inside an iterator

```dax
-- before: IF per row -> CallbackDataID, the formula engine is called for every row
SUMX ( fact, IF ( fact[type_id] = 1, fact[qty], -1 * fact[qty] ) )
-- after: two storage-engine scans
CALCULATE ( SUM ( fact[qty] ), KEEPFILTERS ( fact[type_id] = 1 ) )
    - CALCULATE ( SUM ( fact[qty] ), KEEPFILTERS ( fact[type_id] <> 1 ) )
```
- `KEEPFILTERS` keeps any filter the user already put on `fact[type_id]`, which is what the iterator did.
- A blank `type_id` falls into `<> 1`, the same as in the original.
- Timings: 121 → 42 ms at day grain.

## 3. Value on the last date in context: `MAXX(FILTER(fact, col = MAX(col)), x)`

```dax
-- before: FILTER iterates the whole fact table in the current context
VAR lastPrice = MAXX ( FILTER ( fact, fact[date_id] = MAX ( fact[date_id] ) ), fact[price] )
-- after (MAX inside FILTER had no context transition, so it already was the outer max)
VAR maxDate   = MAX ( fact[date_id] )
VAR lastPrice = CALCULATE ( MAX ( fact[price] ), KEEPFILTERS ( fact[date_id] = maxDate ) )
```
Timings: 309 → 48 ms at day grain, combined with rewrite 2.

## 4. Table filters as CALCULATE or iterator input

```dax
-- before
VAR total = SUMX ( FILTER ( fact, fact[status_id] IN { 3, 4 } ), fact[amount] )
VAR cnt   = COUNTROWS ( FILTER ( fact, fact[status_id] IN { 3, 4 } ) )
-- after: filter the column, not the table
VAR total = CALCULATE ( SUM ( fact[amount] ), KEEPFILTERS ( fact[status_id] IN { 3, 4 } ) )
VAR cnt   = CALCULATE ( COUNTROWS ( fact ), KEEPFILTERS ( fact[status_id] IN { 3, 4 } ) )
```
- The gain is small when the engine already optimizes it (it did here).
- Do it anyway: the result is the same, and the gain is large when the filter is combined with context transition.

## Smells to grep for
| Pattern | Why it hurts |
|---|---|
| `SUMMARIZE(…, "name", expr)` | Extended columns in SUMMARIZE are slow and can return wrong results. Use `ADDCOLUMNS(SUMMARIZE(…), …)` or `VALUES` plus CALCULATE |
| `IF` / `SWITCH` / `IFERROR` inside `SUMX` / `MAXX` / `FILTER` | CallbackDataID |
| `FILTER(<fact table>, …)` | Materializes the table. Filter columns instead |
| `FORMAT(…)` as a measure result | Returns text, so it cannot be sorted, totalled or used for conditional formatting. Use a format string |
| `CONTAINS(selector_table, …)` measure switches | Fine for small tables. Consider field parameters or `SELECTEDVALUE` |
| `ALL(fact)` in a ratio denominator | Scans the full table. Usually `ALL(dim)` or `REMOVEFILTERS(dim[col])` is meant |
| Report-level (thin report) measures repeating model logic | Invisible to model tools. Move them into the model so they can be optimized and tested once |

Sources: [SQLBI: filter columns, not tables](https://www.sqlbi.com/articles/filter-columns-not-tables-in-dax/) · [SQLBI: formula engine and storage engine](https://www.sqlbi.com/articles/formula-engine-and-storage-engine-in-dax/) · [SQLBI: IF/SWITCH optimization](https://www.sqlbi.com/articles/optimizing-if-and-switch-expressions-using-variables/) · [Microsoft: avoid FILTER as a filter argument](https://learn.microsoft.com/en-us/dax/best-practices/dax-avoid-avoid-filter-as-filter-argument)
