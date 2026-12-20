<#
.SYNOPSIS  Read-only. Runs the same DAX checks on two Tabular databases (e.g. production and an optimized copy)
           and prints them side by side with OK / DIFF.
.DESCRIPTION
  The checks file is a DAX query that returns two columns: a check name and a value. Write {CUTOFF} where the
  closed-day cutoff should go, so a database that keeps loading can be compared with a static copy. Example:

    DEFINE VAR __cut = {CUTOFF}
    EVALUATE
    CALCULATETABLE(
      UNION(
        ROW("check","fact rows",   "v", COUNTROWS(Sales)),
        ROW("check","amount",      "v", SUM(Sales[Amount])),
        ROW("check","[My Measure]","v", [My Measure])
      ),
      'Date'[DateKey] < __cut
    )

.EXAMPLE  & .\compare_databases.template.ps1 -Server srv\inst -OldDb Sales -NewDb Sales_optimized -ChecksFile checks.dax
.EXAMPLE  # self-test first: both sides = production, every row must be OK
          & .\compare_databases.template.ps1 -Server srv\inst -OldDb Sales -NewDb Sales -ChecksFile checks.dax
#>
param(
    [Parameter(Mandatory)] [string]$Server,
    [Parameter(Mandatory)] [string]$OldDb,
    [Parameter(Mandatory)] [string]$NewDb,
    [Parameter(Mandatory)] [string]$ChecksFile,
    [string]$Cutoff = (Get-Date -Format 'yyyyMMdd'),   # replaces {CUTOFF}; use the format of your date key
    [double]$RelTolerance = 1e-9,
    [string]$Csv
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\tools\adomd.ps1'); Import-Adomd

$query = (Get-Content -Raw $ChecksFile).Replace('{CUTOFF}', $Cutoff)

function Get-Checks([string]$db) {
    $cn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=$Server;Catalog=$db"
    $cn.Open()
    try {
        $cmd = $cn.CreateCommand(); $cmd.CommandText = $query; $cmd.CommandTimeout = 900
        $da = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdDataAdapter $cmd
        $dt = New-Object System.Data.DataTable; [void]$da.Fill($dt)
        $h = [ordered]@{}; foreach ($r in $dt.Rows) { $h["$($r[0])"] = $r[1] }; $h
    } finally { $cn.Close() }
}
function Test-Same($a, $b) {
    if ("$a" -eq "$b") { return $true }
    $x = 0.0; $y = 0.0
    if (-not ([double]::TryParse("$a", [ref]$x) -and [double]::TryParse("$b", [ref]$y))) { return $false }
    [math]::Abs($x - $y) -le $RelTolerance * [math]::Max(1, [math]::Abs($x))
}

$old = Get-Checks $OldDb; $new = Get-Checks $NewDb
$res = foreach ($k in (@($old.Keys) + @($new.Keys) | Select-Object -Unique)) {
    [pscustomobject]@{ check = $k; old = $old[$k]; new = $new[$k]; match = $(if (Test-Same $old[$k] $new[$k]) { 'OK' } else { 'DIFF' }) }
}
Write-Host "Cutoff $Cutoff  |  $OldDb vs $NewDb  |  $(@($res | Where-Object match -eq 'DIFF').Count) differences"
$res | Format-Table -AutoSize | Out-String -Width 220 | Write-Host
if ($Csv) { $res | Export-Csv -NoTypeInformation -Encoding UTF8 $Csv }
