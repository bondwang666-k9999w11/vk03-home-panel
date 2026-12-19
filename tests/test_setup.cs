using System;
using System.Collections.Generic;
using System.IO;
using System.Drawing;
using System.Windows.Forms;
using VK03StudioRemoval;
using VK03StudioSetup;

internal static class SetupTests {
 static void Check(bool value) { if(!value)throw new Exception("Assertion failed"); }
 [STAThread] static int Main(string[] args) {
  try {
   string root=args[1];
   if(args[0]=="runtime") {
    Check(!Installer.SystemRuntime(root,"14.1.0.0"));
    Check(!Installer.SystemRuntime(Environment.SystemDirectory,"14.999.0.0"));
    Check(!Installer.SystemRuntime(Environment.SystemDirectory,""));
    return 0;
   }
   if(args[0]=="target") { Installer.Target(root);return 0; }
   if(args[0]=="default") {
    Check(Installer.DefaultPath(@"D:\本地 账户")==@"D:\本地 账户\Programs\VK03 Studio");
    Check(Registration.Id(root)!=Registration.Id(root+"2"));
    Check(Registration.Id(root)==Registration.Id(root.ToLowerInvariant()));
    return 0;
   }
   if(args[0]=="preview") {
    Application.EnableVisualStyles();
    using(var form=new Wizard(root)) {
     var h=form.Handle;
     foreach(Control control in form.Controls) { var handle=control.Handle; }
     form.PerformLayout();
     foreach(string name in new[]{"before","after"}) {
      if(name=="after")form.Finish(true,"");
      using(var img=new Bitmap(form.Width,form.Height)) {
       form.DrawToBitmap(img,new Rectangle(Point.Empty,form.Size));
       img.Save(Path.Combine(root,name+".png"));
      }
     }
    }
    return 0;
   }
   if(args[0]=="remove") {
    var result=Removal.RemoveManaged(root);
    if(result.Removed<3)throw new Exception("Missing files");
    return 0;
   }
   var links=new[]{Path.Combine(root,"test-menu.lnk"),Path.Combine(root,"test-desktop.lnk")};
   if(args[0]=="links") {
    var data=new Dictionary<string,object>();
    File.WriteAllText(links[0],"existing");
    string note=Registration.Commit(root,"0.5.0",true,links,data,v=>{},
       (p,r)=>File.WriteAllText(p,"test shortcut"));
    Check(note.Length>0 && File.ReadAllText(links[0])=="existing" && !data.ContainsKey("MenuHash"));
    Check((string)data["UninstallString"]=="\""+Path.Combine(root,"uninstall.exe")+"\"");
    Check((string)data["InstallLocation"]==root && (string)data["DisplayVersion"]=="0.5.0");
    File.WriteAllText(links[1],"edited");
    Registration.RemoveLink(links[1],(string)data["DesktopHash"]);
    Check(File.ReadAllText(links[1])=="edited");
    File.WriteAllText(links[1],"test shortcut");
    Registration.RemoveLink(links[1],(string)data["DesktopHash"]);
    Check(!File.Exists(links[1]));
    return 0;
   }
   var version=Installer.Inspect(Installer.Target(root));
   using(var zip=args.Length==3?(Stream)File.OpenRead(args[2]):VK03StudioSetup.Program.Payload())
   using(var locked=args[0]=="lock"?File.Open(Path.Combine(root,"VK03Studio.exe"),FileMode.Open,FileAccess.Read,FileShare.Read):null) {
    Installer.Apply(zip,root,new Version("0.5.0"),args[0]=="race"?new Version("0.1.0"):version,
     path=>{
      if(args[0]=="fail") {
       Check(File.ReadAllText(Path.Combine(root,"VK03Studio.exe"))=="new");
       return Registration.Commit(root,"0.5.0",true,links,new Dictionary<string,object>(),
        v=>{Check(File.Exists(links[0])&&File.Exists(links[1]));throw new IOException("simulated registry error");},
        (p,r)=>File.WriteAllText(p,"mock"));
      }
      return "";
     },s=>{});
   }
   if(Installer.SystemRuntime(Environment.SystemDirectory,Build.Runtime))
    Check(!File.Exists(Path.Combine(root,"_internal","VCRUNTIME140.dll")));
   return 0;
  } catch(Exception error) {
   Console.Error.WriteLine(error.ToString());
   return 1;
  }
 }
}
