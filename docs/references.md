# References

Curated for people and AI agents. Open them on demand.

## Documentation
| Topic | Link |
|---|---|
| TMSL refresh types (full, dataOnly, calculate, clearValues, defragment) | https://learn.microsoft.com/en-us/analysis-services/tmsl/refresh-command-tmsl |
| TMSL sequence (one transaction, maxParallelism) | https://learn.microsoft.com/en-us/analysis-services/tmsl/sequence-command-tmsl |
| Partitions in Tabular | https://learn.microsoft.com/en-us/analysis-services/tabular-models/partitions-ssas-tabular |
| Memory properties | https://learn.microsoft.com/en-us/analysis-services/server-properties/memory-properties |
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
| Power BI modeling MCP server | https://github.com/microsoft/powerbi-modeling-mcp | Reaches SSAS with `--compatibility Full`. Use `--readonly` for audits |

## AI skills reviewed (2026-12)
| Skill / plugin | License | Verdict |
|---|---|---|
| [data-goblin/power-bi-agentic-development](https://github.com/data-goblin/power-bi-agentic-development) (DAX performance, VertiPaq, auditor) | GPL-3.0 | Best knowledge found. Its tooling targets Fabric and Desktop, and it ships hooks. Read it; don't install as-is or copy text into MIT repos |
| [microsoft/semantic-link-labs `dax-optimization`](https://github.com/microsoft/semantic-link-labs) | MIT | Adopt its rubric (FE/SE ≥ 70%, ≥ 10 SE queries, CallbackDataID). The engine is Fabric-only |
| [github/awesome-copilot](https://github.com/github/awesome-copilot) Power BI skills | MIT | Generic baseline for Copilot users |
| [PBI-Guy/Power-BI-Optimization-Skill](https://github.com/PBI-Guy/Power-BI-Optimization-Skill) | MIT | Useful BPA explanations; some numbers have no source |
| [chrishuffman5/domain-expert](https://github.com/chrishuffman5/domain-expert) `analytics/ssas` | MIT | The only SSAS-specific skill. It has errors (memory limit defaults), so verify its numbers |
| [TabularEditor/CLI](https://github.com/TabularEditor/CLI) `te-cli` skill | none declared | Revisit when the `te` CLI is GA |
