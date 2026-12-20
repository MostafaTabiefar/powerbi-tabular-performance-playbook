-- EXAMPLE, READ-ONLY: replays the string logic of an in-house partition framework on a proposed template partition M
-- and prints the createOrReplace TMSL it would send for the next period. Copy YOUR framework's string handling here
-- verbatim; this file reproduces one real framework (LF split, '$in$' marker, special-case for #"Removed Columns").
-- Fill: $(Tbl) table, $(Col) partition column, $(TplText) template M with newlines written as '~' and quotes doubled.
-- Generate the filled .sql with a script (sqlcmd -v breaks on quotes), run with: sqlcmd -S <server> -E -C -y 0 -i filled.sql
-- No table is read or written; nothing is executed against SSAS.
SET NOCOUNT ON;
DECLARE @CubeDatabaseName NVARCHAR(128) = N'<db>', @CubeTableName NVARCHAR(128) = N'$(Tbl)',
        @partition_name NVARCHAR(MAX) = N'$(Tbl)-2027 - Season1', @column_name_last NVARCHAR(128) = N'$(Col)',
        @start_date_id NVARCHAR(MAX) = N'20270101', @end_date_id NVARCHAR(MAX) = N'20270401';
DECLARE @query_ex NVARCHAR(MAX) = REPLACE(N'$(TplText)', N'~', NCHAR(10));
SET @query_ex = TRIM(@query_ex);
SET @query_ex = REPLACE(REPLACE(@query_ex, CHAR(13), '#'), CHAR(10), '$');
WHILE CHARINDEX('  ', @query_ex) > 0 SET @query_ex = REPLACE(@query_ex, '  ', ' ');
WHILE CHARINDEX('^^', @query_ex) > 0 SET @query_ex = REPLACE(@query_ex, '^^', '^');
DECLARE @query_exppp NVARCHAR(MAX) = REPLACE(REPLACE(REPLACE(REPLACE(@query_ex, '"Removed Columns"', '@'), '"Filtered Rows"', '!'), '^', '$'), ' ', '*');
DECLARE @query_exp NVARCHAR(MAX) = N'"' + REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(SUBSTRING(@query_exppp, 0, CHARINDEX('$in$', @query_exppp)), '"', '\"'), ',$', ',","'), '$', '","'), '*', ' '), '@', '\"Removed Columns\"'), '!', '\"Filtered Rows\"');
DECLARE @query_after_exp NVARCHAR(MAX) = REPLACE(REPLACE(REPLACE((SUBSTRING(@query_exppp, (CHARINDEX('$in$', @query_exppp) + 4), LEN(@query_exppp))), '!', '\"Filtered Rows\"'), '@', '\"Removed Columns\"'), '*', '');
DECLARE @XMLA NVARCHAR(MAX);
IF (CHARINDEX('Removed', @query_exp) > 0)
  SELECT @XMLA = N'{"createOrReplace": {"object": {"database": "' + @CubeDatabaseName + N'","table": "' + @CubeTableName + N'","partition": "' + @partition_name + N'"},"partition": {"name": "' + @partition_name + N'","source": {"type": "m","expression": [' + @query_exp + N',","    #\"Filtered Rows1\" =Table.SelectRows(#\"Removed Columns\" ,each [' + @column_name_last + N']>=' + @start_date_id + N' and","[' + @column_name_last + N']<' + @end_date_id + N'  ) ","in","    #\"Filtered Rows1\""]}}}}';
ELSE
  SELECT @XMLA = N'{"createOrReplace": {"object": {"database": "' + @CubeDatabaseName + N'","table": "' + @CubeTableName + N'","partition": "' + @partition_name + N'"},"partition": {"name": "' + @partition_name + N'","source": {"type": "m","expression": [' + @query_exp + N',","    #\"Filtered Rows1\" = Table.SelectRows(' + @query_after_exp + N' ,each [' + @column_name_last + N']>=' + @start_date_id + N' and","[' + @column_name_last + N']<' + @end_date_id + N'  ) ","in","    #\"Filtered Rows1\""]}}}}';
SELECT @XMLA AS tmsl;
