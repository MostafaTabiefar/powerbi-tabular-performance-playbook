<#
.SYNOPSIS
  Offline test of a Tabular Editor C# script on a local .bim: run it, check "TOTAL changes: N", save the result,
  then run it again on the result and require "TOTAL changes: 0" (idempotent). No server connection.
.DESCRIPTION
  The script under test must print a line "TOTAL changes: <n>" (the templates in templates/ do).
  The edited model is written with TOM's JsonSerializer.SerializeDatabase from inside the script run, not with -B:
  the TE2 CLI -B save failed on models whose name and ID differ only by case, and this keeps the real ID.
.EXAMPLE
  .\Test-TeScript.ps1 -Model .\model.bim -Script ..\templates\te_model_changes.template.csx -Expected 7 -OutModel .\out\after.bim
.NOTES
  A run counts as failed on exit code <> 0, compiler errors, "Script execution error", "Unhandled Exception",
  a different change count, or a missing output file. Logs go next to -OutModel.
#>
param(
    [Parameter(Mandatory)][string]$Model,
    [Parameter(Mandatory)][string]$Script,
    [Parameter(Mandatory)][int]$Expected,
    [Parameter(Mandatory)][string]$OutModel,
    [string]$TabularEditor = "${env:ProgramFiles(x86)}\Tabular Editor\TabularEditor.exe"
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $TabularEditor)) { throw "Tabular Editor not found: $TabularEditor (pass -TabularEditor)" }
$outDir = Split-Path -Parent ([IO.Path]::GetFullPath($OutModel)); New-Item -ItemType Directory -Force $outDir | Out-Null

function Invoke-Run([string]$in, [string]$out, [int]$want, [string]$tag) {
    $out = [IO.Path]::GetFullPath($out)
    $runner = Join-Path $outDir "$tag.runner.csx"
    $save = @'
var __db = Model.Database.GetType().GetProperty("TOMDatabase").GetValue(Model.Database, null);
var __ser = System.AppDomain.CurrentDomain.GetAssemblies().Select(a => a.GetType("Microsoft.AnalysisServices.Tabular.JsonSerializer")).First(t => t != null);
var __m = __ser.GetMethods().Where(x => x.Name == "SerializeDatabase").OrderBy(x => x.GetParameters().Length).First();
var __p = __m.GetParameters(); var __a = new object[__p.Length]; __a[0] = __db;
for (int __i = 1; __i < __p.Length; __i++) __a[__i] = __p[__i].HasDefaultValue ? __p[__i].DefaultValue : null;
System.IO.File.WriteAllText(@"__OUT__", (string)__m.Invoke(null, __a));
'@.Replace('__OUT__', $out.Replace('"', '""'))
    [IO.File]::WriteAllText($runner, [IO.File]::ReadAllText((Resolve-Path -LiteralPath $Script)) + [Environment]::NewLine + $save, (New-Object Text.UTF8Encoding $false))
    if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out }
    $log = Join-Path $outDir "$tag.log"; $err = Join-Path $outDir "$tag.stderr.log"
    $p = Start-Process -FilePath $TabularEditor -ArgumentList @("`"$((Resolve-Path -LiteralPath $in).Path)`"", '-S', "`"$runner`"") `
         -WindowStyle Hidden -Wait -PassThru -RedirectStandardOutput $log -RedirectStandardError $err
    $txt = [IO.File]::ReadAllText($log) + [IO.File]::ReadAllText($err)
    if ($p.ExitCode -ne 0 -or $txt -match 'compilation errors|error CS\d|Script execution error|Unhandled Exception' -or
        $txt -notmatch "TOTAL changes: $want(\D|$)" -or -not (Test-Path -LiteralPath $out)) {
        throw "$tag failed (expected $want changes):`n$txt"
    }
    "$tag OK: $want change(s) -> $out"
}
Invoke-Run $Model $OutModel $Expected 'first_run'
Invoke-Run $OutModel (Join-Path $outDir 'second_run.bim') 0 'second_run'
