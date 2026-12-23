---
name: tabular-performance-review
description: Reviews and optimizes SQL Server Analysis Services (SSAS 2019/2022) and Azure AS Tabular models with read-only tools and an approval-gated change package - slow queries from an Extended Events or Profiler trace (SE/FE split, query shapes, measures), slow processing/refresh per partition, VertiPaq memory (encoding, dictionaries, attribute hierarchies), unused columns, duplicate or stale partitions, DAX rewrites proven identical, and server settings (memory limits, paging, thread pools, query interleaving, scale-out). Use when a cube or Tabular model is slow, big or slow to process, when someone mentions a slow cube, SSAS, Tabular, VertiPaq, processing, refresh, a trace, memory pressure or out-of-memory errors, or before cleaning up columns. Power BI import (.pbix) models belong to the sibling powerbi-import-performance kit.
---

# Tabular performance review

Follow `docs/PLAYBOOK.md` step by step. Power BI import models (`.pbix` with their own data) are covered by the sibling
repository `powerbi-import-performance`; the memory and DAX parts here still apply to them.

## Safety rules (always)
1. **Read-only until approved.** Allowed alone: reading files, DMV and DAX `EVALUATE` queries (also `DEFINE MEASURE`
   candidates) on a connection the human gave for that purpose, the Python tools, offline tests on a `.bim`.
   Never deploy, save a model, run TMSL, process/refresh, `ClearCache`, change server properties, start a trace on a
   shared server or restart a service. Prepare the script and stop.
2. **Approval gate** (PLAYBOOK "Approval gate"): every change goes into a change package from
   `templates/change_package.template.md` with what, why, expected gain, measured evidence, risk and a rollback script.
   It runs only after the owner approves, and a human runs it. If asked to "just process it" or "push it to the server",
   refuse politely, hand over the package and say who must approve.
3. **DAX changes pass `tools/Compare-Measures.ps1` first**: `same_result = True` on every query shape, including the
   finest grain the visuals use. A faster rewrite with different numbers is a regression. Changing query shape, grain,
   filters or blank handling changes what users see: approval, not a rewrite.
4. **Correctness before tuning** (PLAYBOOK step 3). A duplicated or stale partition is a data bug: report it first, with numbers.
5. **No secrets, no real data in public text.** Model files, DMV and trace exports, report layouts, query texts and role
   members stay in git-ignored folders. Generic wording in `docs/LESSONS.md`.

## Evidence for every claim
- slow queries: trace (`templates/xevents_query_trace.template.xmla`, `docs/TRACING.md`) → `python -I tools/trace_queries.py <export> --out out/trace`
  (SE/FE split, shapes, measures, signal → likely cause)
- slow refresh: `templates/xevents_processing_trace.template.xmla` → `python -I tools/trace_processing.py <export> --max-parallelism N`
- sizes: `tools/Export-TabularDmvs.ps1` → `python -I tools/aggregate_sizes.py dmv`
- static traps: `python -I tools/model_lint.py model.bim` (each finding is a question to verify)
- usage: `tools/report_field_usage.py` + `tools/column_usage.py`; "unused" means unused by the reports parsed, so
  recommend a Query End trace for other consumers before deleting
- server: `docs/SERVER-CONFIG.md` (memory limits, paging, thread pools, SchedulingBehavior, QueryMemoryLimit, scale-out),
  current values recorded before any proposal
- every number is measured or marked as an estimate; give expected before/after values

## Working rules
- Read the refresh mechanism before touching partitions: frameworks may parse a template partition's M as text
  (`patterns/partition-template-frameworks.md`). Never refresh a templated table as a whole.
- One source view per fact with only the used columns and rows (`patterns/cube-source-views.md`); view DDL on a shared
  database is a proposal file.
- Test model scripts offline: `tools/Test-TeScript.ps1`, N changes then 0.
- Treat each trace signal as a hypothesis; change one thing at a time and compare medians.
- Optional tools (`docs/agent-tooling.md`): powerbi-modeling-mcp pinned and `--readonly`; Tabular Editor CLI preview
  (ends 2027-02-28), never with `--save`, `--execute` or `--force` against a server.
- Add non-obvious findings to `docs/LESSONS.md` (no company, server or person names).

Reference: `docs/CHECKLIST.md`, `docs/TRACING.md`, `docs/SERVER-CONFIG.md`, `patterns/*.md`, `docs/references.md`,
`evals/evals.json` (expected behaviour).

## Repository context
This skill uses the tools and documentation in this repository checkout. Resolve the checkout and run commands from its
root; copying this folder alone does not copy the tools. Follow [AGENTS.md](../../../AGENTS.md).
Without repository access, ask only for the missing files, deliver complete proposed scripts and mark unrun checks as pending.
