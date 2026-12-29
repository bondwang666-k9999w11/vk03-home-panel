# Rebuild just the sensor helpers. Does not install or start the Windows service.
param([string]$Python = (Join-Path $PSScriptRoot '.venv\Scripts\python.exe'))
$ErrorActionPreference = 'Stop'
$dir = Join-Path $PSScriptRoot 'sensors'
$work = Join-Path $PSScriptRoot 'build\board'
New-Item -ItemType Directory -Path $work -Force | Out-Null
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$prepare = Join-Path $PSScriptRoot 'prepare_sensors.py'
& $Python $prepare
if ($LASTEXITCODE -ne 0) {throw 'Hardware libraries failed verification'}
$common = @('/nologo','/target:winexe','/platform:x64','/codepage:65001','/optimize+')
$sampler = @('/reference:System.Web.Extensions.dll',('/reference:'+(Join-Path $dir 'LibreHardwareMonitorLib.dll')), (Join-Path $dir 'StudioSensors.cs'))
& $csc @common ('/out:'+(Join-Path $dir 'StudioSensors.exe')) @sampler
if ($LASTEXITCODE -ne 0) {throw 'Sensor helper build failed'}
$service = Join-Path $work 'StudioBoardService.exe'
& $csc @common ('/out:'+$service) /main:StudioBoardService /reference:System.ServiceProcess.dll @sampler (Join-Path $dir 'StudioBoardService.cs')
if ($LASTEXITCODE -ne 0) {throw 'Board service build failed'}
$resources = @(('/resource:'+$service+',payload.StudioBoardService.exe'),('/resource:'+(Join-Path $dir 'StudioSensors.exe.config')+',payload.StudioBoardService.exe.config'))
$libraries = Get-Content -LiteralPath (Join-Path $dir 'libraries.json') -Raw | ConvertFrom-Json
foreach ($name in $libraries.PSObject.Properties.Name) {
    $resources += '/resource:'+(Join-Path $dir $name)+',payload.'+$name
}
& $csc @common ('/out:'+(Join-Path $dir 'StudioBoardSetup.exe')) ('/win32manifest:'+(Join-Path $dir 'board.manifest')) /reference:System.ServiceProcess.dll @resources (Join-Path $dir 'StudioBoardSetup.cs')
if ($LASTEXITCODE -ne 0) {throw 'Board service manager build failed'}
& $Python $prepare --record-collector
if ($LASTEXITCODE -ne 0) {throw 'Sensor manifest generation failed'}
