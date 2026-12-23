"""Time every table and partition of a Tabular refresh (processing) from an exported Progress Report trace.

Input: the same formats as trace_queries.py (Profiler Trace XML, XEvents XML, XEvents CSV exported from SSMS),
with Progress Report End events (id 6) captured during one refresh. See docs/TRACING.md.
EventSubclass values used (Microsoft Learn, "Progress Reports Data Columns"):
    17 ReadData (IntegerData = rows read)   25 ExecuteSQL (the source query)   44 Compress Segment
    54 Hierarchy processing   46/47 relationship build   59 Tabular object processing   1 Process
    6 Commit / 57 Tabular transaction commit   58 Sequence point
A partition is an object that has a ReadData (17) event; its table is the last element of its ObjectPath.

Output: a text report on stdout; with --out also partitions.csv, tables.csv and trace_processing.json.
    the refresh window (first start -> last end) and its phases: data load, post-load (hierarchies, relationships,
    calculations) and commit
    per partition: duration, rows, rows/s, ExecuteSQL vs ReadData time, compression time, share of the window
    per table: partitions, summed time, first start -> last end
    concurrency: the most partitions reading at the same time (compare with maxParallelism)
    hints: source-bound partitions, a critical-path partition, serial loading, a long post-load phase

    python -I trace_processing.py refresh_trace.xml [--top 20] [--max-parallelism 4] [--out out/refresh]
Standard library only. Reads files; never connects to a server.
"""
import argparse
import csv
import importlib.util
import json
import os
import sys
from collections import defaultdict

_spec = importlib.util.spec_from_file_location("trace_queries", os.path.join(os.path.dirname(os.path.abspath(__file__)), "trace_queries.py"))
tq = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tq)

READ, SQL, COMPRESS, HIER, REL_PREP, REL_BUILD, OBJ, PROCESS, COMMIT, TCOMMIT, SEQ = 17, 25, 44, 54, 46, 47, 59, 1, 6, 57, 58
POST_LOAD = {HIER, REL_PREP, REL_BUILD, 53}


def ms(a, b):
    return (b - a).total_seconds() * 1000 if a and b else 0.0


def split_path(p):
    p = p or ""
    sep = "." if p.count(".") >= p.count(",") else ","
    return [x.strip() for x in p.split(sep) if x.strip()]


def analyze(events):
    ev = [e for e in events if e["event"] in ("progressreportend", "progressreporterror") and e.get("start") and e.get("end")]
    if not ev:
        return None
    win_s, win_e = min(e["start"] for e in ev), max(e["end"] for e in ev)
    by_obj = defaultdict(list)
    for e in ev:
        by_obj[(e.get("object_path") or "", e.get("object_name") or "")].append(e)
    parts = []
    for (path, name), es in by_obj.items():
        reads = [e for e in es if e.get("subclass") == READ]
        if not reads:
            continue
        s, t = min(e["start"] for e in es), max(e["end"] for e in es)
        own = [e for e in es if e.get("subclass") in (PROCESS, OBJ)]
        dur = max([e.get("duration") or 0 for e in own] + [ms(s, t)])
        read_ms = sum(e.get("duration") or 0 for e in reads)
        sql_ms = sum(e.get("duration") or 0 for e in es if e.get("subclass") == SQL)
        comp_ms = sum(e.get("duration") or 0 for e in es if e.get("subclass") == COMPRESS)
        rows = max((e.get("integer_data") or 0) for e in reads)
        segs = split_path(path)
        failed = any(e["event"] == "progressreporterror" or e.get("success") == 0 for e in es)
        parts.append({"table": segs[-1] if segs else "", "partition": name, "start": s, "end": t, "duration_ms": round(dur),
                      "rows": rows, "rows_per_s": round(rows / (read_ms / 1000)) if read_ms else 0,
                      "execute_sql_ms": sql_ms, "read_ms": read_ms, "compress_ms": comp_ms,
                      "share_of_window_pct": round(100 * dur / ms(win_s, win_e), 1) if ms(win_s, win_e) else 0,
                      "failed": failed})
    parts.sort(key=lambda p: -p["duration_ms"])
    tables = defaultdict(list)
    for p in parts:
        tables[p["table"]].append(p)
    tabs = sorted(({"table": t, "partitions": len(ps), "sum_ms": sum(p["duration_ms"] for p in ps),
                    "span_ms": round(ms(min(p["start"] for p in ps), max(p["end"] for p in ps))),
                    "rows": sum(p["rows"] for p in ps)} for t, ps in tables.items()), key=lambda x: -x["span_ms"])
    reads = [e for e in ev if e.get("subclass") == READ]
    load_s, load_e = min(e["start"] for e in reads), max(e["end"] for e in reads)
    post = [e for e in ev if e.get("subclass") in POST_LOAD and e["start"] >= load_e]
    commits = [e for e in ev if e.get("subclass") in (COMMIT, TCOMMIT)]
    points = sorted([(e["start"], 1) for e in reads] + [(e["end"], -1) for e in reads], key=lambda x: (x[0], x[1]))
    cur = peak = 0
    for _, d in points:
        cur += d
        peak = max(peak, cur)
    phases = {"window_ms": round(ms(win_s, win_e)), "data_load_ms": round(ms(load_s, load_e)),
              "post_load_ms": round(ms(min(e["start"] for e in post), max(e["end"] for e in post))) if post else 0,
              "commit_ms": max((e.get("duration") or 0) for e in commits) if commits else 0,
              "peak_concurrent_reads": peak, "partitions": len(parts),
              "start": win_s.isoformat(), "end": win_e.isoformat()}
    return {"phases": phases, "partitions": parts, "tables": tabs}


def hints(r, max_par=None):
    out, ph, parts = [], r["phases"], r["partitions"]
    for p in parts:
        if p["read_ms"] and p["execute_sql_ms"] >= 0.5 * p["read_ms"] and p["duration_ms"] >= 10_000:
            out.append(f"{p['table']}/{p['partition']}: the source query takes {p['execute_sql_ms']} of {p['read_ms']} ms reading. "
                       "Source-bound: check the view/query, its indexes and folding (patterns/cube-source-views.md)")
    if parts and parts[0]["share_of_window_pct"] >= 50 and len(parts) > 1:
        p = parts[0]
        out.append(f"{p['table']}/{p['partition']} is {p['share_of_window_pct']}% of the window: the critical path. "
                   "Split it (smaller date ranges) or refresh it less often")
    if ph["partitions"] > 1 and ph["peak_concurrent_reads"] == 1:
        out.append("partitions were read one at a time: check maxParallelism, one TMSL command per table, "
                   "or a refresh-type order that breaks parallelism (clearValues -> dataOnly -> calculate)")
    if max_par and ph["peak_concurrent_reads"] >= max_par:
        out.append(f"concurrency reached maxParallelism={max_par}: if the source and memory have headroom, a higher value may help")
    if ph["window_ms"] and ph["post_load_ms"] >= 0.3 * ph["window_ms"]:
        out.append("post-load (hierarchies, relationships, calculated columns/tables) is >= 30% of the window: "
                   "check calculated columns, attribute hierarchies (IsAvailableInMDX) and 'calculate' on the whole database")
    if any(p["failed"] for p in parts):
        out.append("some partitions report an error: read Progress Report Error before tuning")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--max-parallelism", type=int, help="the maxParallelism the refresh ran with, if known")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    r = analyze(tq.read_all(a.files))
    if not r:
        print("no Progress Report End events with start and end times found")
        return 1
    r["hints"] = hints(r, a.max_parallelism)
    ph = r["phases"]
    print(f"refresh window {ph['window_ms']} ms ({ph['start']} -> {ph['end']}) | partitions {ph['partitions']} | "
          f"peak concurrent reads {ph['peak_concurrent_reads']}")
    print(f"phases: data load {ph['data_load_ms']} ms | post-load {ph['post_load_ms']} ms | commit {ph['commit_ms']} ms")
    print(f"\nTop {min(a.top, len(r['partitions']))} partitions by duration")
    print(f"{'table':20} {'partition':24} {'dur_ms':>8} {'rows':>10} {'rows/s':>8} {'sql_ms':>7} {'read_ms':>8} {'comp_ms':>7} {'%win':>5}")
    for p in r["partitions"][: a.top]:
        print(f"{p['table'][:20]:20} {p['partition'][:24]:24} {p['duration_ms']:>8} {p['rows']:>10} {p['rows_per_s']:>8} "
              f"{p['execute_sql_ms']:>7} {p['read_ms']:>8} {p['compress_ms']:>7} {p['share_of_window_pct']:>5}")
    print("\nTables by span (first start -> last end)")
    for t in r["tables"][: a.top]:
        print(f"  {t['table']:24} partitions {t['partitions']:<3} span {t['span_ms']} ms  summed {t['sum_ms']} ms  rows {t['rows']}")
    print("\nHints (hypotheses to verify):")
    for h in r["hints"] or ["none"]:
        print("  - " + h)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        cols = ["table", "partition", "start", "end", "duration_ms", "rows", "rows_per_s", "execute_sql_ms", "read_ms",
                "compress_ms", "share_of_window_pct", "failed"]
        with open(os.path.join(a.out, "partitions.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for p in r["partitions"]:
                w.writerow({k: (p[k].isoformat() if hasattr(p[k], "isoformat") else p[k]) for k in cols})
        with open(os.path.join(a.out, "tables.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["table", "partitions", "span_ms", "sum_ms", "rows"])
            w.writeheader()
            w.writerows(r["tables"])
        with open(os.path.join(a.out, "trace_processing.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, default=str)
        print(f"\nwritten: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
