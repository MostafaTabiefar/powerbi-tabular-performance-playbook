# Templates

| File | Use |
|---|---|
| `change_package.template.md` | The package the owner approves: what, why, expected gain, measured evidence, risk, rollback, run order, approval record. Nothing runs before the approval section is filled (`docs/PLAYBOOK.md`, "Approval gate") |
| `xevents_query_trace.template.xmla` | Extended Events session: Query End + VertiPaq SE Query End + cache matches, for `tools/trace_queries.py`. Starting it on a shared server needs approval |
| `xevents_processing_trace.template.xmla` | Extended Events session: Progress Report End/Error + Command End around one refresh, for `tools/trace_processing.py` |
| `mcp_powerbi_modeling_readonly.example.json` | Power BI Modeling MCP v1.0.2, pinned, `--readonly`, `--compatibility=Full`, host allow-list (`docs/agent-tooling.md`) |
| `te_model_changes.template.csx` | Tabular Editor script with one switch per section: A remove columns (+ `#"Removed Columns"` M step in every partition), B `EncodingHint=Value`, C `IsAvailableInMDX=false`, D measure rewrites, E optional dimension keep-lists. Fill the `CONFIG` lines. Idempotent; tolerates missing objects (logs `NOT FOUND`) |
| `process_sequence.template.json` | One transaction: `clearValues` on changed tables → `dataOnly` on **named** partitions (never the table, if a template partition exists) → one `calculate`. Clearing is what lets a new `EncodingHint` take effect |
| `measure_pairs.example.json` | Input for `tools/Compare-Measures.ps1`: query shapes (use the visual grains) and original/rewrite pairs |
| `check_sums.template.dax` | Totals to run before and after. Write the expected after-values in the change README first |
| `cube_source_view.template.sql` | One view per fact (`<schema>.vw_cube_<fact>`): only the used columns, the partition column, and the row filter every visual applies; header for reviewers; read-only validation query |
| `te_switch_to_views.template.csx` | Rewrites every partition of the listed tables to read its view. The template partition gets only Source; dated partitions keep their range in the framework's own text. BLOCKS a table if the view lacks a model column. Idempotent |
| `compare_databases.template.ps1` | Read-only side-by-side checks between production and an optimized copy (OK / DIFF), with a `{CUTOFF}` placeholder so only closed days are compared. Self-test it with both sides = production first |
| `framework_parse_simulation.example.sql` | Read-only replay of a framework that string-parses a template partition's M. Adapt the string logic to your framework, fill the placeholders, and parse the TMSL it prints |

Offline test of a TE script: `TabularEditor.exe model.bim -S script.csx -B after.bim`. Run it twice; the second run must report `TOTAL changes: 0`.

Side-by-side copy: generate the deploy script with `TabularEditor.exe optimized.bim -D server newDb -C -P -S -R -M -X out.json`, change `createOrReplace` to `create`, run it, then process with a script that skips template partitions. See `docs/LESSONS.md` ("Validate on a side-by-side copy").
