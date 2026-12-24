# Power BI & Tabular Performance Playbook

[فارسی](README.fa.md)

This playbook makes **SQL Server Analysis Services Tabular** models (2019/2022; Azure Analysis Services where noted) **smaller, faster to query and faster to process, without changing what the reports show**. It checks what needs to be done, and does it only after the owner approves. It has five parts:
- a review workflow with an explicit approval gate
- read-only tools, including trace parsers for slow queries and slow processing
- a server configuration checklist with sources
- proven rewrite patterns
- a change-package template

**Power BI import models** (`.pbix` files with their own data) are covered by the sibling kit [powerbi-import-performance](../../../powerbi-import-performance). The memory and DAX material here applies to them as well.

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
# 0. what is slow for users? (an exported Extended Events or Profiler trace; see docs/TRACING.md)
python -I tools\trace_queries.py .\traces\queries.csv --top 20 --out .\out\trace        # SE/FE split, shapes, measures
python -I tools\trace_processing.py .\traces\refresh.csv --max-parallelism 4            # refresh time per partition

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

Then follow `docs/PLAYBOOK.md` steps 3–9, build the change package from `templates/change_package.template.md`, and hand it to the owner for approval. Nothing is applied before that.

## Contents

| Path | What |
|---|---|
| `docs/PLAYBOOK.md` | The workflow: scope → inventory → memory → correctness → usage → queries and DAX → processing → server → change package → **approval gate** → deploy and verify → lessons |
| `docs/TRACING.md` | Capture (XEvents / Profiler), export, rank slow queries with the SE/FE split, time a refresh per partition; trace signal → likely cause |
| `docs/SERVER-CONFIG.md` | Memory limits, paging, thread pools, query interleaving, `QueryMemoryLimit`, separating processing from querying; defaults per version with sources |
| `docs/agent-tooling.md` | What an AI agent may do alone and what waits for approval; read-only Power BI Modeling MCP for SSAS; optional Tabular Editor CLI |
| `docs/CHECKLIST.md` | Checklist with sources (SQLBI, Microsoft Learn, BPA rule sets); 🧪 marks items confirmed in practice |
| `docs/LESSONS.md` | Dated lessons from real reviews, in generic wording |
| `docs/references.md` | Documentation, rule sets, tools, and a review of community AI skills for this topic |
| `patterns/` | DAX rewrites with timings · encoding, IsAvailableInMDX and dictionary bloat · template partitions and in-house refresh frameworks · one source view per fact (only used columns, only rows the reports can show) |
| `tools/` | PowerShell (ADOMD.NET): DMV export, DAX runner, measure A/B comparison (typed SHA256, timeout), offline Tabular Editor test harness. Python (standard library only): query trace ranking (SE/FE, shapes, measures), processing trace timeline, VertiPaq size report, model summary, static model lint (one model or a folder of exported scripts), PBIX field usage, column usage matrix, report filters per fact (which rows can a report ever show) |
| `templates/` | Change package (approval record), Extended Events sessions for queries and processing, read-only MCP config, Tabular Editor change script (idempotent, one switch per section), process sequence, check sums, measure pairs, framework-parse simulation, cube source view, switch partitions to views, compare two databases |
| `tests/` | Synthetic model, report layout and traces, with tests of the usage, lint and trace tools |
| `evals/evals.json` | Realistic requests and the behaviour expected from the skill, including refusing to process or deploy without approval |
| `AGENTS.md`, `CLAUDE.md`, `.claude/skills/tabular-performance-review/`, `.agents/skills/tabular-performance-review/` | Instructions for AI assistants (the two skill copies are identical) |

## Requirements
- Windows PowerShell 5.1 and ADOMD.NET, which comes with SSMS. The tools find SSMS 18–22, or you can pass `-AdomdPath`.
- Python 3.10+ (standard library only). Run the tools with `python -I`.
- SSMS for Extended Events sessions and exporting `.xel` files to CSV.
- Tabular Editor 2 or 3 for the change script, and its CLI for offline tests.

## Verified
- `python -I -m unittest discover -s tests` passes: field extraction, alias resolution, transitive measure dependencies, report-level measures, case-insensitive matching, sort-by and relationship keys, report filters, the model lint checks, and both trace parsers (Profiler XML, XEvents XML and CSV; SE interval union, internal scans, session/time matching, shapes, measure attribution, refresh phases, parallelism and hints).
- The trace parsers were tested on synthetic traces only; real exports from your SSAS build may name columns differently. Open an issue with the header row (never the data) if one does not parse.
- `templates/xevents_*.template.xmla` follow the shape Microsoft documents; they have not been run by this repository's tests. Compare with the script SSMS generates for the same session.
- `tools/Test-TeScript.ps1` runs `templates/te_model_changes.template.csx` on the fixture: 7 changes, then 0.
- `templates/te_model_changes.template.csx` runs on `tests/fixtures/demo_model.bim` with the TE2 CLI (7 changes), and a second run makes 0 changes.
- The PowerShell tools parse, and they were run read-only against a real SSAS 2022 instance.

## Privacy
DMV exports, trace exports (`.xel`, `.trc`, their CSV/XML), `.bim`/`.xmla` scripts, `.pbix` files and report layouts describe a real model and its users. `.gitignore` keeps them out of git; keep them out of issues and posts too.

## Install the agent skill

```bash
npx skills add MostafaTabiefar/powerbi-tabular-performance-playbook
```

This adds the skill to Claude Code, Codex, Cursor, Gemini CLI or another agent through the open [skills CLI](https://skills.sh). The skill uses this repository's tools and docs, so also clone the repository (`git clone https://github.com/MostafaTabiefar/powerbi-tabular-performance-playbook`) and open your agent in that folder.

## License
Dual licensed:

- **Code** (scripts, SQL, tools, tests): MIT. See `LICENSE`.
- **Written content** (the Markdown docs, checklists and guides): [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See `LICENSE-docs`. You may copy and adapt it, including commercially, as long as you credit the author named in `LICENSE-docs` and link to this repository.
