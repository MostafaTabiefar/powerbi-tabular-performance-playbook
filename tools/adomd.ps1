# Shared helper: load the ADOMD.NET client. Order: -AdomdPath, GAC, then SSMS 19-22 / SSDT install folders.
# LoadFrom (not Add-Type): Add-Type fails on the SSMS 21/22 DLL with ReflectionTypeLoadException.
function Import-Adomd([string]$AdomdPath) {
    if ('Microsoft.AnalysisServices.AdomdClient.AdomdConnection' -as [type]) { return }
    if ($AdomdPath) { [void][System.Reflection.Assembly]::LoadFrom($AdomdPath); return }
    $null = [System.Reflection.Assembly]::LoadWithPartialName('Microsoft.AnalysisServices.AdomdClient')
    if ('Microsoft.AnalysisServices.AdomdClient.AdomdConnection' -as [type]) { return }
    $roots = @("$env:ProgramFiles\Microsoft SQL Server Management Studio 22", "$env:ProgramFiles\Microsoft SQL Server Management Studio 21",
               "${env:ProgramFiles(x86)}\Microsoft SQL Server Management Studio 19", "${env:ProgramFiles(x86)}\Microsoft SQL Server Management Studio 18")
    foreach ($r in $roots) {
        if (-not (Test-Path $r)) { continue }
        $dll = Get-ChildItem $r -Recurse -Filter 'Microsoft.AnalysisServices.AdomdClient.dll' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($dll) { [void][System.Reflection.Assembly]::LoadFrom($dll.FullName); return }
    }
    throw 'ADOMD.NET not found. Install SSMS or pass -AdomdPath <...\Microsoft.AnalysisServices.AdomdClient.dll>'
}
