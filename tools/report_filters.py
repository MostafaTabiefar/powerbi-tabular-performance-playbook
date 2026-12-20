"""Which rows of each fact table can a set of live-connected reports ever show?

For every visual it collects the filters that apply (report level + page level + visual level) and the fact
tables it reads. A visual reads a fact if it uses one of the fact's columns, or a measure that (directly or through
other measures) references the fact. Measures come from the model (--model) and from report-level measures
(config.modelExtensions).

Then, per fact table:
  - candidate view filters: a column (of the fact, or of a dimension that filters the fact) that EVERY visual
    reading the fact filters with an IN list (or NOT IN). The union of the allowed values is what the source
    view needs; all other values are never shown.
  - which visuals have no filter on that column (they are why a filter is NOT possible).
  - measures that remove filters (ALL / REMOVEFILTERS / ALLEXCEPT / ALLSELECTED / CROSSFILTER) and read the
    fact: their results can change if rows are removed from the source, so check them by hand.

Slicers are ignored (with no selection they show everything). Measure-value filters (e.g. [x] <> 0) cannot be
pushed into SQL and are ignored. Hidden pages are included (drill-through and tooltip pages are still visible).

usage: python -I report_filters.py <report.pbix | extracted_dir> [...] --model model.bim [--facts f1,f2] [--json out.json]
"""
import argparse, collections, io, json, os, re, sys, zipfile


def load_layout(path):
    if path.lower().endswith(".pbix"):
        with zipfile.ZipFile(path) as z:
            raw = z.read("Report/Layout")
    else:
        raw = open(os.path.join(path, "Report", "Layout"), "rb").read()
    return json.loads(raw.decode("utf-16-le").lstrip("﻿"))


def J(v):
    if isinstance(v, str) and v[:1] in "{[":
        try:
            return json.loads(v)
        except Exception:
            return None
    return v if v is not None else None


def ref(expr, aliases):
    """(entity, property, kind) of a Column / Measure / Aggregation(Column) expression"""
    if not isinstance(expr, dict):
        return None
    if "Aggregation" in expr:
        return ref(expr["Aggregation"].get("Expression"), aliases)
    for kind in ("Column", "Measure"):
        v = expr.get(kind)
        if isinstance(v, dict) and "Property" in v:
            sr = v.get("Expression", {}).get("SourceRef", {})
            ent = sr.get("Entity") or aliases.get(sr.get("Source"))
            return (ent, v["Property"], kind)
    if "HierarchyLevel" in expr:
        h = expr["HierarchyLevel"]
        sr = h.get("Expression", {}).get("Hierarchy", {}).get("Expression", {}).get("SourceRef", {})
        return (sr.get("Entity") or aliases.get(sr.get("Source")), h.get("Level"), "Column")
    return None


def literal(v):
    lit = v.get("Literal", {}).get("Value") if isinstance(v, dict) else None
    if lit is None:
        return None
    if lit.startswith("'") and lit.endswith("'"):
        return lit[1:-1]
    return re.sub(r"[LDM]$", "", lit)


def conditions(cond, aliases):
    """yield (entity, property, op, values) for In / Not In / = comparisons on columns"""
    if not isinstance(cond, dict):
        return
    if "And" in cond:
        for side in ("Left", "Right"):
            yield from conditions(cond["And"].get(side), aliases)
        return
    neg = False
    if "Not" in cond:
        neg, cond = True, cond["Not"].get("Expression", {})
    if "In" in cond:
        exprs = cond["In"].get("Expressions", [])
        vals = [literal(row[0]) for row in cond["In"].get("Values", []) if row]
        if len(exprs) == 1:
            r = ref(exprs[0], aliases)
            if r and r[2] == "Column":
                yield (r[0], r[1], "NOT IN" if neg else "IN", sorted(v for v in vals if v is not None))
    elif "Comparison" in cond:
        c = cond["Comparison"]
        r = ref(c.get("Left"), aliases)
        if r and r[2] == "Column" and c.get("ComparisonKind") == 0:
            v = literal(c.get("Right"))
            yield (r[0], r[1], "NOT IN" if neg else "IN", [v] if v is not None else [])


def filter_list(raw):
    out = []
    for f in J(raw) or []:
        flt = f.get("filter") if isinstance(f, dict) else None
        if not flt:
            continue
        aliases = {x.get("Name"): x.get("Entity") for x in flt.get("From", [])}
        for w in flt.get("Where", []):
            out.extend(conditions(w.get("Condition"), aliases))
    return out


def measure_graph(model, layouts):
    """measure name -> (home table, expression)"""
    ms = {}
    for t in model.get("tables", []):
        for m in t.get("measures", []):
            e = m.get("expression", "")
            ms[m["name"]] = (t["name"], "\n".join(e) if isinstance(e, list) else e)
    for L in layouts:
        cfg = J(L.get("config")) or {}
        for me in J(cfg.get("modelExtensions")) or []:
            for e in me.get("entities", []):
                for m in e.get("measures", []):
                    ms[m["name"]] = (e.get("name"), m.get("expression", ""))
    return ms


def tables_read(measure, ms, tables, seen=None):
    seen = seen or set()
    if measure in seen or measure not in ms:
        return set(), False
    seen.add(measure)
    expr = ms[measure][1]
    out = set()
    for t in tables:
        if re.search(r"(?<![\w'])'?" + re.escape(t) + r"'?\s*\[", expr):
            out.add(t)
    removes = bool(re.search(r"\b(ALL|ALLEXCEPT|ALLSELECTED|ALLNOBLANKROW|REMOVEFILTERS|CROSSFILTER)\s*\(", expr, re.I))
    for name in set(re.findall(r"(?<![\w'\]])\[([^\]]+)\]", expr)):
        sub, rm = tables_read(name, ms, tables, seen)
        out |= sub
        removes |= rm
    return out, removes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reports", nargs="+")
    ap.add_argument("--model", required=True, help="model.bim (to resolve measures and relationships)")
    ap.add_argument("--facts", help="comma-separated fact tables (default: tables whose name starts with fact)")
    ap.add_argument("--json")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    model = json.load(open(a.model, encoding="utf-8-sig"))["model"]
    tables = [t["name"] for t in model["tables"]]
    facts = a.facts.split(",") if a.facts else [t for t in tables if t.lower().startswith("fact")]
    layouts = [(r, load_layout(r)) for r in a.reports]
    ms = measure_graph(model, [L for _, L in layouts])
    # dims whose filters reach a fact through a relationship (one hop; enough for star schemas)
    reach = collections.defaultdict(set)
    for r in model.get("relationships", []):
        if r.get("isActive", True):
            reach[r["fromTable"]].add(r["toTable"])

    visuals = []   # (report, page, title, facts_read, filters, filter_removing_measures)
    for rep, L in layouts:
        rname = os.path.splitext(os.path.basename(os.path.normpath(rep)))[0]
        rep_f = filter_list(L.get("filters"))
        for s in L.get("sections", []):
            page = s.get("displayName", "?")
            if (J(s.get("config")) or {}).get("visibility") == 1:
                page += " (hidden)"
            page_f = filter_list(s.get("filters"))
            for v in s.get("visualContainers", []):
                sv = (J(v.get("config")) or {}).get("singleVisual", {})
                vt = sv.get("visualType", "?")
                if "slicer" in vt.lower():
                    continue
                q = sv.get("prototypeQuery", {}) or {}
                aliases = {x.get("Name"): x.get("Entity") for x in q.get("From", [])}
                read, removers = set(), set()
                for sel in q.get("Select", []):
                    r = ref(sel, aliases)
                    if not r:
                        continue
                    if r[2] == "Measure":
                        t, rm = tables_read(r[1], ms, tables)
                        read |= t | ({ms[r[1]][0]} if r[1] in ms and ms[r[1]][0] in facts and not t else set())
                        if rm:
                            removers.add(r[1])
                    elif r[0]:
                        read.add(r[0])
                fr = [t for t in read if t in facts]
                if not fr:
                    continue
                title = re.findall(r"'([^']+)'", json.dumps((sv.get("vcObjects") or {}).get("title", [{}])[0].get("properties", {}).get("text", {})))
                visuals.append({"report": rname, "page": page, "visual": f"{vt} {title[0] if title else ''}".strip(),
                                "facts": fr, "filters": rep_f + page_f + filter_list(v.get("filters")),
                                "filter_removing_measures": sorted(removers)})

    result = {}
    for fact in facts:
        vs = [v for v in visuals if fact in v["facts"]]
        if not vs:
            result[fact] = {"visuals": 0, "note": "no visual reads this table"}
            continue
        relevant = lambda ent: ent == fact or ent in reach.get(fact, set())
        cols = collections.defaultdict(list)   # (entity, column) -> [(visual idx, op, values)]
        for i, v in enumerate(vs):
            for ent, prop, op, vals in v["filters"]:
                if relevant(ent):
                    cols[(ent, prop)].append((i, op, vals))
        cands, blockers = [], {}
        for (ent, prop), hits in cols.items():
            filtered = {i for i, op, _ in hits if op == "IN"}
            missing = [vs[i] for i in range(len(vs)) if i not in filtered]
            if not missing:
                # per visual the allowed set is the intersection of its IN lists; the view needs the union
                per_visual = collections.defaultdict(lambda: None)
                for i, op, vals in hits:
                    if op == "IN":
                        per_visual[i] = set(vals) if per_visual[i] is None else per_visual[i] & set(vals)
                union = sorted(set().union(*per_visual.values()))
                cands.append({"column": f"{ent}[{prop}]", "keep_values": union})
            else:
                blockers[f"{ent}[{prop}]"] = [f"{m['report']} / {m['page']} / {m['visual']}" for m in missing][:10]
        result[fact] = {"visuals": len(vs), "candidate_view_filters": cands,
                        "not_possible_because_unfiltered_visuals": blockers,
                        "check_measures_that_remove_filters": sorted({m for v in vs for m in v["filter_removing_measures"]})}

    for fact, r in result.items():
        print(f"===== {fact}: {r['visuals']} visual(s)")
        if "note" in r:
            print("   ", r["note"]); continue
        for c in r["candidate_view_filters"]:
            print(f"    CANDIDATE  {c['column']} IN {c['keep_values']}")
        if not r["candidate_view_filters"]:
            print("    no column is filtered by every visual -> no row filter")
        for col, vis in r["not_possible_because_unfiltered_visuals"].items():
            print(f"    not possible on {col}: {len(vis)} visual(s) without it, e.g. {vis[0]}")
        if r["check_measures_that_remove_filters"]:
            print(f"    CHECK measures that remove filters: {r['check_measures_that_remove_filters']}")
    if a.json:
        json.dump({"facts": result, "visuals": visuals}, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
