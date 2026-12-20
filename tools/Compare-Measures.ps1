<#
.SYNOPSIS
  Compare an original measure with a rewrite on the same visual-shaped queries: same result? how fast?
  Read-only: every query is a DEFINE MEASURE query, the model is never changed.
.DESCRIPTION
  For each pair and each query shape it runs the original and the rewrite, records the first run and the best
  of the warm runs (client wall clock), and compares the result sets order-independently: SHA256 of the sorted rows,
  every cell typed and at full precision (BLANK is not 0, 1 is not 1.0), plus the row count. -DoubleDigits rounds
  doubles only when you decide a summation-order difference is acceptable; say so in the change README.
  Do not trust a rewrite unless same_result is True for every shape. A query over -Timeout seconds fails the run:
  record it as "did not finish", not as a speed-up.
.EXAMPLE
  .\Compare-Measures.ps1 -Server myssas\tabular -Database Sales -PairsFile ..\templates\measure_pairs.example.json -Runs 3 -OutCsv ..\out\perf.csv
.NOTES
  Variable names must not collide with DAX functions (LASTDATE, VALUES, ...): "VAR lastDate" is a syntax error.
#>
param(
    [Parameter(Mandatory)][string]$Server, [Parameter(Mandatory)][string]$Database,
    [Parameter(Mandatory)][string]$PairsFile, [int]$Runs = 3, [string]$OutCsv, [string]$AdomdPath,
    [int]$Timeout = 900, [int]$DoubleDigits = -1
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'adomd.ps1'); Import-Adomd $AdomdPath
$cfg = Get-Content -Raw $PairsFile | ConvertFrom-Json
$cn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=$Server;Catalog=$Database"
$cn.Open()
function Invoke-Q([string]$q) {
    $cmd = $cn.CreateCommand(); $cmd.CommandText = $q; $cmd.CommandTimeout = $Timeout
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $rd = $cmd.ExecuteReader(); $lines = New-Object Collections.Generic.List[string]; $n = 0
    while ($rd.Read()) {
        $n++; $sb = New-Object Text.StringBuilder
        for ($i = 0; $i -lt $rd.FieldCount; $i++) {
            $v = $rd.GetValue($i); $inv = [Globalization.CultureInfo]::InvariantCulture
            if ($v -is [double] -and $DoubleDigits -ge 0) { $v = [math]::Round($v, $DoubleDigits) }
            $cell = if ($null -eq $v -or $v -is [DBNull]) { 'BLANK' }
                    elseif ($v -is [double]) { 'double:' + $v.ToString('R', $inv) }
                    elseif ($v -is [IFormattable]) { $v.GetType().Name + ':' + $v.ToString($null, $inv) }
                    else { $v.GetType().Name + ':' + [string]$v }
            [void]$sb.Append("$($cell.Length):$cell;")          # length prefix: no separator ambiguity
        }
        $lines.Add($sb.ToString())
    }
    $rd.Close(); $sw.Stop()
    $lines.Sort([StringComparer]::Ordinal)          # row order is not part of the result
    $text = [string]::Join("`n", $lines)
    [pscustomobject]@{ ms = $sw.ElapsedMilliseconds; rows = $n; hash = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($text))) }
}
$out = @()
try {
    foreach ($p in $cfg.pairs) {
        foreach ($shape in $cfg.shapes) {
            $res = @{}
            foreach ($ver in 'orig', 'v2') {
                $expr = if ($ver -eq 'orig') { $p.orig } else { $p.v2 }
                $q = "DEFINE MEASURE $($p.table)[__m] = $expr`nEVALUATE $($shape.query.Replace('{M}', '[__m]'))"
                $first = Invoke-Q $q; $warm = @(); for ($i = 1; $i -lt $Runs; $i++) { $warm += (Invoke-Q $q).ms }
                $res[$ver] = [pscustomobject]@{ first = $first.ms; warm = ($warm | Measure-Object -Minimum).Minimum; rows = $first.rows; hash = $first.hash }
            }
            $row = [pscustomobject]@{ measure = $p.name; shape = $shape.name; rows = $res.orig.rows
                orig_first_ms = $res.orig.first; orig_warm_ms = $res.orig.warm; v2_first_ms = $res.v2.first; v2_warm_ms = $res.v2.warm
                same_result = ($res.orig.rows -eq $res.v2.rows -and $res.orig.hash -eq $res.v2.hash) }
            $out += $row
            Write-Host ("{0,-24} {1,-16} same={2}  orig {3}/{4} ms  v2 {5}/{6} ms" -f $row.measure, $row.shape, $row.same_result, $row.orig_first_ms, $row.orig_warm_ms, $row.v2_first_ms, $row.v2_warm_ms)
        }
    }
} finally { $cn.Close() }
if ($OutCsv) { $out | Export-Csv -NoTypeInformation -Encoding UTF8 $OutCsv }
$out | Format-Table -AutoSize | Out-String -Width 300
