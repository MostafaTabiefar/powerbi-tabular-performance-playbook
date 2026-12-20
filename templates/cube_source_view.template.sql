/* Cube source view: one per fact table. See patterns/cube-source-views.md.
   Name: <schema>.vw_cube_<fact name>   (use your team's convention if it has one)

   Header to fill in for every view (reviewers need it):
   - consumer:          which cube / table / partitions read it
   - partition column:  the column the refresh framework filters on (must be returned)
   - removed columns:   and why (unused by: <reports>; no measure, relationship, sort-by or hierarchy uses them)
   - row filter:        the report filter it replaces, the visuals checked (tools/report_filters.py), rows removed (n, %)
   - validation:        new SELECT vs current source, aggregated per month, EXCEPT both ways = 0 / 0;
                        the cube with the report's own filter: CALCULATE(COUNTROWS(fact), <filter>) = COUNT(*) of the view
   - rollback:          DROP VIEW; nothing else changes
*/
CREATE VIEW <schema>.vw_cube_<fact_name>
AS
SELECT
    f.<key_column>,
    f.<dimension_key_1>,                -- relationship to <dim_1>
    f.<dimension_key_2>,
    f.<partition_date_column>,          -- the framework filters partitions on this column
    f.<measure_column_1>,
    f.<measure_column_2>
FROM <schema>.<fact_table> AS f
-- keep any join the current source has, even if it only filters (identical result first, tune later)
WHERE f.<status_key> IN (<key_1>, <key_2>);   -- = <dim>[<name>] IN {"<name_1>","<name_2>"}: the filter every visual applies
GO

/* Read-only validation before creating it: run the SELECT above as a derived table.
WITH n AS (SELECT <partition_date_column> / 100 AS ym, COUNT_BIG(*) AS rows, SUM(CAST(<measure_column_1> AS decimal(38,0))) AS s1
           FROM (<the SELECT above>) v GROUP BY <partition_date_column> / 100),
     o AS (SELECT <partition_date_column> / 100 AS ym, COUNT_BIG(*) AS rows, SUM(CAST(<measure_column_1> AS decimal(38,0))) AS s1
           FROM <current source> WHERE <same row filter> GROUP BY <partition_date_column> / 100)
SELECT (SELECT COUNT(*) FROM (SELECT * FROM n EXCEPT SELECT * FROM o) x) AS new_minus_old,
       (SELECT COUNT(*) FROM (SELECT * FROM o EXCEPT SELECT * FROM n) x) AS old_minus_new;
*/
