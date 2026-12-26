param([string]$OutDir=(Join-Path $PSScriptRoot '..\build\probe'),[switch]$Test)
$ErrorActionPreference='Stop'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$common=@('/nologo','/platform:x64','/codepage:65001','/optimize+','/reference:System.Windows.Forms.dll','/reference:System.Drawing.dll',('/win32manifest:'+(Join-Path $PSScriptRoot 'probe.manifest')),(Join-Path $PSScriptRoot 'ScreenProbe.cs'))
$probe=Join-Path $OutDir 'VK03-ScreenProbe-1.0.0-win64.exe'
& $csc /target:winexe ('/out:'+$probe) @common
if($LASTEXITCODE){throw 'Probe build failed'}
if($Test){
    $suite=Join-Path $OutDir 'TestProbe.exe'
    & $csc /target:exe /main:VK03Probe.Tests ('/out:'+$suite) @common (Join-Path $PSScriptRoot 'TestProbe.cs')
    if($LASTEXITCODE){throw 'Test build failed'}
    & $suite
    if($LASTEXITCODE){throw 'Probe tests failed'}
}
Get-FileHash -Algorithm SHA256 -LiteralPath $probe
