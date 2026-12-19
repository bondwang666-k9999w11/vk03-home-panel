$ErrorActionPreference='Stop'
Add-Type -Path (Join-Path (Split-Path $PSScriptRoot -Parent) 'bridge\windows-native.cs')
Add-Type -AssemblyName System.Windows.Forms
Add-Type -ReferencedAssemblies System.Windows.Forms -TypeDefinition @"
using System;
using System.Windows.Forms;
public class TransportTest : Form {
 public int Last;
 protected override void WndProc(ref Message msg){
  if(msg.Msg==0x0319) {
   Last=msg.LParam.ToInt32()>>16;
   msg.Result=new IntPtr(1);
   return;
  }
  base.WndProc(ref msg);
 }
}
"@
$fixture=[TransportTest]::new()
try {
 $fixture.Text='VK03-TEST-'+[guid]::NewGuid().ToString()
 $null=$fixture.Handle
 foreach($id in @(11,12,14)){
  if(-not [VK03RE.PlayerWindows]::Transport([uint32[]]@($PID),$fixture.Text,$id) -or $fixture.Last -ne $id){throw 'Bad media routing'}
 }
 if([VK03RE.PlayerWindows]::Transport([uint32[]]@($PID),'wrong caption',11)){throw 'Bad caption'}
 if([VK03RE.PlayerWindows]::Transport([uint32[]]@($PID),$fixture.Text,8)){throw 'Bad command'}
 'PASS hidden test window (local PID only), next / previous / toggle, wrong caption and action rejected'
}finally{$fixture.Dispose()}
