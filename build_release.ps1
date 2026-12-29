param([string]$Python = (Join-Path $PSScriptRoot '.venv\Scripts\python.exe'))
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /platform:x64 /codepage:65001 ('/win32manifest:'+(Join-Path $root 'studio.manifest')) ('/out:'+(Join-Path $root 'uninstall.exe')) /reference:Microsoft.CSharp.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll (Join-Path $root 'Uninstall.cs') (Join-Path $root 'Registration.cs')
if($LASTEXITCODE -ne 0){throw 'Uninstaller build failed'}
& (Join-Path $root 'build_sensors.ps1') -Python $python
if($LASTEXITCODE -ne 0){throw 'Sensor helper build failed'}
& $python -m PyInstaller --noconfirm --distpath (Join-Path $root 'dist-0.5.2') --workpath (Join-Path $root 'build') (Join-Path $root 'VK03Studio.spec')
if($LASTEXITCODE -ne 0){throw 'Application build failed'}
& $python (Join-Path $root 'package.py')
if($LASTEXITCODE -ne 0){throw 'Packaging failed'}
