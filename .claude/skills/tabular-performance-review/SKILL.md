---
name: tabular-performance-review
description: Review and optimize the performance of an Analysis Services Tabular or Power BI import model and its live-connected reports - VertiPaq memory (encoding, dictionaries, attribute hierarchies), unused columns and measures, duplicate or stale partitions, slow DAX measures, and the refresh/processing design. Use when a model is large, slow to query or slow to refresh, or before cleaning up columns.
---

# Tabular performance review

Follow `docs/PLAYBOOK.md` step by step. These rules always apply:

1. **Read-only until approved.** DMV and DAX queries are fine. Model changes go into a change package (`templates/`) that a human runs. Never save to a production model, run TMSL, or clear the cache yourself.
2. **Correctness before tuning** (PLAYBOOK step 3). Check rows per partition, duplicate keys, and reconcile with the source. A duplicated or stale partition is a data bug: report it first and with numbers.
3. **Evidence for every claim:**
   - sizes from `tools/aggregate_sizes.py`
   - static traps from `tools/model_lint.py` (each finding is a question to verify)
   - usage from `tools/report_field_usage.py` + `tools/column_usage.py`
   - DAX rewrites proven with `tools/Compare-Measures.ps1`, accepted only if `same_result = True` on every shape
4. **Read the refresh mechanism before touching partitions.** In-house frameworks may use a template partition and parse its M as text (`patterns/partition-template-frameworks.md`). Never delete a template, and never refresh a templated table as a whole.
5. **Every fact gets its own source view** with only the used columns and the rows the reports can show (`patterns/cube-source-views.md`, `tools/report_filters.py`, `templates/cube_source_view.template.sql`, `templates/te_switch_to_views.template.csx`). View DDL on a shared database is a proposal file for a human to run.
6. **"Unused" means unused by the reports you parsed.** Say so, and recommend a trace for other consumers (Excel, other reports) before deleting.
7. **Test scripts offline:** Tabular Editor CLI on the `.bim`, run twice, with 0 changes on the second run. Simulate any framework string-parsing of new partitions.
8. **Estimate, then measure:** give the expected MB and the expected after-values of the check sums; after deploy, compare.
9. **Write it down:** add non-obvious findings to `docs/LESSONS.md` (generic wording, no company, server or person names).

Reference: `docs/CHECKLIST.md` (cited checklist), `patterns/*.md` (DAX rewrites, encoding and MDX, template partitions, cube source views), `docs/references.md`.

Privacy: model files, DMV exports, report layouts and role members are internal. Keep them out of git (the `.gitignore` covers them) and out of any public text.
