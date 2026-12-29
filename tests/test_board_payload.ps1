# Windows PowerShell or pwsh (.NET Framework), after build_sensors.ps1. Reflection only.
# Never execute either Main, call SCM, open the board, or request elevation.
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$dir=Join-Path $root 'sensors'
$setup=[Reflection.Assembly]::Load([IO.File]::ReadAllBytes((Join-Path $dir 'StudioBoardSetup.exe')))
$expected=@{}
$libraries=Get-Content -LiteralPath (Join-Path $dir 'libraries.json') -Raw | ConvertFrom-Json
foreach ($p in $libraries.PSObject.Properties) { $expected['payload.'+$p.Name]=$p.Value }
$expected['payload.StudioBoardService.exe.config']=(Get-FileHash -LiteralPath (Join-Path $dir 'StudioSensors.exe.config')).Hash
$expected['payload.StudioBoardService.exe']=(Get-FileHash -LiteralPath (Join-Path $root 'build\board\StudioBoardService.exe')).Hash
$names=$setup.GetManifestResourceNames()
if ($names.Count -ne $expected.Count) {throw 'Invalid number of resources'}
foreach ($name in $names) {
    $stream=$setup.GetManifestResourceStream($name)
    try {
        if ((Get-FileHash -InputStream $stream).Hash -ne $expected[$name]) {throw "Invalid resource: $name"}
    } finally { $stream.Dispose() }
}
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$test=Join-Path $root 'build\board\TestBoardPayload.exe'
& $csc /nologo /target:exe /platform:x64 /reference:System.ServiceProcess.dll ('/out:'+$test) (Join-Path $PSScriptRoot 'test_board_payload.cs')
if ($LASTEXITCODE -ne 0) {throw 'Board payload test build failed'}
$frames=@(& $test (Join-Path $dir 'StudioBoardSetup.exe'))
if ($LASTEXITCODE -ne 0 -or $frames.Count -ne 2) {throw 'Board payload test failed'}
$n=0
foreach ($frame in $frames) {
    $obj=$frame | ConvertFrom-Json
    $n++
    if ($obj.pid -le 0 -or $obj.seq -ne $n -or $obj.sample.values.cpu_temp -ne 57.3 -or
        $obj.sample.values.cpu_fan -ne 1200 -or $obj.sample.state -ne 'ok') {throw 'Invalid sample'}
    Write-Output $frame
}
