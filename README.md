# Power BI & Tabular Performance Playbook

This playbook makes Analysis Services Tabular and Power BI import models **smaller, faster to query and faster to refresh, without changing what the reports show**. It has four parts:
- a review workflow
- read-only tools
- proven rewrite patterns
- a change-package template

It is a living repository. Every real review adds its lessons to `docs/LESSONS.md`.

## What a review found on one production model (2.3 GB, about 28M fact rows)

**Correctness**
- One fact table was loaded twice: an unfiltered template partition was refreshed hourly by a job.
- A "live" partition had been stale for 5 months, so one month's amount was overstated.

**Memory**
- 5 integer amount columns stored with HASH encoding took 70% of the model.
- The estimated saving is −71%, from switching them to VALUE encoding, removing unused columns and dropping attribute hierarchies.

**DAX**
- Three median measures took 15–28 s on day-level visuals. They now take 45–91 ms and return identical results.

**Refresh**
- The refresh framework parsed the template partition's M as text. Column removal therefore had to use one exact step name, and that was proven by simulating the framework.

The details are in `docs/LESSONS.md` and `patterns/`.

## Quick start

```powershell
# 1. memory
.\tools\Export-TabularDmvs.ps1 -Server "myssas\tabular" -Database "Sales" -OutDir .\dmv
python -I tools\aggregate_sizes.py .\dmv --top 40
python -I tools\model_lint.py .\model.bim           # or a folder with every database's script

# 2. which columns and measures do the reports use? (a .pbix is a zip)
Expand-Archive "Sales Report.pbix" .\extracted\SalesReport      # rename to .zip first on older PowerShell
python -I tools\report_field_usage.py .\extracted\SalesReport --out .\out\usage.json
python -I tools\column_usage.py .\model.bim .\out\usage.json --sizes .\dmv\column_sizes.csv --out .\out

# 3. is the faster measure really the same?
.\tools\Compare-Measures.ps1 -Server "myssas\tabular" -Database "Sales" -PairsFile .\templates\measure_pairs.example.json
```

Then follow `docs/PLAYBOOK.md` steps 3–9 and build the change package from `templates/`.

## Contents

| Path | What |
|---|---|
| `docs/PLAYBOOK.md` | The workflow: scope → inventory → memory → correctness → usage → DAX → processing → change package → deploy and verify → lessons |
| `docs/CHECKLIST.md` | Checklist with sources (SQLBI, Microsoft Learn, BPA rule sets); 🧪 marks items confirmed in practice |
| `docs/LESSONS.md` | Dated lessons from real reviews, in generic wording |
| `docs/references.md` | Documentation, rule sets, tools, and a review of community AI skills for this topic |
| `patterns/` | DAX rewrites with timings · encoding, IsAvailableInMDX and dictionary bloat · template partitions and in-house refresh frameworks · one source view per fact (only used columns, only rows the reports can show) |
| `tools/` | PowerShell (ADOMD.NET): DMV export, DAX runner, measure A/B comparison (typed SHA256, timeout), offline Tabular Editor test harness. Python (standard library only): VertiPaq size report, model summary, static model lint (one model or a folder of exported scripts), PBIX field usage, column usage matrix, report filters per fact (which rows can a report ever show) |
| `templates/` | Tabular Editor change script (idempotent, one switch per section), process sequence, check sums, measure pairs, framework-parse simulation, cube source view, switch partitions to views, compare two databases |
| `tests/` | Synthetic model and report layout, with an end-to-end test of the usage tools |
| `AGENTS.md`, `CLAUDE.md`, `.claude/skills/tabular-performance-review/` | Instructions for AI assistants |

## Requirements
- Windows PowerShell 5.1 and ADOMD.NET, which comes with SSMS. The tools find SSMS 18–22, or you can pass `-AdomdPath`.
- Python 3.10+ (standard library only).
- Tabular Editor 2 or 3 for the change script, and its CLI for offline tests.

## Verified
- `python -I tests/test_tools.py` passes: field extraction, alias resolution, transitive measure dependencies, report-level measures, case-insensitive matching, sort-by and relationship keys, report filters, and the model lint checks.
- `tools/Test-TeScript.ps1` runs `templates/te_model_changes.template.csx` on the fixture: 7 changes, then 0.
- `templates/te_model_changes.template.csx` runs on `tests/fixtures/demo_model.bim` with the TE2 CLI (7 changes), and a second run makes 0 changes.
- The PowerShell tools parse, and they were run read-only against a real SSAS 2022 instance.

## Privacy
DMV exports, `.bim`/`.xmla` scripts, `.pbix` files and report layouts describe a real model. `.gitignore` keeps them out of git; keep them out of issues and posts too.

## License
MIT. See `LICENSE`.
