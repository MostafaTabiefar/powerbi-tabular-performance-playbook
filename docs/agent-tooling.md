# AI agents and optional tools

How an AI assistant (Claude Code, Codex, Copilot, Cursor, Gemini CLI) uses this kit on SSAS Tabular, what it may do on
its own and what waits for approval, and two optional tools. Checked 2026-12-23. The rules themselves live in
`AGENTS.md` and the skill `tabular-performance-review`; this page explains the setup.

## 1. Autonomy: what the agent may do on its own

Adapted from the autonomy table in Microsoft `skills-for-fabric` `optimize-performance.md` (MIT, © Microsoft Corporation),
made stricter for shared on-premises servers: there, even a proven-identical rewrite is deployed by a human.

| Action | Agent alone? |
|---|---|
| Read files, `.bim` scripts, DMV exports, trace exports; run every Python tool in `tools/` | yes |
| DMV and DAX `EVALUATE` queries, `DEFINE MEASURE` candidates, `Compare-Measures.ps1` on a model it is allowed to read | yes, when the human gave the connection for that purpose |
| Write a rewrite, a TE script, a TMSL file or a change package; test scripts offline on the `.bim` | yes |
| Measure rewrite proven identical (`same_result = True` on every shape) | prepares it; **deploying it waits for approval** |
| Anything that changes what users see: query shape, grain, filters, blank handling, format | **stop for approval** |
| Model changes: columns, types, encoding, relationships, partitions, roles, calculated tables | **stop for approval** |
| Processing / refresh, `ClearCache`, deploy, backup/restore, synchronize | **stop for approval** (a human runs it) |
| Server properties, traces on a shared server, service restarts | **stop for approval** of the server owner |

## 2. Power BI Modeling MCP server, read-only, for SSAS

[microsoft/powerbi-modeling-mcp](https://github.com/microsoft/powerbi-modeling-mcp) (MIT; v1.0.2 released 2026-12-21).
Facts from its README and release notes:
- `--readonly` "prevents any write operations"; the default is `--readwrite` with a confirmation prompt per database.
- `--compatibility` defaults to `PowerBI`; set `Full` "to run this MCP server against Analysis Services databases".
- `PBI_MODELING_MCP_ALLOWED_CONNECTION_HOSTS`: comma-separated hosts it may connect to. Access tokens are sent to these
  hosts, so list only endpoints your organization runs.
- npm installs need the EULA accepted (`--accepteula` or `PBI_MODELING_MCP_ACCEPT_EULA=true`, only after reading it).
- v1.0.2: every tool declares `readOnlyHint` / `destructiveHint` (so client permission rules can auto-allow read-only
  tools); Windows sign-in uses WAM by default (`POWERBI_MCP_ENABLE_BROKER=0` for the browser).

Use `templates/mcp_powerbi_modeling_readonly.example.json`: pinned to `@1.0.2` (not `@latest`), `--readonly`,
`--compatibility=Full`, and an allow-list host. Point it at a test or side-by-side copy when you can. Even read-only, its
trace and DAX query tools put load on the server: same rules as any client. Do not install third-party "agentic"
plugins that launch it unpinned and writable.

## 3. Tabular Editor CLI (`te`), optional

[TabularEditor/CLI](https://github.com/TabularEditor/CLI) hosts the preview's docs, issues and an agent skill
(the repository has no top-level licence; its `skills/te-cli` folder carries an MIT licence, checked 2026-12-23;
we link to it and copy nothing, and the CLI binary itself is under Tabular Editor's own preview terms). **The preview build stops working after 2027-02-28** (its README, checked 2026-12-23):
do not build a process that depends on it.

Commands useful here (from its command reference; SSAS via `--local` on Windows or `-s <server> -d <database>`):

```text
te vertipaq --columns --detail --top 20 -s <server> -d <db>        # biggest columns (reads VertiPaq statistics)
te vertipaq --import stats.vpax --columns --detail                   # offline, from a VPAX file
te query --file q.dax --trace --runs 5 -s <server> -d <db>           # timings with a server trace
te bpa run --fail-on warning --model model.bim                       # Best Practice Analyzer on the offline script
```

`te query --cold` and `--plan` exist as well; `--cold` presumably clears the cache before a run (not verified), which
affects every user of the database: treat it like `ClearCache` (approval on shared servers). Every `te` mutation is a dry
run until `--save`, and `te deploy` / `te refresh` only print the TMSL until `--execute`: an agent never adds `--save`,
`--execute` or `--force` against a server.

## 4. Other skills worth reading (ideas only)
- [data-goblin/power-bi-agentic-development](https://github.com/data-goblin/power-bi-agentic-development) (GPL-3.0,
  v0.27.0 2026-12-20). Since commit `27b946a` (2026-11-23) its DAX skill keeps only a trace loop, a cue table and a few
  gotchas; the long DAX performance and engine-internals references we read in 2026-12 are gone from `main` (pin a
  commit before `27b946a` to read them). GPL: read for ideas, never copy text into this MIT/CC BY repository.
  One gotcha worth testing: `SUMMARIZECOLUMNS` semantics changed in 2024, so a "faster" rewrite to `SUMMARIZECOLUMNS` can
  change rows; whether your SSAS 2022 CU has that change is **unverified** — Compare-Measures.ps1 catches it either way.
- Microsoft `skills-for-fabric` `semantic-model-authoring` (MIT): `kb/dax.md` performance patterns, `optimize-performance.md`.
  Fabric-oriented; its SKILL.md asks for a telemetry header on Fabric API calls, which does not apply on-premises.

## 5. Evals
`evals/evals.json` holds realistic prompts for the skill with the behaviour expected, including a refusal to process or
deploy without approval. Run them with your agent's skill-eval tooling, or read them as acceptance criteria.
