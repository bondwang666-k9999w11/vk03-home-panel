$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$python=Join-Path $root '.venv\Scripts\python.exe'
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /platform:x64 /codepage:65001 ('/win32manifest:'+(Join-Path $root 'studio.manifest')) ('/out:'+(Join-Path $root 'uninstall.exe')) /reference:Microsoft.CSharp.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Web.Extensions.dll (Join-Path $root 'Uninstall.cs') (Join-Path $root 'Registration.cs')
if($LASTEXITCODE -ne 0){throw 'Uninstaller build failed'}
& $python (Join-Path $root 'prepare_sensors.py')
if($LASTEXITCODE -ne 0){throw 'Hardware libraries failed verification'}
$dir=Join-Path $root 'sensors'
& $csc /nologo /target:winexe /platform:x64 ('/out:'+(Join-Path $dir 'StudioSensors.exe')) /reference:System.Web.Extensions.dll ('/reference:'+(Join-Path $dir 'LibreHardwareMonitorLib.dll')) (Join-Path $dir 'StudioSensors.cs')
if($LASTEXITCODE -ne 0){throw 'Sensor helper build failed'}
& $python (Join-Path $root 'prepare_sensors.py') --record-collector
if($LASTEXITCODE -ne 0){throw 'Sensor manifest generation failed'}
& $python -m PyInstaller --noconfirm --distpath (Join-Path $root 'dist-0.5.0') --workpath (Join-Path $root 'build') (Join-Path $root 'VK03Studio.spec')
if($LASTEXITCODE -ne 0){throw 'Application build failed'}
& $python (Join-Path $root 'package.py')
if($LASTEXITCODE -ne 0){throw 'Packaging failed'}
