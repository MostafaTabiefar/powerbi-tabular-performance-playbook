# Encoding, attribute hierarchies and dictionary bloat

## Read the column first
From `aggregate_sizes.py`, each column's cost is `dict_MB + data_MB + hier_MB`:

| Shape | Meaning | Lever |
|---|---|---|
| Integer column, HASH, `dict ≫ data` | Engine chose a dictionary for a wide-range number | `EncodingHint = Value` **if max − min < 2³² (about 4.29 billion)**; otherwise split the column (below) |
| Any column, large `hier_MB` | Attribute hierarchy (MDX) | `IsAvailableInMDX = false` if not an Excel axis |
| DMV cardinality > DAX `DISTINCTCOUNT` | Stale dictionary entries | `refresh type: defragment` / clear + reload |
| Text column, `dict ≫ data` | High-cardinality strings | Integer key plus dimension, or drop the column |
| Double with few decimals | Floating point, poor compression | Fixed Decimal (≤ 4 decimals, ±9.2×10¹⁴) or Int64 in the smallest unit |

## VALUE encoding estimate
`size_bytes ≈ rows × ceil(log2(max − min + 1)) / 8`. It is an upper bound: RLE per segment usually does better.

```dax
EVALUATE ROW ( "min", MIN ( fact[amount] ), "max", MAX ( fact[amount] ), "distinct", DISTINCTCOUNT ( fact[amount] ) )
```

| Column (example) | rows | range | bits | HASH dict+data | VALUE estimate |
|---|---|---|---|---|---|
| payment amount | 18.9M | 0 … 1.06×10¹¹ | 37 | 411 MB | ~83 MB |
| order amount | 9.4M | 0 … 6.5×10¹⁰ | 36 | 359 MB | ~40 MB |
| commission | 9.4M | 0 … 8.7×10⁸ | 30 | 184 MB | ~34 MB |
| asset price | 9.4M | 3.6×10³ … 2.7×10⁵ | 18 | 23 MB | ~21 MB → not worth it |

Rules:
- 🧪 **VALUE encoding needs the range to fit in 32 bits.** Measured on SSAS 2022: columns with ranges of 26.4 and 29.7 bits became VALUE (208 → 32 MB). Two money columns with a 35.9-bit range (0 … 65 billion) stayed HASH despite the hint. Only 0.09% of their rows were above 2³², and those few rows decided the encoding for the whole column. Check `LOG2(MAX - MIN + 1)` in SQL before promising the saving.
  - If it doesn't fit: split the column into `amount_hi = amount / 1000` and `amount_lo = amount % 1000` in the source view. The measure becomes `SUM(hi) * 1000 + SUM(lo)`. Each part fits easily and is VALUE-encoded. Every measure that reads the column must change, and median or distinct logic needs `hi * 1000 + lo` per row ([SQLBI: optimizing high-cardinality columns](https://www.sqlbi.com/articles/optimizing-high-cardinality-columns-in-vertipaq/)).
- `EncodingHint` (compat ≥ 1400) is a **hint**. It takes effect only when the column is encoded from empty, so use `clearValues` on the table (or partition set), then `dataOnly`, then `calculate`, all in one `sequence`. Verify with `DISCOVER_STORAGE_TABLE_COLUMNS.COLUMN_ENCODING` (1 = HASH, 2 = VALUE).
- Leave relationship keys alone unless you have measured: they usually end up HASH anyway.
- Fixed Decimal overflows above about 9.2×10¹⁴. A **sum** of a large-unit currency can exceed that even when each row does not, so keep money in Int64.

## IsAvailableInMDX = false
- It drops the `H$` attribute hierarchy. That means less memory and faster processing, and DAX and Power BI are unaffected.
- **Do not** set it on:
  - relationship keys
  - sort-by targets
  - columns used in user hierarchies
  - any column Excel users put on rows, columns or filters
- A column used only in `DISTINCTCOUNT` or `SUM` is a good candidate. Be conservative with high-cardinality IDs that analysts may drop on pivot rows, and put them behind a switch.
- Keep it `true` on small "selector" columns used in `IF` on an unfiltered column: the engine can evaluate those statically.

## Dictionary bloat
When the hot partition is reprocessed hourly, values that disappear from the data (an updated amount, a re-keyed user) stay in the column dictionary. To check:

```dax
EVALUATE ROW ( "distinct", DISTINCTCOUNT ( fact[user_id] ) )   -- compare with the DMV cardinality
```

To fix it, schedule `{"refresh":{"type":"defragment","objects":[{"database":"<db>","table":"<fact>"}]}}`, for example monthly. Any clear + full reload also removes the bloat.

Sources: [Microsoft: encoding hints](https://learn.microsoft.com/en-us/archive/blogs/analysisservices/encoding-hints-and-sql-server-analysis-services-vnext-ctp-1-3) · [SQLBI: IsAvailableInMDX](https://docs.sqlbi.com/dax-internals/optimization-notes/isavailableinmdx-property) · [Chris Webb: IsAvailableInMDX](https://blog.crossjoin.co.uk/2018/07/02/isavailableinmdx-ssas-tabular/) · [SQLBI: high-cardinality columns](https://www.sqlbi.com/articles/optimizing-high-cardinality-columns-in-vertipaq/) · [SQLBI: numeric data types](https://www.sqlbi.com/articles/choosing-numeric-data-types-in-dax/) · [Microsoft: TMSL refresh](https://learn.microsoft.com/en-us/analysis-services/tmsl/refresh-command-tmsl)
