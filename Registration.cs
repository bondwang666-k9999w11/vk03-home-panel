using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Security.Cryptography;
using Microsoft.Win32;

namespace VK03StudioRemoval {
 internal sealed class OperationLock : IDisposable {
  readonly Mutex mutex = new Mutex(false, @"Local\VK03Studio-ef41513d-Maintenance");
  public OperationLock() {
   try {
    if(!mutex.WaitOne(0)) { mutex.Dispose(); throw new IOException("其他安装或卸载正在进行，请稍后重试。"); }
   } catch(AbandonedMutexException) {}
  }
  public void Dispose() { mutex.ReleaseMutex(); mutex.Dispose(); }
 }

 internal static class Registration {
  const string Parent = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\";
  const string Prefix = "VK03Studio-ef41513d-";
  static readonly string[] Fields = { "InstallLocation","DisplayName","Publisher","DisplayIcon",
     "DisplayVersion","UninstallString","NoModify","NoRepair","MenuHash","DesktopHash","InstalledUtc" };

  internal static string Id(string root) {
   using(var hash=SHA256.Create())
    return Prefix+BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(root.ToUpperInvariant())),0,10).Replace("-","");
  }
  internal static IEnumerable<string> Locations() {
   var known=new SortedList<string,string>(StringComparer.Ordinal);
   using(var parent=Registry.CurrentUser.OpenSubKey(Parent.TrimEnd('\\'))) {
    if(parent!=null) foreach(string id in parent.GetSubKeyNames().Where(s=>s.StartsWith(Prefix,StringComparison.Ordinal))) {
     using(var key=parent.OpenSubKey(id)) {
      if(key==null)continue;
      var path=key.GetValue("InstallLocation") as string;
      if(path!=null && id==Id(path)) known[Convert.ToString(key.GetValue("InstalledUtc"))+id]=path;
     }
    }
   }
   return known.Values.Reverse();
  }
  static string[] Links() {
   return new[]{Environment.GetFolderPath(Environment.SpecialFolder.Programs),
                Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory)}
      .Select(p=>String.IsNullOrEmpty(p)?null:Path.Combine(p,"VK03 Studio.lnk")).ToArray();
  }
  static void CreateLink(string path,string root) {
   dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell",true));
   dynamic link=shell.CreateShortcut(path);
   link.TargetPath=Path.Combine(root,"VK03Studio.exe");
   link.WorkingDirectory=root;
   link.Description="VK03 Studio";
   link.Save();
  }
  // A shortcut belongs to this installation only while its contents still match.
  internal static void RemoveLink(string path,string expected) {
   if(path!=null && !String.IsNullOrEmpty(expected) && File.Exists(path) &&
      (File.GetAttributes(path)&FileAttributes.ReparsePoint)==0 && Removal.Hash(path)==expected)
     File.Delete(path);
  }
  internal static string Commit(string root,string version,bool desktop,string[] links,
      Dictionary<string,object> values,Action<Dictionary<string,object>> store,Action<string,string> create) {
   var created=new Dictionary<string,string>();
   var warnings=new List<string>();
   values["InstallLocation"]=root;
   values["DisplayName"]="VK03 Studio";
   values["Publisher"]="VK03 Community";
   values["DisplayIcon"]="\""+Path.Combine(root,"VK03Studio.exe")+"\",0";
   values["UninstallString"]="\""+Path.Combine(root,"uninstall.exe")+"\"";
   values["DisplayVersion"]=version;
   values["InstalledUtc"]=DateTime.UtcNow.ToString("o");
   values["NoModify"]=values["NoRepair"]=1;
   try {
    for(int i=0;i<(desktop?2:1);i++) {
     string name=i==0?"MenuHash":"DesktopHash", path=links[i];
     try {
      if(String.IsNullOrEmpty(path))throw new IOException();
      if(File.Exists(path)) {
       if(!values.ContainsKey(name)||Removal.Hash(path)!=(string)values[name])
        warnings.Add((i==0?"开始菜单":"桌面")+"已有同名快捷方式，已保留。");
       continue;
      }
      string temp=Path.Combine(Path.GetDirectoryName(path),"VK03-"+Guid.NewGuid().ToString("N")+".lnk");
      try {
       create(temp,root);
       var digest=Removal.Hash(temp);
       File.Move(temp,path);
       created[path]=digest;
       values[name]=digest;
      } finally { if(File.Exists(temp))File.Delete(temp); }
     } catch { warnings.Add((i==0?"开始菜单":"桌面")+"快捷方式未创建。"); }
    }
    store(values);
    return String.Join(" ",warnings);
   } catch {
    foreach(var link in created)try { RemoveLink(link.Key,link.Value); } catch {}
    throw;
   }
  }
  internal static string Install(string root,string version,bool desktop) {
   string keyName=Parent+Id(root);
   var previous=new Dictionary<string,object>();
   using(var key=Registry.CurrentUser.OpenSubKey(keyName)) {
    if(key!=null) {
     if(!String.Equals(key.GetValue("InstallLocation") as string,root,StringComparison.OrdinalIgnoreCase))
      throw new IOException("Windows 安装记录冲突，请另选目录。");
     foreach(string field in Fields)if(key.GetValue(field)!=null)previous[field]=key.GetValue(field);
    }
   }
   return Commit(root,version,desktop,Links(),new Dictionary<string,object>(previous),values=>{
    try {
     using(var key=Registry.CurrentUser.CreateSubKey(keyName))
      foreach(var item in values)key.SetValue(item.Key,item.Value);
    } catch {
     if(previous.Count==0)Registry.CurrentUser.DeleteSubKey(keyName,false);
     else using(var key=Registry.CurrentUser.OpenSubKey(keyName,true)) {
      foreach(string field in Fields) {
       if(previous.ContainsKey(field))key.SetValue(field,previous[field]);
       else key.DeleteValue(field,false);
      }
     }
     throw;
    }
   },CreateLink);
  }
  internal static void Remove(string root) {
   string keyName=Parent+Id(root);
   using(var key=Registry.CurrentUser.OpenSubKey(keyName)) {
    if(key==null||!String.Equals(key.GetValue("InstallLocation") as string,root,StringComparison.OrdinalIgnoreCase))return;
    string[] links=Links();
    for(int i=0;i<2;i++)try { RemoveLink(links[i],key.GetValue(i==0?"MenuHash":"DesktopHash") as string); } catch {}
   }
   Registry.CurrentUser.DeleteSubKey(keyName,false);
  }
 }
}
