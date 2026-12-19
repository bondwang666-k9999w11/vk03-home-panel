using System;
using System.Runtime.InteropServices;
namespace VK03RE {
 [ComImport,Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class Enumerator {}
 [ComImport,Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IEnumerator {
  [PreserveSig]int EnumAudioEndpoints(int flow,int mask,out IntPtr collection);
  [PreserveSig]int GetDefaultAudioEndpoint(int flow,int role,out IDevice device);
 }
 [ComImport,Guid("D666063F-1587-4E43-81F1-B948E807363F"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IDevice {
  [PreserveSig]int Activate(ref Guid iid,int context,IntPtr parameters,[MarshalAs(UnmanagedType.IUnknown)]out object value);
 }
 [ComImport,Guid("5CDF2C82-841E-4546-9722-0CF74078229A"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IVolume {
  [PreserveSig]int RegisterControlChangeNotify(IntPtr callback);
  [PreserveSig]int UnregisterControlChangeNotify(IntPtr callback);
  [PreserveSig]int GetChannelCount(out uint channels);
  [PreserveSig]int SetMasterVolumeLevel(float level,IntPtr context);
  [PreserveSig]int SetMasterVolumeLevelScalar(float level,IntPtr context);
  [PreserveSig]int GetMasterVolumeLevel(out float level);
  [PreserveSig]int GetMasterVolumeLevelScalar(out float level);
  [PreserveSig]int SetChannelVolumeLevel(uint channel,float level,IntPtr context);
  [PreserveSig]int SetChannelVolumeLevelScalar(uint channel,float level,IntPtr context);
  [PreserveSig]int GetChannelVolumeLevel(uint channel,out float level);
  [PreserveSig]int GetChannelVolumeLevelScalar(uint channel,out float level);
  [PreserveSig]int SetMute([MarshalAs(UnmanagedType.Bool)]bool mute,IntPtr context);
  [PreserveSig]int GetMute([MarshalAs(UnmanagedType.Bool)]out bool mute);
 }
 public static class Audio {
  static T Endpoint<T>(Func<IVolume,T> action) {
   object enumerator=null,endpoint=null,volume=null;
   try {
    enumerator=new Enumerator(); IDevice device;
    Marshal.ThrowExceptionForHR(((IEnumerator)enumerator).GetDefaultAudioEndpoint(0,1,out device));endpoint=device;
    Guid iid=new Guid("5CDF2C82-841E-4546-9722-0CF74078229A");
    Marshal.ThrowExceptionForHR(device.Activate(ref iid,23,IntPtr.Zero,out volume));
    return action((IVolume)volume);
   } finally {
    if(volume!=null)Marshal.ReleaseComObject(volume);
    if(endpoint!=null)Marshal.ReleaseComObject(endpoint);
    if(enumerator!=null)Marshal.ReleaseComObject(enumerator);
   }
  }
  public static bool GetMute(){return Endpoint<bool>(delegate(IVolume v){bool muted;Marshal.ThrowExceptionForHR(v.GetMute(out muted));return muted;});}
  public static bool ToggleMute(){return Endpoint<bool>(delegate(IVolume v){bool muted;Marshal.ThrowExceptionForHR(v.GetMute(out muted));Marshal.ThrowExceptionForHR(v.SetMute(!muted,IntPtr.Zero));Marshal.ThrowExceptionForHR(v.GetMute(out muted));return muted;});}
  public static double GetVolume(){return Endpoint<double>(delegate(IVolume v){float level;Marshal.ThrowExceptionForHR(v.GetMasterVolumeLevelScalar(out level));return Math.Round(level*100,2);});}
  public static double SetVolume(double value){
   if(double.IsNaN(value)||double.IsInfinity(value)||value<0||value>100)throw new ArgumentOutOfRangeException("value");
   return Endpoint<double>(delegate(IVolume v){Marshal.ThrowExceptionForHR(v.SetMasterVolumeLevelScalar((float)(value/100),IntPtr.Zero));float actual;Marshal.ThrowExceptionForHR(v.GetMasterVolumeLevelScalar(out actual));return Math.Round(actual*100,2);});
  }
 }
}

namespace VK03RE {
 public static class PlayerWindows {
  private delegate bool EnumProc(IntPtr hwnd, IntPtr state);
  [DllImport("user32.dll")] private static extern bool EnumWindows(EnumProc fn,IntPtr state);
  [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint processId);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern int GetWindowText(IntPtr hwnd,System.Text.StringBuilder buf,int len);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] private static extern int GetClassName(IntPtr hwnd,System.Text.StringBuilder buf,int len);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)]
  private static extern IntPtr SendMessageTimeout(IntPtr hwnd,uint msg,IntPtr wp,IntPtr lp,uint flags,uint ms,out IntPtr result);
  public static bool Transport(uint[] pids,string caption,int command) {
   if(command!=11 && command!=12 && command!=14)return false;
   var allowed=new System.Collections.Generic.HashSet<uint>(pids);
   bool accepted=false;
   EnumWindows(delegate(IntPtr hwnd,IntPtr state) {
    uint id;
    GetWindowThreadProcessId(hwnd,out id);
    if(!allowed.Contains(id))return true;
    var buf=new System.Text.StringBuilder(512);
    if(GetWindowText(hwnd,buf,512)==0 || buf.ToString()!=caption)return true;
    IntPtr result;
    accepted=SendMessageTimeout(hwnd,0x0319,hwnd,new IntPtr(command<<16),0x22,450,out result)!=IntPtr.Zero && result!=IntPtr.Zero;
    return false;
   },IntPtr.Zero);
   return accepted;
  }
  public static string[] Titles(uint[] pids) {
   var allowed=new System.Collections.Generic.HashSet<uint>(pids);
   var titles=new System.Collections.Generic.List<string>();
   EnumWindows(delegate(IntPtr hwnd,IntPtr state) {
    uint id;
    GetWindowThreadProcessId(hwnd,out id);
    if(!allowed.Contains(id)) return true;
    var buf=new System.Text.StringBuilder(512);
    GetClassName(hwnd,buf,512);
    string name=buf.ToString();
    if(name=="#32770" || name=="tooltips_class32" || name.StartsWith("IME"))return true;
    if(GetWindowText(hwnd,buf,512)>0)titles.Add(buf.ToString());
    return true;
   },IntPtr.Zero);
   return titles.ToArray();
  }
 }
}

namespace VK03RE {
 [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
 interface ISessionManager {
  void GetAudioSessionControl(); void GetSimpleAudioVolume();
  void GetSessionEnumerator(out ISessionList list);
 }
 [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
 interface ISessionList {
  void GetCount(out int count);
  void GetSession(int i, [MarshalAs(UnmanagedType.IUnknown)] out object session);
 }
 [ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
 interface ISession {
  void GetState(out int state);
  void GetDisplayName(); void SetDisplayName(); void GetIconPath(); void SetIconPath();
  void GetGroupingParam(); void SetGroupingParam();
  void RegisterAudioSessionNotification(); void UnregisterAudioSessionNotification();
  void GetSessionIdentifier(); void GetSessionInstanceIdentifier();
  void GetProcessId(out uint pid);
 }
 [ComImport, Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
 interface IPeak { void GetPeakValue(out float peak); }

 public static class Playback {
  // -1 no matching stream; 0 inactive; 1 active, silent; 2 active, audible.
  public static int Stream(uint[] ids) {
   var allowed=new System.Collections.Generic.HashSet<uint>(ids);
   object enumerator=null, endpoint=null, manager=null;
   ISessionList list=null;
   int result=-1;
   try {
    enumerator=new Enumerator();
    IDevice device;
    Marshal.ThrowExceptionForHR(((IEnumerator)enumerator).GetDefaultAudioEndpoint(0,1,out device));
    endpoint=device;
    Guid iid=typeof(ISessionManager).GUID;
    Marshal.ThrowExceptionForHR(device.Activate(ref iid,23,IntPtr.Zero,out manager));
    ((ISessionManager)manager).GetSessionEnumerator(out list);
    int count;
    list.GetCount(out count);
    for(int i=0;i<count;i++) {
     object obj=null;
     try {
      list.GetSession(i,out obj);
      var session=(ISession)obj;
      uint pid;
      session.GetProcessId(out pid);
      if(!allowed.Contains(pid))continue;
      int state;
      session.GetState(out state);
      result=Math.Max(result,state==1?1:0);
      if(state==1){
       float peak;
       ((IPeak)obj).GetPeakValue(out peak);
       if(peak>0.00001f)return 2;
      }
     } catch(COMException){} catch(InvalidCastException){}
     finally{if(obj!=null)Marshal.ReleaseComObject(obj);}
    }
    return result;
   } finally {
    if(list!=null)Marshal.ReleaseComObject(list);
    if(manager!=null)Marshal.ReleaseComObject(manager);
    if(endpoint!=null)Marshal.ReleaseComObject(endpoint);
    if(enumerator!=null)Marshal.ReleaseComObject(enumerator);
   }
  }

  [DllImport("user32.dll", SetLastError=true)] static extern bool RegisterHotKey(IntPtr hwnd,int id,uint mod,uint key);
  [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hwnd,int id);
  public static bool IsRegistered(uint key) {
   const int id=0x5103;
   if(!RegisterHotKey(IntPtr.Zero,id,3,key))return Marshal.GetLastWin32Error()==1409;
   UnregisterHotKey(IntPtr.Zero,id);
   return false;
  }

  [StructLayout(LayoutKind.Sequential)]
  struct KeyEvent {
   public ushort key, scan;
   public uint flags, time;
   public UIntPtr info;
  }
  [StructLayout(LayoutKind.Sequential)]
  struct MouseSize {
   public int x,y;
   public uint data,flags,time;
   public UIntPtr info;
  }
  [StructLayout(LayoutKind.Explicit)]
  struct EventData {
   [FieldOffset(0)] public KeyEvent keyboard;
   [FieldOffset(0)] public MouseSize mouse;
  }
  [StructLayout(LayoutKind.Sequential)]
  struct Input {
   public uint type;
   public EventData data;
  }
  [DllImport("user32.dll", SetLastError=true)] static extern uint SendInput(uint count, Input[] events, int bytes);
  [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
  static Input Key(ushort key,bool release){
   var e=new Input();
   e.type=1;
   e.data.keyboard.key=key;
   e.data.keyboard.flags=(release?2u:0u) | (key==37||key==39?1u:0u);
   return e;
  }
  public static void CloudCommand(int command){
   ushort key;
   switch(command){
    case 14:key=80;break;
    case 11:key=39;break;
    case 12:key=37;break;
    default:throw new ArgumentException("Unknown music control");
   }
   if(System.Diagnostics.Process.GetProcessesByName("cloudmusic").Length==0)
       throw new InvalidOperationException("CloudMusic not running");
   if(!IsRegistered(80)||!IsRegistered(37)||!IsRegistered(39))
       throw new InvalidOperationException("CloudMusic hotkeys unavailable");
   foreach(int k in new int[]{16,17,18,91,92,key})
       if(GetAsyncKeyState(k)<0)throw new InvalidOperationException("Keyboard busy");
   Input[] batch={Key(17,false),Key(18,false),Key(key,false),Key(key,true),Key(18,true),Key(17,true)};
   int bytes=Marshal.SizeOf(typeof(Input));
   uint sent=SendInput(6,batch,bytes);
   if(sent!=6){
    if(sent>0)SendInput(3,new Input[]{Key(key,true),Key(18,true),Key(17,true)},bytes);
    throw new InvalidOperationException("CloudMusic hotkeys blocked");
   }
  }
 }
}
