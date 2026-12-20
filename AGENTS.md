# AGENTS.md: Tabular performance playbook

These are instructions for any AI assistant working in this repository (Claude Code, Codex, Gemini CLI, Cursor, Copilot). `CLAUDE.md` and the skill in `.claude/skills/tabular-performance-review/` (identical copy in `.agents/skills/`) point here and follow this file.

## What this repository is
A workflow, tools and patterns for making Analysis Services Tabular and Power BI import models smaller, faster to query and faster to refresh, without changing what the reports show. It grows with every real review: lessons go to `docs/LESSONS.md` first, and repeated lessons become checklist items or patterns.

## File map
| Path | Read it when |
|---|---|
| `docs/PLAYBOOK.md` | Always: the 10-step review workflow and the change-package layout |
| `docs/CHECKLIST.md` | Deciding what to look at, with cited sources |
| `docs/LESSONS.md` | Before a review (known traps), and after one (append) |
| `patterns/dax-rewrites.md` | A measure is slow |
| `patterns/encoding-and-mdx.md` | A column is big: HASH vs VALUE, attribute hierarchies, dictionary bloat |
| `patterns/partition-template-frameworks.md` | Partitions look odd, or an in-house refresh framework is involved |
| `patterns/cube-source-views.md` | A fact reads a whole table and drops columns in M, or reports filter the same rows everywhere |
| `templates/` | Building the change package |
| `docs/references.md` | Documentation, rule sets, and the review of community AI skills |

## Tools (all read-only)
```powershell
tools\Export-TabularDmvs.ps1 -Server <srv> -Database <db> -OutDir dmv          # storage + TMSCHEMA DMVs to CSV
python -I tools\aggregate_sizes.py dmv --top 40                                # VertiPaq report (dict / data / hierarchy)
python -I tools\model_summary.py model.bim [--full]                            # tables, partitions (M), columns, relationships
python -I tools\model_lint.py model.bim | <folder of .bim/.xmla> [--today YYYYMMDD]  # static traps: templates, range overlaps/gaps, types, DAX smells
python -I tools\report_field_usage.py <extracted_pbix_dir> ... --out usage.json  # fields + report-level measures used by visuals
python -I tools\report_filters.py <report.pbix> ... --model model.bim             # per fact: the filter every visual applies (source-view row filter)
python -I tools\column_usage.py model.bim usage.json --sizes dmv\column_sizes.csv --out out
tools\Invoke-Dax.ps1 -Server <srv> -Database <db> -File q.dax [-Csv out.csv]
tools\Compare-Measures.ps1 -Server <srv> -Database <db> -PairsFile pairs.json  # original vs rewrite: same result? time?
tools\Test-TeScript.ps1 -Model model.bim -Script changes.csx -Expected N -OutModel out\after.bim   # offline: N changes, then 0
python -I tests\test_tools.py                                                  # synthetic end-to-end test
```

## Rules
1. Never change a production model, server setting or job. Prepare scripts and let a human run them.
2. Report correctness problems (duplicates, stale partitions, reconciliation gaps) before performance.
3. A DAX rewrite is accepted only with `same_result = True` on every query shape, including the finest grain the visuals use.
4. Before deleting columns, state which consumers were checked. Recommend a trace for the rest.
5. Keep this repository generic: no company, server, database, person or customer names, and no real exports (`.bim`, `.pbix`, DMV CSVs). Scan before any publish with the publish-safe kit.
