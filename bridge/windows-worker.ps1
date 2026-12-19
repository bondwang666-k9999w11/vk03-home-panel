param([switch]$EnableActions)
$ErrorActionPreference='Stop'
[Console]::InputEncoding=[Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -Path (Join-Path $PSScriptRoot 'windows-native.cs')
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$script:manager=$null
$script:taskMethod=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1 } | Select-Object -First 1
function Await-Operation($Operation,[Type]$ResultType) {
 $task=$script:taskMethod.MakeGenericMethod($ResultType).Invoke($null,@($Operation))
 if(-not $task.Wait(3000)){throw 'Windows media operation timed out'}
 return $task.GetAwaiter().GetResult()
}
. (Join-Path $PSScriptRoot 'observations.ps1')
function Get-Snapshot([string]$Preference,$Flags) {
 $result=@{preference=$Preference;volume=$null;muted=$null;media=$null;errors=@();actionsEnabled=[bool]$EnableActions}
 try{$result.volume=[VK03RE.Audio]::GetVolume();$result.muted=[VK03RE.Audio]::GetMute()}catch{$result.errors+=@{component='volume';message=$_.Exception.GetBaseException().Message}}
 try{
  $session=Get-PreferredSession $Preference
  if($null -ne $session){
   $props=Await-Operation ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media,ContentType=WindowsRuntime])
   $info=$session.GetPlaybackInfo();$controls=$info.Controls
   $result.media=@{available=$true;title=$props.Title;artist=$props.Artist;status=$info.PlaybackStatus.ToString();source=$session.SourceAppUserModelId;capabilities=@{play=$controls.IsPlayEnabled;pause=$controls.IsPauseEnabled;previous=$controls.IsPreviousEnabled;next=$controls.IsNextEnabled}}
   try {
    $timeline=$session.GetTimelineProperties()
    if($timeline.EndTime.TotalSeconds -gt 0 -and $timeline.Position.TotalSeconds -ge 0) {
     $pos=$timeline.Position.TotalSeconds
     $age=([DateTimeOffset]::Now-$timeline.LastUpdatedTime).TotalSeconds
     if($result.media.status -eq 'Playing' -and $age -ge 0 -and $age -lt $timeline.EndTime.TotalSeconds){$pos+=$age}
     if($pos -le $timeline.EndTime.TotalSeconds){$result.media.position=$pos}
    }
   }catch{}

  }
 }catch{$script:manager=$null;$result.errors+=@{component='media';message=$_.Exception.GetBaseException().Message}}
 try{$result.media=Resolve-MediaSnapshot $Preference $result.media}
 catch{$result.errors+=@{component='media';message='Window caption unavailable'}}
 if(-not $result.media){$result.media=@{available=$false;reason='no_active_session'}}
 Read-Monitors $result ([bool]$Flags.skip_gpu) ([bool]$Flags.skip_wmi)
 return $result
}
while($null -ne ($line=[Console]::ReadLine())){
 $request=$null
 try{
  if($line.Length -gt 8192){throw 'Request too large'}
  $request=$line | ConvertFrom-Json
  if($request.id -isnot [string] -or $request.id.Length -gt 80){throw 'Invalid request id'}
  $payload=$request.payload;$value=$null
  switch -Exact ($request.action){
   'health' {$value=@{protocol=1;actionsEnabled=[bool]$EnableActions;usb=$false}}
   'state.get' {$value=Get-Snapshot $payload.player $payload}
   'volume.muteToggle' {
    if(-not $EnableActions){throw 'Actions disabled in read-only mode'}
    $value=@{muted=[VK03RE.Audio]::ToggleMute();volume=[VK03RE.Audio]::GetVolume()}
   }
   {$_ -in @('system.shutdown','system.restart')} {
    if(-not $EnableActions){throw 'Actions disabled in read-only mode'}
    if($payload.confirmed -isnot [bool] -or -not $payload.confirmed){throw 'Explicit power confirmation required'}
    $powerInfo=[Diagnostics.ProcessStartInfo]::new();$powerInfo.FileName=Join-Path $env:SystemRoot 'System32\shutdown.exe';$powerInfo.UseShellExecute=$false;$powerInfo.CreateNoWindow=$true
    $powerInfo.Arguments=if($request.action -eq 'system.shutdown'){'/s /t 0'}else{'/r /t 0'}
    $powerProcess=[Diagnostics.Process]::Start($powerInfo);try{$powerProcess.WaitForExit();if($powerProcess.ExitCode -ne 0){throw ('Windows power request failed: '+$powerProcess.ExitCode)}}finally{$powerProcess.Dispose()}
    $value=@{accepted=$true}
   }
   'volume.set' {
    if(-not $EnableActions){throw 'Actions disabled in read-only mode'}
    if($payload.value -isnot [ValueType] -or $payload.value -is [bool]){throw 'Volume must be a number'}
    $value=@{volume=[VK03RE.Audio]::SetVolume([double]$payload.value)}
   }
   {$_ -in @('media.toggle','media.play','media.pause','media.previous','media.next')} {
    if(-not $EnableActions){throw 'Actions disabled in read-only mode'}
    if($payload.window){
     $name=[string]$payload.window
     $cmd=@{'media.previous'=12;'media.next'=11;'media.toggle'=14}[$request.action]
     if($name -notin @('cloudmusic','QQMusic') -or !$cmd){throw 'Invalid player action'}
     $preference=if($name -eq 'cloudmusic'){'netease'}else{'qq'}
     $players=@(Get-Process -Name $name -ErrorAction SilentlyContinue)
     if(!$players.Count -or $payload.player -notin @('auto',$preference)){throw 'Player unavailable'}
     $ids=[uint32[]]$players.Id
     $active=Get-PlayerWindow $preference
     $caption=[VK03RE.PlayerWindows]::Titles($ids) | Where-Object {$active.title -and (Select-TrackTitle @($_)) -eq $active.title} | Select-Object -First 1
     if(!$caption){throw 'Player unavailable'}
     if($name -eq 'cloudmusic'){
      [VK03RE.Playback]::CloudCommand($cmd)
     }elseif(![VK03RE.PlayerWindows]::Transport($ids,$caption,$cmd)){throw 'Player did not acknowledge media controls'}
     $value=@{accepted=$true;window=$name}
    }else{
    $session=Get-PreferredSession $payload.player;if($null -eq $session){throw 'No active Windows media session'}
    $controls=$session.GetPlaybackInfo().Controls
    switch -Exact ($request.action){
     'media.toggle' {
      if($controls.IsPlayPauseToggleEnabled){$op=$session.TryTogglePlayPauseAsync()}
      elseif($session.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'Playing' -and $controls.IsPauseEnabled){$op=$session.TryPauseAsync()}
      elseif($controls.IsPlayEnabled){$op=$session.TryPlayAsync()}
      else{throw 'Player cannot toggle playback'}
     }
     'media.play' {if(-not $controls.IsPlayEnabled){throw 'Player does not support play'};$op=$session.TryPlayAsync()}
     'media.pause' {if(-not $controls.IsPauseEnabled){throw 'Player does not support pause'};$op=$session.TryPauseAsync()}
     'media.previous' {if(-not $controls.IsPreviousEnabled){throw 'Player does not support previous'};$op=$session.TrySkipPreviousAsync()}
     'media.next' {if(-not $controls.IsNextEnabled){throw 'Player does not support next'};$op=$session.TrySkipNextAsync()}
    }
    $done=Await-Operation $op ([bool]);if(-not $done){throw 'Player declined media operation'};$value=@{accepted=$true}
    }
   }
   default {throw 'Unsupported native action'}
  }
  $response=@{id=$request.id;ok=$true;value=$value}
 }catch{$response=@{id=if($null -eq $request){$null}else{$request.id};ok=$false;error=$_.Exception.GetBaseException().Message}}
 [Console]::WriteLine(($response | ConvertTo-Json -Depth 8 -Compress))
}
