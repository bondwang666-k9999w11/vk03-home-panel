# Keep this file ASCII for Windows PowerShell 5.1.
function Get-PreferredSession([string]$Preference) {
 if($null -eq $script:manager){
  $script:manager=Await-Operation ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media,ContentType=WindowsRuntime]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media,ContentType=WindowsRuntime])
 }
 $current=$script:manager.GetCurrentSession()
 if($Preference -eq 'system'){return $current}
 $sessions=@($script:manager.GetSessions())
 if($Preference -eq 'netease' -or $Preference -eq 'qq'){
  $filter=if($Preference -eq 'netease'){'cloudmusic|netease.*music|music.*163'}else{'qqmusic|tencent.*music'}
  $sessions=@($sessions | Where-Object {$_.SourceAppUserModelId -match $filter})
 }elseif($null -ne $current -and $current.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'Playing'){
  return $current
 }
 foreach($s in $sessions){if($s.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'Playing'){return $s}}
 if($Preference -in @('netease','qq')){return $sessions | Select-Object -First 1}
 if($null -ne $current){return $current}
 return $sessions | Select-Object -First 1
}

function Select-TrackTitle([string[]]$Titles) {
 # Exclude bare application names and hidden helper windows. Never log titles.
 foreach($raw in $Titles){
  $title=($raw -replace '\s+',' ').Trim()
  if($title -match '^(?:QQMusic|QQ\u97f3\u4e50|\u7f51\u6613\u4e91\u97f3\u4e50|CloudMusic)\s*[-\u2013\u2014]'){continue}
  $title=($title -replace '\s+[-\u2013\u2014|]\s*(?:QQMusic|QQ\u97f3\u4e50|\u7f51\u6613\u4e91\u97f3\u4e50|CloudMusic)$','').Trim()
  if($title -match '^\S.*\s[-\u2013\u2014|]\s.+$'){return $title}
 }
}

function Get-PlayerWindow([string]$Preference) {
 if($Preference -notin @('netease','qq','auto')){return $null}
 $names=if($Preference -eq 'auto'){@('cloudmusic','QQMusic')}elseif($Preference -eq 'netease'){'cloudmusic'}else{'QQMusic'}
 foreach($name in $names){
  $players=@(Get-Process -Name $name -ErrorAction SilentlyContinue)
  if(-not $players.Count){continue}
  $titles=@($players | Where-Object {$_.MainWindowHandle -ne 0} | ForEach-Object {$_.MainWindowTitle})
  $title=Select-TrackTitle $titles
  if(-not $title -and ('VK03RE.PlayerWindows' -as [type])){
   $title=Select-TrackTitle ([VK03RE.PlayerWindows]::Titles([uint32[]]$players.Id))
  }
  if($title){
   $snapshot=@{available=$false;source=$name;status='Window';title=$title;fallback='window'}
   try{
    $signal=[VK03RE.Playback]::Stream([uint32[]]$players.Id)
    if($signal -ge 0){
     $snapshot.audio=$signal
     $snapshot.playing=$signal -eq 2
    }
   }catch{}
   return $snapshot
  }
 }
}

function Resolve-MediaSnapshot([string]$Preference,$Session) {
 if($Preference -eq 'system'){return $Session}
 if($null -ne $Session -and $Session.status -eq 'Playing' -and $Session.title){return $Session}
 $window=Get-PlayerWindow $Preference
 if(-not $window){return $Session}
 if($null -ne $Session -and $Session.source -match [regex]::Escape($window.source)){
  if(-not $Session.title){$Session.title=$window.title;$Session.fallback='window'}
  return $Session
 }
 if($null -ne $Session -and $Session.status -eq 'Playing'){return $Session}
 return $window
}

function Set-Sample($Result,[string]$Key,$Value,[string]$Source) {
 if($null -ne $Value -and -not $Result.sources.ContainsKey($Key)){
  $n=0.0
  if([double]::TryParse([string]$Value,[Globalization.NumberStyles]::Float,[Globalization.CultureInfo]::InvariantCulture,[ref]$n) -and
     -not [double]::IsNaN($n) -and -not [double]::IsInfinity($n)){
    $Result[$Key]=$n
    $Result.sources[$Key]=$Source
  }
 }
}

function Add-HardwareSamples($Result,$Sensors,[string]$Provider) {
 foreach($s in $Sensors){
  $key=$null
  $id=[string]$s.Identifier
  $name=[string]$s.Name
  $gpu=$id -match '/(gpu-|gpu/|nvidiagpu|atigpu|intelgpu)'
  $cpu=$id -match '/(intelcpu|amdcpu|cpu)/'
  switch([string]$s.SensorType){
   'Temperature' {
     if($cpu -and $name -match 'Package|Tctl|Tdie|Core Max' -and $name -notmatch 'Distance|Limit|TjMax'){$key='cpu_temp'}
     elseif($gpu -and $name -match 'GPU Core|GPU Temperature|GPU Die'){$key='gpu_temp'}
     elseif(($id -match '/(dimm|memory|ram|spd)' -or $name -match 'DIMM|DRAM|DDR[345]') -and -not $gpu -and $name -notmatch 'Limit|Resolution|Threshold|Critical'){ $key='ram_temp' }
   }
   'Load' {if($gpu -and $name -match '^GPU Core$|^GPU D3D 3D$'){$key='gpu'}}
   'Fan' {
    if($gpu -or $name -match 'GPU Fan'){$key='gpu_fan'}
    elseif($name -match 'CPU[ _-]*Fan|^CPU$'){$key='cpu_fan'}
   }
   'Power' {
    if($gpu -and $name -match 'GPU Package|GPU Power|Board Power|GPU Total'){$key='gpu_power'}
    elseif($cpu -and $name -match 'CPU Package|CPU PPT|CPU Total'){$key='cpu_power'}
   }
  }
  if($key -eq 'ram_temp' -and $null -ne $s.Value){
   if($s.Value -gt 0 -and $s.Value -le 130 -and (-not $Result.sources.ContainsKey($key) -or $s.Value -gt $Result[$key])){
    $Result[$key]=[double]$s.Value
    $Result.sources[$key]=$Provider+'/DIMM Max'
   }
  }elseif($key){Set-Sample $Result $key $s.Value ($Provider+'/'+$name)}
 }
}

function Read-Monitors($Result,[bool]$SkipGPU=$false,[bool]$SkipWMI=$false) {
 $Result.sources=@{}
 $Result.wmi='unavailable'
 $Result.smi='unavailable'
 $smi=Join-Path $env:SystemRoot 'System32\nvidia-smi.exe'
 if(-not $SkipGPU -and (Test-Path -LiteralPath $smi)){
  $proc=$null
  try{
   $info=New-Object Diagnostics.ProcessStartInfo
   $info.FileName=$smi
   $info.Arguments='--query-gpu=temperature.gpu,utilization.gpu,power.draw --format=csv,noheader,nounits --id=0'
   $info.UseShellExecute=$false
   $info.CreateNoWindow=$true
   $info.RedirectStandardOutput=$true
   $info.RedirectStandardError=$true
   $proc=[Diagnostics.Process]::Start($info)
   if($proc.WaitForExit(1200)){
    $fields=$proc.StandardOutput.ReadToEnd().Trim().Split(',')
    if($proc.ExitCode -eq 0 -and $fields.Count -ge 2){
     $Result.smi='online'
     Set-Sample $Result 'gpu_temp' $fields[0] 'NVIDIA'
     Set-Sample $Result 'gpu' $fields[1] 'NVIDIA'
     if($fields.Count -ge 3){Set-Sample $Result 'gpu_power' $fields[2] 'NVIDIA'}
    }
   }else{$proc.Kill()}
  }catch{$Result.smi='error'}finally{if($null -ne $proc){$proc.Dispose()}}
 }
 if($SkipWMI){return}
 if($script:nextWmiCheck -and [datetime]::UtcNow -lt $script:nextWmiCheck){return}
 foreach($provider in @('LibreHardwareMonitor','OpenHardwareMonitor')){
  try{
   $sensors=@(Get-CimInstance -Namespace ('root/'+$provider) -ClassName Sensor -OperationTimeoutSec 1 -ErrorAction Stop | Sort-Object Identifier)
   if($sensors.Count){
    $Result.wmi=$provider
    Add-HardwareSamples $Result $sensors $provider
    return
   }
  }catch{continue}
 }
 $script:nextWmiCheck=[datetime]::UtcNow.AddSeconds(10)
}

