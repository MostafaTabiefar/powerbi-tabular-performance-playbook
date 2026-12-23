# SSAS Tabular server configuration checklist

What to **check** on a SQL Server Analysis Services 2019/2022 Tabular instance (Azure AS noted where it differs), and what
to propose. Read the current values first: SSMS > instance > *Properties* (*Show Advanced (All) Properties*), or
`msmdsrv.ini` in the instance's `Config` folder, plus the startup lines in `msmdsrv.log` (actual thread pool sizes).

**Every change here is a server change: it affects every database on the instance, several need a service restart,
and none is made by an agent.** Put the current value, the proposed value, the evidence and the rollback value into a
change package (`templates/change_package.template.md`) and let the server owner apply it.
Values verified against Microsoft Learn pages updated 2026-06 (links per section). Defaults change between versions:
confirm on your build.

## 1. Memory
Values 1–100 are a percentage of total physical memory (or virtual address space, whichever is less); values above
100 are bytes. ([memory properties](https://learn.microsoft.com/en-us/analysis-services/server-properties/memory-properties))

| Property | Default (SSAS) | Meaning | Check |
|---|---|---|---|
| `VertiPaqMemoryLimit` | 60 | Tabular: with paging allowed, the level at which paging starts; also the cap for all dictionaries locked in memory during processing | out-of-memory errors during processing while total memory looks fine → dictionaries exceed this |
| `VertiPaqPagingPolicy` | 1 on SSAS (0 on Azure AS / Power BI) | 1 = may page to the OS page file; 0 = no paging, processing fails with out-of-memory instead | 1 hides memory pressure as slowness; 0 needs the Windows privilege for the service account (see the docs) |
| `LowMemoryLimit` | 65 | first threshold where the server releases memory of rarely used objects (described for multidimensional; Tabular uses VertiPaqMemoryLimit as its lower threshold) | normally leave |
| `TotalMemoryLimit` | 80 | above it the server cleans caches more aggressively; must be lower than HardMemoryLimit. Azure AS: by plan, not configurable | other services on the box (SQL engine, SSIS, PBIRS)? lower it so they fit |
| `HardMemoryLimit` | 0 = midway between TotalMemoryLimit and physical memory | above it the server cancels sessions with a memory-pressure error. Not configurable on Azure AS | "operation cancelled because of memory pressure" errors |
| `QueryMemoryLimit` | SSAS default not stated in the docs (0 = no limit; read yours); Azure AS 20 (D1: 80) | SSAS 2019+: memory spools of DAX queries only (not MDX). SSAS 2022+ / Azure AS with `ResourceTrackingEnabled`: all memory of DAX and MDX queries | one runaway query evicting everyone else's cache → set a limit, measured from the trace |

Sizing rule of thumb (SQLBI, Microsoft whitepaper): a full process of a table needs room for the old **and** the new copy
of what is processed, so free memory during refresh ≈ size of the largest object processed at once. Compare
`tools/aggregate_sizes.py` (model size) with the server's memory and the refresh timeline (`tools/trace_processing.py`).
([SQLBI memory settings](https://www.sqlbi.com/articles/memory-settings-in-tabular-instances-of-analysis-services/))

## 2. Thread pools
([thread pool properties](https://learn.microsoft.com/en-us/analysis-services/server-properties/thread-pool-properties))

| Property | Default | Tabular notes |
|---|---|---|
| `ThreadPool\Query\MaxThreads` | 0 = max(10, 2 × logical processors) | runs all requests not handled by the parsing pools (DAX, MDX, DMV, DDL). The formula engine is single-threaded per query |
| `ThreadPool\Process\MaxThreads` | 0 = max(64, logical processors) | longer storage-engine jobs: processing, commit |
| `VertiPaq\ThreadPool` / `VertiPaq\CPUs` | 0 = server decides | the pool that runs Tabular table scans |
| `ThreadPool\Parsing\Short` / `Long` `NumThreads` | 0 = max(4, 2 × logical processors) | rarely the bottleneck |
| `IOProcess\*`, `PerNumaNode` | — | multidimensional only; not meaningful for Tabular |
| `GroupAffinity` (any pool) | empty | only on large multi-core / NUMA hosts after measuring; Standard edition uses at most 24 cores |

Change thread pools only when the counters show queued work with idle CPU. Microsoft notes that a negative value
multiplies by the logical processors, and that the actual values are logged in `msmdsrv.log` at startup.

## 3. Concurrency: short queries behind long ones
([query interleaving](https://learn.microsoft.com/en-us/analysis-services/tabular-models/query-interleaving))
- `ThreadPool\SchedulingBehavior`: 0 = FIFO (default on **SSAS 2019**), 1 = short-query bias, 3 = short-query bias with
  fast cancellation (default on **SSAS 2022+**, Azure AS, Power BI). Set by XMLA only; **restart required**.
- With short-query bias: `ResourceGovernance\ReservedComputeForFastQueries` (default 75 % of cores; do not go below 50),
  `DecayIntervalCPUTime` (60,000 ms of CPU), `ReservedComputeForProcessing` (75; refresh is protected by default).
- It only counts storage-engine CPU, and only for import models. Symptom it fixes: queries that are fast alone are slow
  at busy hours (compare the same shape in a quiet and a busy trace window).

## 4. Separate querying from processing
- **Azure AS scale-out:** up to 7 query replicas (8 resources with the primary), Standard tier; the primary does all
  processing; "Separate the processing server from the querying pool"; synchronize after every refresh.
  Scale-out does not add memory. ([Azure AS scale-out](https://learn.microsoft.com/en-us/azure/analysis-services/analysis-services-scale-out))
- **SSAS on-premises:** a dedicated processing instance plus one or more query instances, kept in step with
  **Synchronize Database** (initiated on the destination; queries continue on the old copy until the switch; same version
  and build, same server mode, an edition that supports it: Enterprise/Developer).
  ([Synchronize databases](https://learn.microsoft.com/en-us/analysis-services/multidimensional-models/synchronize-analysis-services-databases))
  Alternatives: backup/restore, or detach/attach a read-only copy (Microsoft whitepaper "Scale-Out Querying for Analysis
  Services with Read-Only Databases", written for multidimensional; test it for Tabular).
- Cheaper first steps: refresh outside business hours, refresh only open partitions, one `sequence` with a sensible
  `maxParallelism`, `ReservedComputeForProcessing`.

## 5. Other checks
- Version and CU: `SELECT * FROM $SYSTEM.DISCOVER_PROPERTIES` or SSMS. Several behaviours (SchedulingBehavior default,
  QueryMemoryLimit scope) differ between 2019 and 2022.
- Other workloads on the host (SQL engine, SSIS, Report Server) compete for memory: their caps plus `TotalMemoryLimit`
  must fit in physical memory with OS headroom.
- Page file size when `VertiPaqPagingPolicy = 1`, and whether paging actually happens (Windows counters).
- The refresh job's own settings: command timeout, how many TMSL commands, what runs at the same time.

## Checklist
- [ ] Current values recorded (properties, `msmdsrv.log` thread pool lines, version/CU) before proposing anything.
- [ ] Memory: largest processed object + model size fit under `TotalMemoryLimit` with the other services' caps.
- [ ] Paging policy chosen deliberately and documented.
- [ ] `QueryMemoryLimit` set if one query can evict the cache for everyone (evidence: trace + memory counters).
- [ ] SSAS 2019 with concurrency complaints: SchedulingBehavior 1 proposed (restart window agreed).
- [ ] Processing and querying separated (scale-out / synchronize / time window) if refresh hurts users.
- [ ] Every proposed change has a rollback value and a restart note in the change package.
