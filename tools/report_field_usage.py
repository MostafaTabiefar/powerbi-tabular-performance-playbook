"""List every model field (column / measure / hierarchy) a live-connected PBIX report uses.
Walks Report/Layout (UTF-16 JSON) including the JSON strings nested inside it (config, filters, query,
dataTransforms), resolves query aliases (From: Name -> Entity) and records where each field is used.
usage: python -I report_field_usage.py <extracted_report_dir> [...] --out usage.json"""
import json, os, sys, collections

def load_layout(d):
    raw = open(d + "/Report/Layout", "rb").read()
    return json.loads(raw.decode("utf-16-le").lstrip("﻿"))

def maybe_json(v):
    if isinstance(v, str) and v[:1] in "{[":
        try: return json.loads(v)
        except Exception: return v
    return v

def walk(node, aliases, ctx, out, ext):
    node = maybe_json(node)
    if isinstance(node, dict):
        if isinstance(node.get("From"), list):
            aliases = dict(aliases)
            for f in node["From"]:
                if isinstance(f, dict) and "Entity" in f: aliases[f.get("Name")] = f["Entity"]
        for kind in ("Column", "Measure", "Hierarchy", "HierarchyLevel"):
            v = node.get(kind)
            if isinstance(v, dict) and "Property" in v or (kind == "HierarchyLevel" and isinstance(v, dict)):
                expr = v.get("Expression", {})
                if kind == "HierarchyLevel":
                    expr = expr.get("Hierarchy", {}).get("Expression", {}); prop = v.get("Level")
                else:
                    prop = v.get("Property")
                sr = expr.get("SourceRef", {})
                ent = sr.get("Entity") or aliases.get(sr.get("Source"), "?" + str(sr.get("Source")))
                out[(ent, prop, kind)].add(ctx)
        # report-level (thin report) measures
        if "modelExtensions" in node:
            for me in maybe_json(node["modelExtensions"]) or []:
                for e in me.get("entities", []):
                    for m in e.get("measures", []):
                        ext.append({"table": e.get("name"), "name": m.get("name"), "expression": m.get("expression")})
        for k, v in node.items():
            walk(v, aliases, ctx, out, ext)
    elif isinstance(node, list):
        for v in node: walk(v, aliases, ctx, out, ext)

result = {}
args = [a for a in sys.argv[1:] if not a.startswith("--")]
outp = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "report_field_usage.json"
args = [a for a in args if a != outp]
for d in args:
    lay = load_layout(d)
    out = collections.defaultdict(set); ext = []
    walk({k: v for k, v in lay.items() if k != "sections"}, {}, "report", out, ext)
    for s in lay.get("sections", []):
        page = s.get("displayName")
        walk({k: v for k, v in s.items() if k != "visualContainers"}, {}, f"{page} | page", out, ext)
        for vc in s.get("visualContainers", []):
            cfg = maybe_json(vc.get("config", "{}"))
            vt = (cfg.get("singleVisual") or {}).get("visualType") or ("group" if "singleVisualGroup" in cfg else "?")
            walk(vc, {}, f"{page} | {vt}", out, ext)
    name = os.path.basename(os.path.normpath(d))
    result[name] = {"pages": [s.get("displayName") for s in lay.get("sections", [])],
                    "fields": [{"table": t, "field": f, "kind": k, "used_in": sorted(c)} for (t, f, k), c in sorted(out.items())],
                    "report_measures": ext}
    print(f"== {name}: {len(result[name]['pages'])} pages, {len(out)} fields, {len(ext)} report measures")
json.dump(result, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
