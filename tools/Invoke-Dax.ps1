<#
.SYNOPSIS  Run a read-only DAX or DMV query against a Tabular model; print a table or write CSV.
.EXAMPLE   .\Invoke-Dax.ps1 -Server myssas\tabular -Database Sales -Query 'EVALUATE ROW("n", COUNTROWS(fact_sales))'
           .\Invoke-Dax.ps1 -Server myssas\tabular -Database Sales -File checks.dax -Csv out\before.csv
#>
param(
    [Parameter(Mandatory)][string]$Server, [Parameter(Mandatory)][string]$Database,
    [string]$Query, [string]$File, [string]$Csv, [int]$Timeout = 600, [string]$AdomdPath
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'adomd.ps1'); Import-Adomd $AdomdPath
if ($File) { $Query = Get-Content -Raw $File }
$cn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=$Server;Catalog=$Database"
$cn.Open()
try {
    $cmd = $cn.CreateCommand(); $cmd.CommandText = $Query; $cmd.CommandTimeout = $Timeout
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $da = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdDataAdapter $cmd
    $dt = New-Object System.Data.DataTable
    [void]$da.Fill($dt); $sw.Stop()
    $rows = $dt | Select-Object * -ExcludeProperty RowError, RowState, Table, ItemArray, HasErrors
    if ($Csv) { $rows | Export-Csv -NoTypeInformation -Encoding UTF8 $Csv; "{0} rows -> {1}" -f $dt.Rows.Count, $Csv }
    else { $rows | Format-Table -AutoSize | Out-String -Width 400 }
    "-- {0} rows, {1:n0} ms (client wall clock)" -f $dt.Rows.Count, $sw.ElapsedMilliseconds
} finally { $cn.Close() }
