"""Rank slow DAX/MDX queries and measures from an exported Analysis Services trace, with the SE/FE split.

Input (one or more files; the format is detected from the content):
    Profiler trace saved as XML   File > Save As > Trace XML File (root <TraceData>, <Event name=".."><Column name="..">)
    XEvents as XML                <event name="QueryEnd" timestamp=".."><data name="Duration"><value>..</value></data>
                                  (an event_file read with sys.fn_xe_file_target_read_file, or a ring_buffer target)
    XEvents exported to CSV       SSMS: open the .xel, then Extended Events > Export to > CSV File
                                  (an event-name column "name" or "EventClass" plus the event fields)
See docs/TRACING.md for how to capture and export. Events used:
    Query End (10)                   one row per query: Duration, CPUTime, TextData, EventSubclass 0 MDX / 3 DAX
    VertiPaq SE Query End (83)       storage engine scans: subclass 0 scan / 1 tabular query, 10 / 11 internal
    VertiPaq SE Query Cache Match (85)
SE events are matched to their query by RequestID or ActivityID when both carry one, else by SPID / SessionID /
ConnectionID and time containment. SE time is the union of the SE scan intervals (overlaps counted once; the sum of
durations when times are missing). FE time = query duration - SE time. Internal scans (10, 11) are not counted.

Output: a ranked text report on stdout; with --out also queries.csv, shapes.csv, measures.csv and trace_queries.json.
Measure attribution is a heuristic: every [Measure] a query references gets the whole query duration, so a measure
used by many slow queries rises to the top. Confirm with Compare-Measures.ps1 / Server Timings before rewriting.

    python -I trace_queries.py trace.xml [more.csv ...] [--top 20] [--min-ms 0] [--database Sales] [--out out/trace]
Standard library only. Reads files; never connects to a server.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone

EVENT_IDS = {"9": "querybegin", "10": "queryend", "82": "vertipaqsequerybegin", "83": "vertipaqsequeryend",
             "85": "vertipaqsequerycachematch", "5": "progressreportbegin", "6": "progressreportend",
             "8": "progressreporterror", "15": "commandbegin", "16": "commandend"}
QUERY_KIND = {0: "MDX", 1: "DMX", 2: "SQL", 3: "DAX"}
SE_USER_SUBCLASSES = {0, 1}          # 10 / 11 are internal scans that run inside a user scan
FIELD_ALIASES = {                     # normalized field name -> canonical key
    "eventclass": "event", "name": "event", "eventname": "event", "event": "event",
    "eventsubclass": "subclass", "starttime": "start", "endtime": "end", "currenttime": "current",
    "timestamp": "timestamp", "timestamputc": "timestamp", "duration": "duration", "cputime": "cpu",
    "textdata": "text", "databasename": "database", "spid": "spid", "sessionid": "session",
    "connectionid": "connection", "requestid": "request", "activityid": "activity",
    "applicationname": "application", "objectpath": "object_path", "objectname": "object_name",
    "objecttype": "object_type", "objectid": "object_id", "integerdata": "integer_data", "success": "success",
    "error": "error", "severity": "severity", "progresstotal": "progress_total", "jobid": "job",
}


def norm_name(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def norm_event(v):
    v = (v or "").strip()
    return EVENT_IDS.get(v, norm_name(v))


def parse_time(s):
    """ISO-ish timestamps from Profiler XML, XEvents and SSMS CSV. Returns an aware UTC datetime or None."""
    s = (s or "").strip()
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.(\d+))?\s*([+-]\d{2}:?\d{2})?$", s)
    if not m:
        return None
    date, clock, frac, tz = m.groups()
    frac = (frac or "0")[:6].ljust(6, "0")
    dt = datetime.strptime(f"{date} {clock}.{frac}", "%Y-%m-%d %H:%M:%S.%f")
    if tz:
        tz = tz.replace(":", "")
        sign = 1 if tz[0] == "+" else -1
        off = timedelta(hours=int(tz[1:3]), minutes=int(tz[3:5]))
        dt = dt.replace(tzinfo=timezone(sign * off))
    else:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_int(v):
    try:
        return int(float(str(v).strip().replace(",", "")))
    except (TypeError, ValueError):
        return None


def canon(raw):
    """raw dict (any field names) -> normalized event dict."""
    e = {}
    for k, v in raw.items():
        key = FIELD_ALIASES.get(norm_name(k))
        if key and v not in (None, ""):
            e.setdefault(key, v)
    e["event"] = norm_event(e.get("event", ""))
    for k in ("subclass", "duration", "cpu", "spid", "connection", "integer_data", "success", "error", "object_type"):
        if k in e:
            iv = to_int(e[k])
            if iv is None and k == "subclass":            # SSMS CSV may show "3 - DAXQuery" or a name
                m = re.match(r"\s*(\d+)", str(e[k]))
                iv = int(m.group(1)) if m else None
            e[k] = iv
    for k in ("start", "end", "current", "timestamp"):
        e[k] = parse_time(e.get(k)) if isinstance(e.get(k), str) else e.get(k)
    end = e.get("end") or (e.get("timestamp") if e["event"].endswith("end") else None)
    start = e.get("start")
    dur = e.get("duration")
    if end is None and start is not None and dur is not None:
        end = start + timedelta(milliseconds=dur)
    if start is None and end is not None and dur is not None:
        start = end - timedelta(milliseconds=dur)
    e["start"], e["end"] = start, end
    if dur is None and start and end:
        e["duration"] = int((end - start).total_seconds() * 1000)
    return e


def strip_ns(tag):
    return tag.rsplit("}", 1)[-1]


def read_xml(path):
    root = ET.parse(path).getroot()
    out = []
    if strip_ns(root.tag) == "TraceData":                         # Profiler "Trace XML File"
        for ev in root.iter():
            if strip_ns(ev.tag) != "Event":
                continue
            raw = {"EventClass": ev.get("name") or ev.get("id") or ""}
            for col in ev:
                if strip_ns(col.tag) == "Column":
                    raw[col.get("name") or col.get("id")] = (col.text or "")
            out.append(canon(raw))
        return out
    for ev in root.iter():                                        # XEvents XML (event_data / ring_buffer)
        if strip_ns(ev.tag) != "event":
            continue
        raw = {"name": ev.get("name", ""), "timestamp": ev.get("timestamp", "")}
        for d in ev:
            if strip_ns(d.tag) not in ("data", "action"):
                continue
            val = None
            for c in d:
                if strip_ns(c.tag) == "value":
                    val = c.text
            raw[d.get("name", "")] = val if val is not None else (d.text or "")
        out.append(canon(raw))
    return out


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [canon(r) for r in csv.DictReader(f)]


def read_trace(path):
    with open(path, "rb") as f:
        head = f.read(512).lstrip(b"\xef\xbb\xbf\xff\xfe\x00 \r\n\t")
    return read_xml(path) if head.startswith(b"<") else read_csv(path)


def read_all(paths):
    events = []
    for p in paths:
        events.extend(read_trace(p))
    return events


# ---------------------------------------------------------------- query analysis
STR_RE = re.compile(r'"(?:[^"]|"")*"')
COMMENT_RE = re.compile(r"//[^\n]*|--[^\n]*|/\*.*?\*/", re.S)
NUM_RE = re.compile(r"(?<![\w\]])\d+(?:\.\d+)?")
MEASURE_RE = re.compile(r"(?<![\w'\]\.])\[([^\]]+)\]")
MDX_MEASURE_RE = re.compile(r"\[Measures\]\.\[([^\]]+)\]", re.I)
DEFINE_MEASURE_RE = re.compile(r"MEASURE\s+(?:'[^']+'|\w+)\s*\[([^\]]+)\]", re.I)
SE_SIZE_RE = re.compile(r"Estimated size[^:]*:\s*([\d,]+)", re.I)


def fingerprint(text):
    t = COMMENT_RE.sub(" ", text or "")
    t = STR_RE.sub('"?"', t)
    t = NUM_RE.sub("0", t)
    t = re.sub(r"\s+", " ", t).strip().upper()
    return hashlib.sha1(t.encode("utf-8")).hexdigest()[:10]


def measures_in(text, kind):
    t = COMMENT_RE.sub(" ", text or "")
    if kind == "MDX":
        return sorted(set(MDX_MEASURE_RE.findall(t)))
    # "x", <expr> in SUMMARIZE/ADDCOLUMNS defines a column [x]; "x", [x] (an alias equal to the measure) does not
    names = set()
    for s in STR_RE.findall(t):
        n = s[1:-1].replace('""', '"')
        alias = re.compile(re.escape(s) + r"\s*,\s*\[" + re.escape(n) + r"\]")
        if t.count(s) > len(alias.findall(t)):
            names.add(n)
    t = STR_RE.sub('""', t)
    found = set(MEASURE_RE.findall(t)) | set(DEFINE_MEASURE_RE.findall(t))
    return sorted(found - (names - set(DEFINE_MEASURE_RE.findall(t))))


def union_ms(intervals):
    iv = sorted((s, e) for s, e in intervals if s and e and e >= s)
    total, cur_s, cur_e = 0.0, None, None
    for s, e in iv:
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += (cur_e - cur_s).total_seconds() * 1000
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += (cur_e - cur_s).total_seconds() * 1000
    return total


def same_session(q, se):
    for k in ("request", "activity"):
        if q.get(k) and se.get(k):
            return q[k] == se[k], True
    for k in ("spid", "session", "connection"):
        if q.get(k) is not None and se.get(k) is not None:
            return q[k] == se[k], False
    return True, False


def analyze(events, database=None, slack_ms=2):
    queries = [e for e in events if e["event"] == "queryend" and (not database or e.get("database") == database)]
    se_events = [e for e in events if e["event"] == "vertipaqsequeryend"]
    hits = [e for e in events if e["event"] == "vertipaqsequerycachematch"]
    slack = timedelta(milliseconds=slack_ms)
    rows = []
    for i, q in enumerate(queries):
        kind = QUERY_KIND.get(q.get("subclass"), "?")
        mine, mine_hits = [], 0
        for se in se_events:
            ok, by_id = same_session(q, se)
            if not ok:
                continue
            if not by_id and q.get("start") and q.get("end") and se.get("start") and se.get("end"):
                if not (se["start"] >= q["start"] - slack and se["end"] <= q["end"] + slack):
                    continue
            elif not by_id and not (q.get("start") and se.get("start")):
                continue
            mine.append(se)
        for h in hits:
            ok, by_id = same_session(q, h)
            t = h.get("current") or h.get("timestamp") or h.get("start")
            if ok and (by_id or (t and q.get("start") and q.get("end") and q["start"] - slack <= t <= q["end"] + slack)):
                mine_hits += 1
        user = [s for s in mine if s.get("subclass") is None or s.get("subclass") in SE_USER_SUBCLASSES]
        if all(s.get("start") and s.get("end") for s in user):
            se_ms = union_ms([(s["start"], s["end"]) for s in user])
        else:
            se_ms = float(sum(s.get("duration") or 0 for s in user))
        dur = q.get("duration") or 0
        se_ms = min(se_ms, dur) if dur else se_ms
        fe_ms = max(dur - se_ms, 0)
        se_cpu = sum(s.get("cpu") or 0 for s in user)
        callbacks = sum(1 for s in user if "callbackdataid" in (s.get("text") or "").lower())
        sizes = [to_int(m.group(1)) for s in user for m in [SE_SIZE_RE.search(s.get("text") or "")] if m]
        rows.append({
            "id": i + 1, "kind": kind, "database": q.get("database") or "", "application": q.get("application") or "",
            "start": q["start"].isoformat() if q.get("start") else "", "duration_ms": dur, "cpu_ms": q.get("cpu") or 0,
            "se_ms": round(se_ms), "fe_ms": round(fe_ms), "fe_pct": round(100.0 * fe_ms / dur, 1) if dur else 0.0,
            "se_queries": len(user), "se_cpu_ms": se_cpu, "se_cache_hits": mine_hits, "callbacks": callbacks,
            "se_rows_max": max(sizes) if sizes else 0, "success": q.get("success"),
            "shape": fingerprint(q.get("text")), "measures": measures_in(q.get("text"), kind),
            "text": re.sub(r"\s+", " ", q.get("text") or "").strip(),
        })
    for r in rows:
        r["signals"] = signals(r)
    return rows


def signals(r):
    """Trace signal -> likely cause. Hypotheses to verify, not verdicts (docs/TRACING.md has the full table)."""
    out = []
    if r["duration_ms"] and r["fe_pct"] >= 70:
        out.append("FE-bound: row-by-row DAX (iterators, context transition, IF/SWITCH per row)")
    if r["callbacks"]:
        out.append("CallbackDataID: FE called from a scan (IF/DIVIDE/SWITCH inside an iterator)")
    if r["se_queries"] >= 10:
        out.append("many SE queries: fusion failed or sibling measures scan separately")
    if r["duration_ms"] and r["fe_pct"] < 30 and r["se_queries"] and r["se_queries"] < 10:
        out.append("SE-bound: column cardinality, filters on tables instead of columns, data layout")
    if r["se_rows_max"] >= 1_000_000:
        out.append("large SE materialization: a scan returns far more rows than the result needs")
    if r["success"] == 0:
        out.append("query failed or was cancelled (check Error)")
    return out


def shapes(rows):
    g = defaultdict(list)
    for r in rows:
        g[r["shape"]].append(r)
    out = []
    for k, rs in g.items():
        d = sorted(x["duration_ms"] for x in rs)
        out.append({"shape": k, "count": len(rs), "total_ms": sum(d), "median_ms": d[len(d) // 2], "max_ms": d[-1],
                    "avg_fe_pct": round(sum(x["fe_pct"] for x in rs) / len(rs), 1),
                    "measures": sorted({m for x in rs for m in x["measures"]}), "example": rs[0]["text"][:300]})
    return sorted(out, key=lambda s: -s["total_ms"])


def measures(rows):
    g = defaultdict(list)
    for r in rows:
        for m in r["measures"]:
            g[m].append(r)
    out = []
    for m, rs in g.items():
        d = sorted(x["duration_ms"] for x in rs)
        out.append({"measure": m, "queries": len(rs), "total_ms": sum(d), "max_ms": d[-1],
                    "avg_fe_pct": round(sum(x["fe_pct"] for x in rs) / len(rs), 1)})
    return sorted(out, key=lambda x: (-x["total_ms"], x["measure"]))


def write_csv(path, rows, cols):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("; ".join(v) if isinstance(v, list) else v) for k, v in r.items()})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--min-ms", type=int, default=0, help="ignore queries faster than this")
    ap.add_argument("--database", help="only queries on this database")
    ap.add_argument("--out", help="folder for queries.csv, shapes.csv, measures.csv, trace_queries.json")
    a = ap.parse_args(argv)
    events = read_all(a.files)
    rows = [r for r in analyze(events, a.database) if r["duration_ms"] >= a.min_ms]
    rows.sort(key=lambda r: -r["duration_ms"])
    sh, ms = shapes(rows), measures(rows)
    total = sum(r["duration_ms"] for r in rows)
    print(f"events read: {len(events)} | queries: {len(rows)} | total query time: {total} ms")
    print(f"\nTop {min(a.top, len(rows))} queries by duration (SE = storage engine, FE = formula engine)")
    print(f"{'#':>3} {'kind':4} {'dur_ms':>8} {'SE_ms':>7} {'FE_ms':>7} {'FE%':>5} {'SEq':>4} {'cb':>3}  shape       signals")
    for n, r in enumerate(rows[: a.top], 1):
        print(f"{n:>3} {r['kind']:4} {r['duration_ms']:>8} {r['se_ms']:>7} {r['fe_ms']:>7} {r['fe_pct']:>5} "
              f"{r['se_queries']:>4} {r['callbacks']:>3}  {r['shape']}  {' | '.join(r['signals']) or '-'}")
    print("\nQuery shapes by total time (same text apart from literals)")
    for s in sh[: a.top]:
        print(f"  {s['shape']}  x{s['count']:<4} total {s['total_ms']} ms  median {s['median_ms']}  max {s['max_ms']}  "
              f"FE% {s['avg_fe_pct']}  {', '.join(s['measures'][:6])}")
    print("\nMeasures by total time of the queries that reference them (heuristic)")
    for m in ms[: a.top]:
        print(f"  [{m['measure']}]  queries {m['queries']}  total {m['total_ms']} ms  max {m['max_ms']}  FE% {m['avg_fe_pct']}")
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        qcols = ["id", "kind", "database", "application", "start", "duration_ms", "cpu_ms", "se_ms", "fe_ms", "fe_pct",
                 "se_queries", "se_cpu_ms", "se_cache_hits", "callbacks", "se_rows_max", "shape", "measures", "signals", "text"]
        write_csv(os.path.join(a.out, "queries.csv"), rows, qcols)
        write_csv(os.path.join(a.out, "shapes.csv"), sh, ["shape", "count", "total_ms", "median_ms", "max_ms", "avg_fe_pct", "measures", "example"])
        write_csv(os.path.join(a.out, "measures.csv"), ms, ["measure", "queries", "total_ms", "max_ms", "avg_fe_pct"])
        with open(os.path.join(a.out, "trace_queries.json"), "w", encoding="utf-8") as f:
            json.dump({"queries": rows, "shapes": sh, "measures": ms}, f, indent=1, default=str)
        print(f"\nwritten: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
