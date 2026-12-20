"""Summarize a TMSL CREATE script (.xmla/.bim): tables, columns, partitions, measures, relationships.
usage: python -I model_summary.py <model.xmla> [--full]"""
import json, sys
p = sys.argv[1]
d = json.load(open(p, encoding="utf-8-sig"))
m = (d.get("create", {}).get("database") or d)["model"]
print("tables:", len(m["tables"]), "| relationships:", len(m.get("relationships", [])), "| roles:", len(m.get("roles", [])))
for t in m["tables"]:
    cols = t.get("columns", [])
    ms = t.get("measures", [])
    print(f"\n## {t['name']}  hidden={t.get('isHidden',False)} cols={len(cols)} measures={len(ms)} hier={len(t.get('hierarchies',[]))}")
    for pt in t.get("partitions", []):
        src = pt["source"]
        q = src.get("query") or src.get("expression")
        if isinstance(q, list): q = "\n".join(q)
        print(f"   [partition] {pt['name']} mode={pt.get('mode','import')} type={src.get('type')}")
        print("      " + (q or "").replace("\n", "\n      ")[:1500])
    for c in cols:
        flags = []
        if c.get("isHidden"): flags.append("hidden")
        if c.get("type") == "calculated": flags.append("CALC: " + (c["expression"] if isinstance(c["expression"], str) else " ".join(c["expression"]))[:200])
        if c.get("type") == "rowNumber": continue
        if c.get("sortByColumn"): flags.append("sortBy=" + c["sortByColumn"])
        if c.get("isAvailableInMdx") is False: flags.append("noMDX")
        if c.get("encodingHint"): flags.append("enc=" + c["encodingHint"])
        if c.get("summarizeBy"): flags.append("sum=" + c["summarizeBy"])
        print(f"   {c['name']:<45} {c.get('dataType','?'):<9} src={c.get('sourceColumn','')} {' '.join(flags)}")
    for h in t.get("hierarchies", []):
        print(f"   [hier] {h['name']}: " + ", ".join(l["column"] for l in h["levels"]))
    if "--full" in sys.argv:
        for x in ms:
            e = x["expression"] if isinstance(x["expression"], str) else "\n".join(x["expression"])
            print(f"   [measure] {x['name']} {'hidden' if x.get('isHidden') else ''} := {e.strip()[:400]}")
print("\n## relationships")
for r in m.get("relationships", []):
    print(f"   {r['fromTable']}[{r['fromColumn']}] -> {r['toTable']}[{r['toColumn']}] {r.get('crossFilteringBehavior','oneDirection')} active={r.get('isActive',True)} {r.get('fromCardinality','many')}:{r.get('toCardinality','one')}")
for ro in m.get("roles", []):
    print("role", ro["name"], ro.get("modelPermission"), [ (tp["name"], tp.get("filterExpression")) for tp in ro.get("tablePermissions", [])])
print("expressions:", [e["name"] for e in m.get("expressions", [])])
print("annotations:", [a["name"] for a in m.get("annotations", [])])
