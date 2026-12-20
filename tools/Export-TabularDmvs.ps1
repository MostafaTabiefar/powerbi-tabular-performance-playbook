<#
.SYNOPSIS
  Exports the storage and TMSCHEMA DMVs of an Analysis Services Tabular / Power BI model to CSV (read-only).
.EXAMPLE
  .\Export-TabularDmvs.ps1 -Server "myssas\tabular" -Database "Sales" -OutDir .\dmv
  .\Export-TabularDmvs.ps1 -Server "localhost:54321" -Database "<guid>" -OutDir .\dmv     # Power BI Desktop
.NOTES
  The CSVs describe YOUR model (names, sizes, row counts): keep them out of git (.gitignore does).
#>
param(
    [Parameter(Mandatory)] [string]$Server,
    [Parameter(Mandatory)] [string]$Database,
    [string]$OutDir = '.\dmv',
    [string]$AdomdPath
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'adomd.ps1'); Import-Adomd $AdomdPath
New-Item -ItemType Directory -Force $OutDir | Out-Null
$dmvs = [ordered]@{
    'segments'        = 'SELECT * FROM $SYSTEM.DISCOVER_STORAGE_TABLE_COLUMN_SEGMENTS'
    'storage_columns' = 'SELECT * FROM $SYSTEM.DISCOVER_STORAGE_TABLE_COLUMNS'
    'storage_tables'  = 'SELECT * FROM $SYSTEM.DISCOVER_STORAGE_TABLES'
    'tables'          = 'SELECT * FROM $SYSTEM.TMSCHEMA_TABLES'
    'columns'         = 'SELECT * FROM $SYSTEM.TMSCHEMA_COLUMNS'
    'partitions'      = 'SELECT * FROM $SYSTEM.TMSCHEMA_PARTITIONS'      # RefreshedTime (UTC) per partition: rebuild the refresh timeline
    'relationships'   = 'SELECT * FROM $SYSTEM.TMSCHEMA_RELATIONSHIPS'
    'measures'        = 'SELECT * FROM $SYSTEM.TMSCHEMA_MEASURES'
    'calc_dependency' = 'SELECT * FROM $SYSTEM.DISCOVER_CALC_DEPENDENCY'
}
$cn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=$Server;Catalog=$Database"
$cn.Open()
try {
    foreach ($name in $dmvs.Keys) {
        $cmd = $cn.CreateCommand(); $cmd.CommandText = $dmvs[$name]
        $da = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdDataAdapter $cmd
        $dt = New-Object System.Data.DataTable
        [void]$da.Fill($dt)
        $path = Join-Path $OutDir "$name.csv"
        $dt | Select-Object * -ExcludeProperty RowError, RowState, Table, ItemArray, HasErrors | Export-Csv -NoTypeInformation -Encoding UTF8 $path
        '{0,-16} {1,8} rows -> {2}' -f $name, $dt.Rows.Count, $path
    }
} finally { $cn.Close() }
