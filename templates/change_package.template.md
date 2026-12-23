# Change package: {MODEL} {YYYY-MM-DD} {short title}

Status: **PROPOSED, not applied.** Nothing in this package runs until the model owner approves it below.
One package per change, or per group of changes that must ship together. Fill in every section; "n/a" needs a reason.

## 1. What
| # | Object | Change | Kind (see the approval table in docs/PLAYBOOK.md) | Script |
|---|---|---|---|---|
| 1 | `fact_sales[Median Days]` | MEDIANX over SUMMARIZE → over VALUES + variable | DAX rewrite, results proven identical | `01_model_changes.csx` section D |
| 2 | `fact_sales[amount]` | EncodingHint = Value | model change | `01_model_changes.csx` section B |

## 2. Why
The evidence that shows the problem: trace ranking (`tools/trace_queries.py`), VertiPaq sizes (`tools/aggregate_sizes.py`),
refresh timeline (`tools/trace_processing.py`), lint findings. Attach the outputs or quote the numbers.

## 3. Expected gain
| # | Metric | Before (measured) | Expected after | How it will be measured |
|---|---|---|---|---|
| 1 | slowest visual query, warm, median of 5 | 25.1 s | < 1 s | `Compare-Measures.ps1` |
| 2 | model size | 2,300 MB | 1,700 MB | DMVs → `aggregate_sizes.py` |

## 4. Measured evidence that it is safe
- DAX: `tools/Compare-Measures.ps1` output with `same_result = True` on **every** shape, including the finest visual grain. Paste the table. **A DAX change without this is not ready for approval.**
- Model scripts: `tools/Test-TeScript.ps1` on the offline `.bim`: N changes, then 0 on the second run.
- Columns removed: the consumers checked (reports parsed, trace of other clients, dates covered).
- Check sums (`03_check_sums.dax`): the before values, and the expected after values.

## 5. Risk
What can go wrong, who notices, how big the blast radius is (one measure / one table / the whole database / the whole server).
Server settings affect every database on the instance; say so.

## 6. Rollback
- Model: `00_backup.json` (TMSL backup, `.abf`) and the scripted `.bim` taken before the change. Exact restore command.
- DAX: the original expressions, kept in the package (or as hidden `<name> (original)` measures until verified).
- Server properties: the current values from `msmdsrv.ini` / SSMS, and the script that sets them back. Restart needed? yes/no.
- Rollback was tested on: {copy / not tested, because …}.

## 7. Run order and window
1. After the scheduled refresh at {time}; pause the next run of {job}.
2. `00_backup.json` → `01_model_changes.csx` → `02_process.json` → `03_check_sums.dax` → `Compare-Measures.ps1`.
3. Who runs it: {a human with admin rights}. The agent does not run any of these steps.

## 8. Approval
| Approver (role) | Decision | Date | Conditions |
|---|---|---|---|
| model owner | approved / rejected / changes requested | | |
| server owner (only for server settings, traces, processing outside the window) | | | |

## 9. After
Before/after numbers, check sums, and anything unexpected. Add non-obvious lessons to `docs/LESSONS.md`.
