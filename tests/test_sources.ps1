$ErrorActionPreference='Stop'
. (Join-Path (Split-Path $PSScriptRoot -Parent) 'bridge\observations.ps1')
$results=@{sources=@{}}
$sensors=@(
 [pscustomobject]@{Name='CPU Package';SensorType='Temperature';Identifier='/intelcpu/0/temperature/0';Value=51},
 [pscustomobject]@{Name='CPU Package';SensorType='Power';Identifier='/intelcpu/0/power/0';Value=72},
 [pscustomobject]@{Name='CPU Fan';SensorType='Fan';Identifier='/lpc/fan/1';Value=1050},
 [pscustomobject]@{Name='GPU Fan';SensorType='Control';Identifier='/gpu-nvidia/0/control/0';Value=80},
 [pscustomobject]@{Name='GPU Fan';SensorType='Fan';Identifier='/gpu-amd/0/fan/0';Value=1200},
 [pscustomobject]@{Name='GPU Core';SensorType='Load';Identifier='/gpu-amd/0/load/0';Value=25},
 [pscustomobject]@{Name='GPU Memory';SensorType='Temperature';Identifier='/gpu-amd/0/temperature/1';Value=56},
 [pscustomobject]@{Name='DIMM 0';SensorType='Temperature';Identifier='/dimm/0/temperature/1';Value=42}
)
Add-HardwareSamples $results $sensors 'fixture'
if($results.cpu_temp -ne 51 -or $results.cpu_power -ne 72 -or $results.gpu_fan -ne 1200 -or $results.cpu_fan -ne 1050 -or $results.ram_temp -ne 42 -or $results.gpu -ne 25){throw 'Sensor mapping'}
function New-TestPlayer($id,$status){
 $p=[pscustomobject]@{SourceAppUserModelId=$id;Status=$status}
 Add-Member -InputObject $p -MemberType ScriptMethod -Name GetPlaybackInfo -Value {return @{PlaybackStatus=$this.Status}}
 return $p
}
$qq=New-TestPlayer 'QQMusic.exe' 'Paused'
$cloud=New-TestPlayer 'cloudmusic.exe' 'Playing'
$script:manager=[pscustomobject]@{Current=$qq;Sessions=@($qq,$cloud)}
Add-Member -InputObject $script:manager -MemberType ScriptMethod -Name GetSessions -Value {return $this.Sessions}
Add-Member -InputObject $script:manager -MemberType ScriptMethod -Name GetCurrentSession -Value {return $this.Current}
if((Get-PreferredSession 'auto') -ne $cloud -or (Get-PreferredSession 'system') -ne $qq -or (Get-PreferredSession 'netease') -ne $cloud -or (Get-PreferredSession 'qq') -ne $qq){throw 'Media selection'}
$script:manager.Sessions=@($qq)
if($null -ne (Get-PreferredSession 'netease')){throw 'Wrong fallback'}
Write-Output 'PASS sensor type/units, media selection, no wrong player fallback'

if((Select-TrackTitle @('CloudMusic','Song - Artist - CloudMusic')) -ne 'Song - Artist'){throw 'Track title selection'}
if($null -ne (Select-TrackTitle @('IME','QQMusic','CloudMusic'))){throw 'Empty caption handling'}
function Get-PlayerWindow([string]$Preference) {
 if($Preference -in @('netease','auto')){return @{source='cloudmusic';title='Song - Artist';status='Window';available=$false}}
}
if((Resolve-MediaSnapshot 'auto' $null).source -ne 'cloudmusic'){throw 'Automatic window fallback'}
if((Resolve-MediaSnapshot 'netease' $null).title -ne 'Song - Artist'){throw 'Explicit window fallback'}
if($null -ne (Resolve-MediaSnapshot 'system' $null)){throw 'Unexpected override of system preference'}
if($null -ne (Resolve-MediaSnapshot 'qq' $null)){throw 'Wrong player'}
$session=@{title='Playing track';status='Playing';source='QQMusic';available=$true}
if((Resolve-MediaSnapshot 'auto' $session).title -ne 'Playing track'){throw 'Playing session must win'}
$empty=@{title='';status='Playing';source='cloudmusic.exe';available=$true}
if((Resolve-MediaSnapshot 'netease' $empty).title -ne 'Song - Artist' -or -not $empty.available){throw 'Missing title should preserve controls'}
Write-Output 'PASS NetEase fallback, auto and explicit, real session priority and empty-title recovery'

$sample=@{sources=@{}}
Add-HardwareSamples $sample @(
 [pscustomobject]@{Name='Temperature Sensor Resolution';SensorType='Temperature';Identifier='/memory/dimm/0';Value=0.0625},
 [pscustomobject]@{Name='DIMM #0';SensorType='Temperature';Identifier='/memory/dimm/0';Value=39},
 [pscustomobject]@{Name='DIMM #1';SensorType='Temperature';Identifier='/memory/dimm/1';Value=45},
 [pscustomobject]@{Name='Thermal Sensor Critical Limit';SensorType='Temperature';Identifier='/memory/dimm/0';Value=100}
) 'fixture'
if($sample.ram_temp -ne 45){throw 'Invalid DIMM max'}
$none=@{}
Read-Monitors $none $true $true
if($none.sources.Count -ne 0){throw 'Suppression failed'}
Write-Output 'PASS DIMM max, limits excluded, native-only mode'
