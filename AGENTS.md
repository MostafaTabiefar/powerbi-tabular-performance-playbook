# AGENTS.md: Tabular performance playbook

These are instructions for any AI assistant working in this repository (Claude Code, Codex, Gemini CLI, Cursor, Copilot). `CLAUDE.md` and the skill in `.claude/skills/tabular-performance-review/` (identical copy in `.agents/skills/`) point here and follow this file.

## What this repository is
A workflow, tools and patterns for making SQL Server Analysis Services Tabular models (2019/2022; Azure AS where noted) smaller, faster to query and faster to process, without changing what the reports show. Power BI import models (`.pbix`) are covered by the sibling repository [powerbi-import-performance](../../../powerbi-import-performance); the memory and DAX material here also applies to them and stays. It grows with every real review: lessons go to `docs/LESSONS.md` first, and repeated lessons become checklist items or patterns.

## File map
| Path | Read it when |
|---|---|
| `docs/PLAYBOOK.md` | Always: the review workflow, the change-package layout and the **approval gate** |
| `docs/TRACING.md` | Capturing and ranking slow queries (SE/FE) and timing a refresh per partition |
| `docs/SERVER-CONFIG.md` | Memory limits, paging, thread pools, query interleaving, scale-out: checks with sources |
| `docs/agent-tooling.md` | What an agent may do alone vs with approval; read-only MCP setup; optional `te` CLI |
| `docs/CHECKLIST.md` | Deciding what to look at, with cited sources |
| `docs/LESSONS.md` | Before a review (known traps), and after one (append) |
| `patterns/dax-rewrites.md` | A measure is slow |
| `patterns/encoding-and-mdx.md` | A column is big: HASH vs VALUE, attribute hierarchies, dictionary bloat |
| `patterns/partition-template-frameworks.md` | Partitions look odd, or an in-house refresh framework is involved |
| `patterns/cube-source-views.md` | A fact reads a whole table and drops columns in M, or reports filter the same rows everywhere |
| `templates/` | Building the change package (`change_package.template.md`), trace sessions (`xevents_*.template.xmla`) |
| `evals/evals.json` | Expected agent behaviour on realistic requests |
| `docs/references.md` | Documentation, rule sets, and the review of community AI skills |

## Tools (all read-only)
```powershell
python -I tools\trace_queries.py <trace.xml|.csv> [--database db] [--out out\trace]   # slow queries: SE/FE, shapes, measures, signals
python -I tools\trace_processing.py <trace.xml|.csv> [--max-parallelism N] [--out out\refresh]  # refresh per partition, phases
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
python -I -m unittest discover -s tests                                         # all tests on synthetic fixtures
```

## Rules
1. Never change a production model, server setting or job, never process/refresh, deploy, `ClearCache` or start a trace on a shared server. Prepare scripts and let a human run them.
2. **Approval gate:** every change is a change package (`templates/change_package.template.md`: what, why, expected gain, measured evidence, risk, rollback) and runs only after the owner approves (`docs/PLAYBOOK.md`). If asked to apply it directly, decline and hand over the package.
3. Report correctness problems (duplicates, stale partitions, reconciliation gaps) before performance.
4. A DAX rewrite is accepted only with `same_result = True` from `tools/Compare-Measures.ps1` on every query shape, including the finest grain the visuals use. Changing query shape (grain, filters, blanks) needs approval.
5. Before deleting columns, state which consumers were checked. Recommend a trace for the rest.
6. Keep this repository generic: no company, server, database, person or customer names, and no real exports (`.bim`, `.pbix`, DMV CSVs, traces). Scan before any publish with the publish-safe kit.
7. Python: standard library only, run with `python -I`. PowerShell: 5.1-compatible. Tests use synthetic data only.
8. Keep `.claude/skills/tabular-performance-review/SKILL.md` and `.agents/skills/tabular-performance-review/SKILL.md` identical.
