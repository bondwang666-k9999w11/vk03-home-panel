using System;
using System.IO;
using System.Diagnostics;
using System.Security.Cryptography;
using System.IO.Compression;
using System.Collections.Generic;
using System.Linq;
using System.Web.Script.Serialization;
using VK03StudioRemoval;

namespace VK03StudioSetup {
 internal static class Installer {
  const string Manifest="files.sha256.json", Marker="studio-package.json";
  static readonly StringComparer Ignore=StringComparer.OrdinalIgnoreCase;

  internal static string DefaultPath(string local) { return Path.Combine(local,"Programs","VK03 Studio"); }
  internal static string Target(string input) {
   string root=Removal.Root(input);
   if(new DriveInfo(Path.GetPathRoot(root)).DriveType!=DriveType.Fixed)
    throw new IOException("请使用本机固定磁盘上的目录。");
   if(File.Exists(root))throw new IOException("所选位置已存在同名文件。");
   for(var dir=Directory.GetParent(root);dir!=null;dir=dir.Parent)
    if(File.Exists(Path.Combine(dir.FullName,Marker)))throw new IOException("请直接选择旧版 VK03Studio.exe 所在目录，或另选空目录。");
   return root;
  }
  static Version VersionOf(string root) {
   var marker=new JavaScriptSerializer().Deserialize<Dictionary<string,string>>(File.ReadAllText(Path.Combine(root,Marker)));
   Version result;
   if(marker["packageId"]!=Removal.PackageId||!Version.TryParse(marker["version"],out result))
    throw new IOException("Studio 版本标识无效。");
   return result;
  }
  internal static Version Inspect(string root) {
   if(!Directory.Exists(root)||!Directory.EnumerateFileSystemEntries(root).Any())return null;
   if(!File.Exists(Path.Combine(root,Marker))||!File.Exists(Path.Combine(root,Manifest)))
    throw new IOException("请选空目录或包含完整清单的旧版 Studio 目录，不能直接覆盖其他文件夹。");
   Removal.NoLink(Path.Combine(root,Marker),root);
   return VersionOf(root);
  }
  static string Destination(string root,string relative) {
   if(relative.Split('\\').Any(s=>s.Length==0||s=="."||s.EndsWith(".")||s.EndsWith(" ")||
        s.IndexOfAny(Path.GetInvalidFileNameChars())>=0||
        System.Text.RegularExpressions.Regex.IsMatch(s,@"(?i)^(CON|NUL|PRN|AUX|LPT\d|COM\d)(\.|$)|~\d+(\.|$)")))
    throw new IOException("安装文件名无效。");
   string path=Path.GetFullPath(Path.Combine(root,relative));
   if(!path.StartsWith(root+"\\",StringComparison.OrdinalIgnoreCase))throw new IOException("安装文件路径越界。");
   Removal.NoLink(path,root);
   return path;
  }
  static Dictionary<string,string> Inventory(string root) {
   var files=new Dictionary<string,string>(Ignore);
   foreach(var item in Removal.Plan(root)) {
    var name=item.Path.Substring(root.Length+1);
    Destination(root,name);
    files.Add(name,item.Hash);
   }
   foreach(string required in new[]{"VK03Studio.exe","uninstall.exe",Marker})
    if(!files.ContainsKey(required))throw new IOException("Studio 清单不完整，缺少 "+required);
   files.Add(Manifest,Removal.Hash(Path.Combine(root,Manifest)));
   return files;
  }
  static readonly string[] RuntimeNames={"vcruntime140.dll","vcruntime140_1.dll","msvcp140.dll","msvcp140_1.dll","msvcp140_2.dll"};
  static bool RuntimeFile(string name) {
   return name.StartsWith("_internal\\",StringComparison.OrdinalIgnoreCase)&&RuntimeNames.Contains(Path.GetFileName(name),Ignore);
  }
  internal static bool SystemRuntime(string system,string minimum) {
   Version required;
   if(!Version.TryParse(minimum,out required)||required.Major!=14)return false;
   foreach(string name in RuntimeNames) {
    string path=Path.Combine(system,name);
    if(!File.Exists(path))return false;
    var f=FileVersionInfo.GetVersionInfo(path);
    if(f.FileMajorPart!=14||new Version(f.FileMajorPart,f.FileMinorPart,f.FileBuildPart,f.FilePrivatePart)<required)return false;
   }
   return true;
  }
  static Dictionary<string,string> Extract(Stream payload,string stage,Version expected,List<string> scratch) {
   var names=new HashSet<string>(Ignore);
   var shared=new Dictionary<string,string>(Ignore);
   bool systemRuntime=SystemRuntime(Environment.SystemDirectory,Build.Runtime);
   const string prefix="VK03Studio/";
   long total=0;
   using(var zip=new ZipArchive(payload,ZipArchiveMode.Read,true)) {
    foreach(var entry in zip.Entries) {
     if(!entry.FullName.StartsWith(prefix,StringComparison.Ordinal)||entry.FullName.Contains('\\')||
        names.Count>=5001||entry.Length>512L*1024*1024||(total+=entry.Length)>1024L*1024*1024)
      throw new IOException("安装包目录或大小异常。");
     string name=entry.FullName.Substring(prefix.Length).Replace('/','\\');
     if(!names.Add(name))throw new IOException("安装包文件重复。");
     var path=Destination(stage,name);
     if(systemRuntime&&RuntimeFile(name)) {
      using(var stream=entry.Open())
      using(var sha=SHA256.Create())
       shared.Add(name,BitConverter.ToString(sha.ComputeHash(stream)).Replace("-",""));
      continue;
     }
     Directory.CreateDirectory(Path.GetDirectoryName(path));
     try {
     using(var input=entry.Open())
     using(var output=new FileStream(path,FileMode.CreateNew,FileAccess.Write)) {
      scratch.Add(path);
      var buffer=new byte[65536];
      int count;
      while((count=input.Read(buffer,0,buffer.Length))>0) {
       if(output.Position+count>entry.Length)throw new IOException("解压数据异常。");
       output.Write(buffer,0,count);
      }
      if(output.Length!=entry.Length)throw new IOException("安装文件不完整。");
     }
     } catch(UnauthorizedAccessException ex) {
      if(RuntimeFile(name))throw new IOException("无法写入运行库 "+name+"。请先从微软安装最新的 Visual C++ v14 x64 运行库，再重新运行向导。",ex);
      throw;
     }
    }
   }
   var files=Inventory(stage);
   if(!names.SetEquals(files.Keys)||VersionOf(stage)!=expected)throw new IOException("安装包版本或文件清单不匹配。");
   foreach(var pair in files) {
    string digest;
    if(!shared.TryGetValue(pair.Key,out digest))digest=Removal.Hash(Path.Combine(stage,pair.Key));
    if(!Ignore.Equals(digest,pair.Value))throw new IOException("校验失败，请重新下载安装包。文件 "+pair.Key);
   }
   if(shared.Count>0) {
    foreach(string name in shared.Keys)files.Remove(name);
    files.Remove(Manifest);
    var json=new JavaScriptSerializer();
    File.WriteAllText(Path.Combine(stage,Manifest),json.Serialize(files.ToDictionary(p=>p.Key.Replace('\\','/'),p=>p.Value)));
    files=Inventory(stage);
   }
   return files;
  }

  static void Prune(string root,IEnumerable<string> paths) {
   var dirs=new HashSet<string>(Ignore);
   foreach(string path in paths)
    for(string dir=Path.GetDirectoryName(path);dir!=null&&dir.StartsWith(root+"\\",StringComparison.OrdinalIgnoreCase);dir=Path.GetDirectoryName(dir))
     dirs.Add(dir);
   foreach(string dir in dirs.OrderByDescending(s=>s.Length))
    try { Directory.Delete(dir,false); } catch {}
  }

  // Move only known files. Everything stays on the target volume until registration succeeds.
  internal static string Apply(Stream payload,string input,Version expected,Version confirmed,
      Func<string,string> register,Action<string> progress) {
   using(var gate=new OperationLock()) {
    string root=Target(input);
    Version old=Inspect(root);
    if(old!=confirmed)throw new IOException("目标目录已改变，请重新确认。");
    if(old!=null && old>expected)throw new IOException("该目录版本较新，不能覆盖降级。");
    if(Removal.Running(root))throw new IOException("请先从托盘退出这个目录的 Studio。");
    bool fresh=!Directory.Exists(root);
    var previous=old==null?new Dictionary<string,string>(Ignore):Inventory(root);
    string work=Path.Combine(root,".vk-"+Guid.NewGuid().ToString("N").Substring(0,16));
    string stage=Path.Combine(work,"new"), backup=Path.Combine(work,"old");
    var scratch=new List<string>();
    var saved=new List<string>();
    var installed=new List<string>();
    var createdDirs=new HashSet<string>(Ignore);
    var attempted=new List<string>();
    bool committed=false,recovery=false;
    // Windows 10/11 use the system UCRT. Never stage or rename an obsolete local copy.
    const string legacyRuntime=@"_internal\ucrtbase.dll";
    var retired=new List<string>();
    string message="";
    try {
     progress("正在解压并逐项校验安装文件…");
     Directory.CreateDirectory(stage);
     var next=Extract(payload,stage,expected,scratch);
     progress("正在检查旧文件和目录冲突…");
     var replace=new HashSet<string>(Ignore);
     var unchanged=new HashSet<string>(Ignore);
     foreach(var pair in previous) {
      string path=Destination(root,pair.Key);
      if(File.Exists(path)&&Ignore.Equals(Removal.Hash(path),pair.Value)) {
       if(next.ContainsKey(pair.Key)&&Ignore.Equals(next[pair.Key],pair.Value))unchanged.Add(pair.Key);
       else replace.Add(pair.Key);
      }
     }
     foreach(string name in replace.Where(n=>!next.ContainsKey(n)&&(RuntimeFile(n)||Ignore.Equals(n,legacyRuntime))).ToArray()) {
      replace.Remove(name);
      retired.Add(name);
     }
     foreach(string name in next.Keys.Except(unchanged,Ignore)) {
      string path=Destination(root,name);
      if(Directory.Exists(path)||(File.Exists(path)&&!replace.Contains(name)))
       throw new IOException("发现用户文件或已修改的文件，请先备份移出或改用新目录。\r\n"+name);
     }
     if(Removal.Running(root))throw new IOException("请从托盘退出 Studio 后重试。");
     progress("正在替换程序文件并保留本地方案…");
     foreach(string name in replace) {
      string path=Destination(root,name), copy=Destination(backup,name);
      attempted.Add(copy);
      Directory.CreateDirectory(Path.GetDirectoryName(copy));
      try { File.Move(path,copy); }
      catch(IOException ex) { throw new IOException("无法备份，请退出占用此文件的程序。文件 "+name,ex); }
      catch(UnauthorizedAccessException ex) { throw new IOException("无法备份，请检查目录写入权限。文件 "+name,ex); }
      saved.Add(name);
      if(!Ignore.Equals(Removal.Hash(copy),previous[name]))throw new IOException("安装期间文件发生变化。");
     }
     foreach(string name in next.Keys.Except(unchanged,Ignore).OrderBy(n=>Ignore.Equals(n,"VK03Studio.exe")?1:0)) {
      string dest=Destination(root,name);
      for(string parent=Path.GetDirectoryName(dest);parent.Length>root.Length&&!Directory.Exists(parent);parent=Path.GetDirectoryName(parent))
       createdDirs.Add(parent);
      Directory.CreateDirectory(Path.GetDirectoryName(dest));
      File.Move(Path.Combine(stage,name),dest);
      installed.Add(name);
     }
     progress("正在登记卸载入口和快捷方式…");
     message=register(root);
     committed=true;
    } catch(Exception error) {
     foreach(string name in installed.AsEnumerable().Reverse())
      try { File.Move(Destination(root,name),Path.Combine(stage,name)); } catch { recovery=true; }
     foreach(string name in saved.AsEnumerable().Reverse())
      try { File.Move(Path.Combine(backup,name),Destination(root,name)); } catch { recovery=true; }
     if(recovery)throw new IOException("回滚未完成，请保留恢复目录并暂停使用此版本。\r\n"+work+"\r\n"+error.Message,error);
     if(installed.Count+saved.Count>0)throw new IOException("安装失败，本次程序文件变更已撤销。\r\n"+error.Message,error);
     throw;
    } finally {
     if(!recovery) {
      if(committed)scratch.AddRange(saved.Select(n=>Path.Combine(backup,n)));
      foreach(string path in scratch)try { File.Delete(path); } catch {}
      Prune(work,scratch.Concat(attempted));
      foreach(string dir in new[]{stage,backup,work})try { Directory.Delete(dir,false); } catch {}
      if(!committed) {
       foreach(string dir in createdDirs.OrderByDescending(s=>s.Length))try { Directory.Delete(dir,false); } catch {}
       if(fresh)try { Directory.Delete(root,false); } catch {}
      }
     }
    }
    bool residue=false;
    foreach(string name in retired) {
     try {
      string runtime=Destination(root,name);
      if(Ignore.Equals(Removal.Hash(runtime),previous[name]))File.Delete(runtime);
     } catch { residue=true; }
    }
    if(residue)message+=" 部分旧版运行库未能清理，请检查程序目录。";
    Prune(root,saved.Concat(retired).Select(n=>Path.Combine(root,n)));
    if(Directory.Exists(work))message+=" 请检查未清理的临时目录 "+work;
    return message;
   }
  }
 }
}
