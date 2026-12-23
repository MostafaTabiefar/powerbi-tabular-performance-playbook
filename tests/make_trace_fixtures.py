"""Writes the synthetic trace fixtures used by test_trace_tools.py (no real server, model or user).

    python -I tests/make_trace_fixtures.py
Files (tests/fixtures/):
    trace_queries.xml       Profiler "Trace XML File": 4 queries (3 DAX, 1 MDX) with their VertiPaq SE events
    trace_queries_xe.csv    the first query again, as an SSMS export of an XEvents .xel to CSV
    trace_processing.xml    Profiler "Trace XML File": one refresh of 3 partitions, hierarchies, relationship, commit
"""
import csv
import os
from datetime import datetime, timedelta
from xml.sax.saxutils import escape

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
T0 = datetime(2026, 1, 5, 10, 0, 0)
P0 = datetime(2026, 1, 6, 2, 0, 0)
IDS = {"Query End": 10, "VertiPaq SE Query End": 83, "VertiPaq SE Query Cache Match": 85, "Progress Report End": 6}


def ts(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}+00:00"


def at(base, ms):
    return base + timedelta(milliseconds=ms)


def ev(name, cols):
    body = "".join(f'<Column id="0" name="{k}">{escape(str(v))}</Column>' for k, v in cols.items())
    return f'    <Event id="{IDS[name]}" name="{name}">{body}</Event>\n'


def trace_xml(events):
    return ('<?xml version="1.0" encoding="utf-16"?>\n<TraceData xmlns="http://tempuri.org/TracePersistence.xsd">\n'
            '  <Header><TraceProvider name="Microsoft Analysis Services" MajorVersion="16" /></Header>\n  <Events>\n'
            + "".join(events) + "  </Events>\n</TraceData>\n")


def query(spid, start_ms, dur, sub, text, cpu):
    s = at(T0, start_ms)
    return ("Query End", {"EventSubclass": sub, "StartTime": ts(s), "EndTime": ts(at(s, dur)), "Duration": dur, "CPUTime": cpu,
                          "SPID": spid, "DatabaseName": "DemoSales", "ApplicationName": "DemoClient", "Success": 1, "TextData": text})


def se(spid, start_ms, dur, sub=0, text="SET DC_KIND=\"AUTO\"; SELECT ... FROM 'fact_sales';"):
    s = at(T0, start_ms)
    return ("VertiPaq SE Query End", {"EventSubclass": sub, "StartTime": ts(s), "EndTime": ts(at(s, dur)), "Duration": dur,
                                      "CPUTime": dur, "SPID": spid, "DatabaseName": "DemoSales", "TextData": text})


Q1 = ("DEFINE MEASURE fact_sales[Median Delivery Days] = MEDIANX ( SUMMARIZE ( fact_sales, fact_sales[order_id], \"d\", "
      "[Delivery Days] ), [d] )\nEVALUATE SUMMARIZECOLUMNS ( 'dim_date'[month_name], \"Median\", [Median Delivery Days] )")
Q2 = "EVALUATE SUMMARIZECOLUMNS ( dim_date[month_name], TREATAS ( { \"2026\" }, dim_date[year] ), \"Net\", [Net Amount], \"Orders\", [Orders] )"
Q3 = Q2.replace("2026", "2025")
Q4 = "SELECT [Measures].[Net Amount] ON 0, [dim_customer].[segment].Members ON 1 FROM [Model]"


def query_events():
    out = [query(101, 0, 2400, 3, Q1, 2300),
           se(101, 50, 200, text="SELECT ... [CallbackDataID ( ... )] FROM 'fact_sales';"),
           se(101, 200, 200), se(101, 60, 180, sub=10)]                      # union 350 ms; the internal scan is ignored
    out.append(query(102, 1000, 900, 3, Q2, 700))
    out += [se(102, 1010 + k * 60, 50) for k in range(12)]                 # 12 scans, 600 ms
    s = at(T0, 1500)
    out.append(("VertiPaq SE Query Cache Match", {"EventSubclass": 0, "CurrentTime": ts(s), "SPID": 102, "DatabaseName": "DemoSales"}))
    out.append(query(102, 3000, 800, 3, Q3, 600))
    out += [se(102, 3010 + k * 50, 40) for k in range(12)]                 # 480 ms
    out.append(query(103, 5000, 150, 0, Q4, 140))
    out.append(se(103, 5010, 120, text="SELECT ... FROM 'fact_sales'; Estimated size ( volume, marshalling bytes ) : 2500000, 20000000"))
    return out


def prog(sub, path, name, start, end, rows=None):
    c = {"EventSubclass": sub, "StartTime": ts(at(P0, start)), "EndTime": ts(at(P0, end)), "Duration": end - start,
         "CPUTime": end - start, "ObjectPath": path, "ObjectName": name, "DatabaseName": "DemoSales", "Success": 1, "SPID": 201}
    if rows is not None:
        c["IntegerData"] = rows
    return ("Progress Report End", c)


def processing_events():
    f, d = "localhost.DemoSales.Model.fact_sales", "localhost.DemoSales.Model.dim_customer"
    return [prog(1, f, "fact_sales 2026 Q1", 0, 31000), prog(25, f, "fact_sales 2026 Q1", 500, 20000),
            prog(17, f, "fact_sales 2026 Q1", 500, 30000, 3_000_000), prog(44, f, "fact_sales 2026 Q1", 10000, 11000),
            prog(44, f, "fact_sales 2026 Q1", 29000, 30000),
            prog(1, f, "fact_sales 2026 Q2", 800, 12000), prog(25, f, "fact_sales 2026 Q2", 1000, 3000),
            prog(17, f, "fact_sales 2026 Q2", 1000, 11000, 1_000_000),
            prog(1, d, "dim_customer", 31000, 33500), prog(17, d, "dim_customer", 31500, 33000, 50_000),
            prog(54, d, "customer_id", 34000, 44000), prog(47, "localhost.DemoSales.Model", "r_sales_customer", 44000, 46000),
            prog(6, "localhost", "DemoSales", 46000, 47000)]


def main():
    os.makedirs(FX, exist_ok=True)
    with open(os.path.join(FX, "trace_queries.xml"), "w", encoding="utf-16") as fh:
        fh.write(trace_xml([ev(n, c) for n, c in query_events()]))
    with open(os.path.join(FX, "trace_processing.xml"), "w", encoding="utf-16") as fh:
        fh.write(trace_xml([ev(n, c) for n, c in processing_events()]))
    names = {"Query End": "QueryEnd", "VertiPaq SE Query End": "VertiPaqSEQueryEnd"}
    cols = ["name", "timestamp", "EventSubclass", "StartTime", "Duration", "CPUTime", "SPID", "DatabaseName", "TextData"]
    with open(os.path.join(FX, "trace_queries_xe.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for n, c in query_events()[:4]:
            row = dict(c, name=names[n], timestamp=c["EndTime"].replace("T", " "))
            row["StartTime"] = c["StartTime"].replace("T", " ")
            w.writerow(row)
    print("written:", FX)


if __name__ == "__main__":
    main()
