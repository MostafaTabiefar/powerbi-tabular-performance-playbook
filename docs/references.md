# References

Curated for people and AI agents. Open them on demand.

## Documentation
| Topic | Link |
|---|---|
| TMSL refresh types (full, dataOnly, calculate, clearValues, defragment) | https://learn.microsoft.com/en-us/analysis-services/tmsl/refresh-command-tmsl |
| TMSL sequence (one transaction, maxParallelism) | https://learn.microsoft.com/en-us/analysis-services/tmsl/sequence-command-tmsl |
| Partitions in Tabular | https://learn.microsoft.com/en-us/analysis-services/tabular-models/partitions-ssas-tabular |
| Memory properties (defaults, QueryMemoryLimit per version) | https://learn.microsoft.com/en-us/analysis-services/server-properties/memory-properties |
| Thread pool properties | https://learn.microsoft.com/en-us/analysis-services/server-properties/thread-pool-properties |
| Query interleaving (SchedulingBehavior, short-query bias) | https://learn.microsoft.com/en-us/analysis-services/tabular-models/query-interleaving |
| Extended Events for Analysis Services | https://learn.microsoft.com/en-us/analysis-services/instances/monitor-analysis-services-with-sql-server-extended-events |
| Trace events: queries / query processing (SE) / progress reports | https://learn.microsoft.com/en-us/analysis-services/trace-events/queries-events-data-columns · https://learn.microsoft.com/en-us/analysis-services/trace-events/query-processing-events-data-columns · https://learn.microsoft.com/en-us/analysis-services/trace-events/progress-reports-data-columns |
| Export XEvent data in SSMS | https://learn.microsoft.com/en-us/sql/relational-databases/extended-events/advanced-viewing-of-target-data-from-extended-events-in-sql-server |
| Azure AS scale-out (query replicas, separate processing) | https://learn.microsoft.com/en-us/azure/analysis-services/analysis-services-scale-out |
| Synchronize databases (on-premises query scale-out) | https://learn.microsoft.com/en-us/analysis-services/multidimensional-models/synchronize-analysis-services-databases |
| DMVs | https://learn.microsoft.com/en-us/analysis-services/instances/use-dynamic-management-views-dmvs-to-monitor-analysis-services |
| Encoding hints | https://learn.microsoft.com/en-us/archive/blogs/analysisservices/encoding-hints-and-sql-server-analysis-services-vnext-ctp-1-3 |
| Modeling for AS Tabular scalability (whitepaper) | https://learn.microsoft.com/en-us/archive/blogs/analysisservices/whitepaper-on-modeling-for-as-tabular-scalability |
| Power BI optimization guide | https://learn.microsoft.com/en-us/power-bi/guidance/power-bi-optimization |
| Data reduction for import models | https://learn.microsoft.com/en-us/power-bi/guidance/import-modeling-data-reduction |
| SQLBI articles (VertiPaq, cardinality, DAX) | https://www.sqlbi.com/articles/ |
| DAX Guide | https://dax.guide |
| DAX Studio Server Timings | https://daxstudio.org/docs/features/traces/server-timings-trace/ |

## Rule sets and tools
| What | Link | Notes |
|---|---|---|
| Microsoft BPA rules | https://github.com/microsoft/Analysis-Services/tree/master/BestPracticeRules | MIT. Load in Tabular Editor |
| Tabular Editor BPA rules | https://github.com/TabularEditor/BestPracticeRules | No license file: link to it, don't copy it |
| VertiPaq Analyzer / DAX Studio | https://www.sqlbi.com/tools/vertipaq-analyzer/ | Interactive counterpart of `tools/aggregate_sizes.py` |
| Power BI modeling MCP server | https://github.com/microsoft/powerbi-modeling-mcp | MIT. v1.0.2 (2026-12-21). SSAS needs `--compatibility=Full` and the host in `PBI_MODELING_MCP_ALLOWED_CONNECTION_HOSTS`; use `--readonly` and pin the version: `templates/mcp_powerbi_modeling_readonly.example.json`, `docs/agent-tooling.md` |
| Tabular Editor CLI (`te`, preview) | https://github.com/TabularEditor/CLI | Preview stops working after 2027-02-28. `te vertipaq`, `te query --trace`, `te bpa run`. Optional; see `docs/agent-tooling.md` |

## AI skills reviewed (2026-12, updated 2026-12-23)
| Skill / plugin | License | Verdict |
|---|---|---|
| [data-goblin/power-bi-agentic-development](https://github.com/data-goblin/power-bi-agentic-development) (DAX, VertiPaq, auditor) | GPL-3.0 | v0.27.0 (2026-12-20). Commit `27b946a` (2026-11-23) removed the long DAX performance / engine-internals references; the DAX skill now keeps a trace loop, a cue table and gotchas. Pin an older commit to read the old texts. Ideas only: don't install as-is (hooks) or copy text into MIT/CC BY repos |
| [microsoft/skills-for-fabric `powerbi-authoring`](https://github.com/microsoft/skills-for-fabric/tree/main/plugins/powerbi-authoring) | MIT | Best official guidance (2026-12). Adapted with attribution: the autonomy table and the trace signal → cause table (`docs/TRACING.md`, `docs/agent-tooling.md`). Fabric tooling and a telemetry header requirement: don't install as-is for SSAS |
| [microsoft/semantic-link-labs `dax-optimization`](https://github.com/microsoft/semantic-link-labs) | MIT | Adopt its rubric (FE/SE ≥ 70%, ≥ 10 SE queries, CallbackDataID). The engine is Fabric-only |
| [github/awesome-copilot](https://github.com/github/awesome-copilot) Power BI skills | MIT | Generic baseline for Copilot users |
| [PBI-Guy/Power-BI-Optimization-Skill](https://github.com/PBI-Guy/Power-BI-Optimization-Skill) | MIT | Useful BPA explanations; some numbers have no source |
| [chrishuffman5/domain-expert](https://github.com/chrishuffman5/domain-expert) `analytics/ssas` | MIT | The only SSAS-specific skill. It has errors (memory limit defaults), so verify its numbers |
| [TabularEditor/CLI](https://github.com/TabularEditor/CLI) `te-cli` skill | repo: none; `skills/te-cli`: MIT (checked 2026-12-23) | 0.5.1 for CLI 0.8.2.2. Referenced, not copied. Preview ends 2027-02-28; revisit at GA |

## Third-party material adapted here
- `docs/TRACING.md` (trace signal → likely cause) and `docs/agent-tooling.md` (autonomy table) adapt tables from
  [microsoft/skills-for-fabric](https://github.com/microsoft/skills-for-fabric), `plugins/powerbi-authoring/skills/semantic-model-authoring/references/optimize-performance.md`.
  Copyright (c) Microsoft Corporation, MIT License: https://github.com/microsoft/skills-for-fabric/blob/main/LICENSE
- Nothing is copied from GPL or unlicensed sources (data-goblin, TabularEditor/CLI, TabularEditor/BestPracticeRules); they are linked only.
