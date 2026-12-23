"""Unit tests for tools/trace_queries.py and tools/trace_processing.py on synthetic traces.

    python -I -m unittest discover -s tests        (from the repository root)
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FX = os.path.join(HERE, "fixtures")


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tools", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tq, tp = load("trace_queries"), load("trace_processing")


class TraceQueries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {r["id"]: r for r in tq.analyze(tq.read_all([os.path.join(FX, "trace_queries.xml")]))}

    def test_reads_profiler_xml(self):
        self.assertEqual(len(self.rows), 4)
        self.assertEqual([self.rows[i]["kind"] for i in (1, 2, 3, 4)], ["DAX", "DAX", "DAX", "MDX"])

    def test_se_union_and_internal_scans(self):
        q = self.rows[1]                       # scans 50-250 and 200-400 overlap -> 350 ms; subclass 10 ignored
        self.assertEqual((q["se_ms"], q["fe_ms"], q["se_queries"], q["callbacks"]), (350, 2050, 2, 1))
        self.assertTrue(any(s.startswith("FE-bound") for s in q["signals"]))
        self.assertTrue(any(s.startswith("CallbackDataID") for s in q["signals"]))

    def test_session_and_time_matching(self):
        q2, q3 = self.rows[2], self.rows[3]    # same SPID, the time window separates them
        self.assertEqual((q2["se_queries"], q2["se_ms"], q2["se_cache_hits"]), (12, 600, 1))
        self.assertEqual((q3["se_queries"], q3["se_ms"], q3["se_cache_hits"]), (12, 480, 0))
        self.assertTrue(any(s.startswith("many SE queries") for s in q2["signals"]))

    def test_shapes_ignore_literals(self):
        self.assertEqual(self.rows[2]["shape"], self.rows[3]["shape"])
        self.assertNotEqual(self.rows[1]["shape"], self.rows[2]["shape"])

    def test_measures_not_columns(self):
        self.assertEqual(self.rows[1]["measures"], ["Delivery Days", "Median Delivery Days"])
        self.assertEqual(self.rows[2]["measures"], ["Net Amount", "Orders"])
        self.assertEqual(self.rows[4]["measures"], ["Net Amount"])
        top = tq.measures(list(self.rows.values()))[:2]
        self.assertEqual({(m["measure"], m["total_ms"]) for m in top}, {("Delivery Days", 2400), ("Median Delivery Days", 2400)})
        net = [m for m in tq.measures(list(self.rows.values())) if m["measure"] == "Net Amount"][0]
        self.assertEqual((net["queries"], net["total_ms"]), (3, 1850))

    def test_mdx_se_bound_and_materialization(self):
        q = self.rows[4]
        self.assertEqual(q["se_rows_max"], 2_500_000)
        self.assertTrue(any(s.startswith("SE-bound") for s in q["signals"]))
        self.assertTrue(any(s.startswith("large SE") for s in q["signals"]))

    def test_xevents_csv_export(self):
        rows = tq.analyze(tq.read_all([os.path.join(FX, "trace_queries_xe.csv")]))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["duration_ms"], rows[0]["se_ms"], rows[0]["fe_ms"]), (2400, 350, 2050))

    def test_xevents_xml(self):
        xml = ('<events><event name="QueryEnd" timestamp="2026-01-05T10:00:01.000Z">'
               '<data name="EventSubclass"><value>3</value></data><data name="Duration"><value>1000</value></data>'
               '<data name="SPID"><value>7</value></data><data name="TextData"><value>EVALUATE ROW("x", [Sales])</value></data></event>'
               '<event name="VertiPaqSEQueryEnd" timestamp="2026-01-05T10:00:00.900Z">'
               '<data name="EventSubclass"><value>0</value></data><data name="Duration"><value>400</value></data>'
               '<data name="SPID"><value>7</value></data></event></events>')
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "xe.xml")
            with open(p, "w", encoding="utf-8") as f:
                f.write(xml)
            r = tq.analyze(tq.read_all([p]))[0]
        self.assertEqual((r["se_ms"], r["fe_ms"], r["measures"]), (400, 600, ["Sales"]))

    def test_cli_writes_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            out = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "trace_queries.py"),
                                  os.path.join(FX, "trace_queries.xml"), "--out", d], capture_output=True, text=True, check=True).stdout
            self.assertIn("queries: 4", out)
            for f in ("queries.csv", "shapes.csv", "measures.csv", "trace_queries.json"):
                self.assertTrue(os.path.exists(os.path.join(d, f)), f)
            self.assertEqual(json.load(open(os.path.join(d, "trace_queries.json"), encoding="utf-8"))["queries"][0]["id"], 1)


class TraceProcessing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = tp.analyze(tq.read_all([os.path.join(FX, "trace_processing.xml")]))
        cls.r["hints"] = tp.hints(cls.r, max_par=None)

    def test_phases(self):
        ph = self.r["phases"]
        self.assertEqual((ph["window_ms"], ph["data_load_ms"], ph["post_load_ms"], ph["commit_ms"]), (47000, 32500, 12000, 1000))
        self.assertEqual((ph["partitions"], ph["peak_concurrent_reads"]), (3, 2))

    def test_partitions(self):
        p = {x["partition"]: x for x in self.r["partitions"]}
        q1 = p["fact_sales 2026 Q1"]
        self.assertEqual((q1["table"], q1["duration_ms"], q1["rows"], q1["execute_sql_ms"], q1["compress_ms"]),
                         ("fact_sales", 31000, 3_000_000, 19500, 2000))
        self.assertEqual(self.r["partitions"][0]["partition"], "fact_sales 2026 Q1")
        t = {x["table"]: x for x in self.r["tables"]}
        self.assertEqual((t["fact_sales"]["partitions"], t["fact_sales"]["span_ms"]), (2, 31000))

    def test_hints(self):
        h = " ".join(self.r["hints"])
        self.assertIn("Source-bound", h)
        self.assertIn("critical path", h)
        self.assertNotIn("one at a time", h)
        self.assertIn("maxParallelism=2", " ".join(tp.hints(self.r, max_par=2)))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            out = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "trace_processing.py"),
                                  os.path.join(FX, "trace_processing.xml"), "--out", d], capture_output=True, text=True, check=True).stdout
            self.assertIn("refresh window 47000 ms", out)
            self.assertTrue(os.path.exists(os.path.join(d, "partitions.csv")))


if __name__ == "__main__":
    unittest.main()
