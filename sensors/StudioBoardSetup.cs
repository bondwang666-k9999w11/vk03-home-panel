// Elevated on explicit install/remove only. No arguments for paths, commands or accounts.
// The payload is embedded by the build. Never elevate a service from a user's Studio folder.
using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.ServiceProcess;
using Microsoft.Win32;

internal static class StudioBoardSetup {
    const string Name = "VK03StudioBoard", Title = "VK03 Studio 高级硬件监控";
    const string Mark = "VK03StudioOwner", Owner = "VK03StudioBoard-v1";
    const string Services = @"SYSTEM\CurrentControlSet\Services\";
    const string Apps = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\" + Name;
    const string ServiceExe = "StudioBoardService.exe", SetupExe = "StudioBoardSetup.exe";
    static readonly string[] Files = {
        ServiceExe, ServiceExe + ".config", "BlackSharp.Core.dll", "HidSharp.dll",
        "LibreHardwareMonitorLib.dll", "RAMSPDToolkit-NDD.dll", "System.Buffers.dll",
        "System.Memory.dll", "System.Numerics.Vectors.dll", "System.Runtime.CompilerServices.Unsafe.dll"
    };
    static readonly Assembly Self = Assembly.GetExecutingAssembly();
    static readonly string Parent = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
    static readonly string Root = Path.Combine(Parent, "VK03 Studio Sensors");
    static readonly string Image = "\"" + Path.Combine(Root, ServiceExe) + "\"";
    static readonly string SetupPath = Path.Combine(Root, SetupExe);
    static readonly string Command = "\"" + SetupPath + "\" --remove";
    const int Collision=11, Payload=12, ServiceFailure=13, RemoveFailure=14, StorageFailure=15;
    const int ScConnect=1, ScCreate=2, Delete=0x10000, OwnProcess=16, DemandStart=3, AutoStart=2, ErrorNormal=1;
    const int ChangeConfig=2, NoChange=-1, DelayUntilReboot=4;
    static readonly TimeSpan Limit = TimeSpan.FromSeconds(15);

    [DllImport("advapi32.dll", CharSet=CharSet.Unicode)]
    static extern IntPtr OpenSCManager(string machine, string database, int access);
    [DllImport("advapi32.dll", CharSet=CharSet.Unicode)]
    static extern IntPtr CreateService(IntPtr scm, string name, string display, int access,
        int kind, int start, int error, string image, string group, IntPtr tag,
        string dependencies, string account, string password);
    [DllImport("advapi32.dll", CharSet=CharSet.Unicode)]
    static extern bool ChangeServiceConfig(IntPtr service, int type, int start, int error,
        string image, string group, IntPtr tag, string dependencies, string account,
        string password, string display);
    [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern IntPtr OpenService(IntPtr scm, string name, int access);
    [StructLayout(LayoutKind.Sequential)] struct Status {
        public int type, state, accepted, exit, specific, checkpoint, wait;
    }
    const int ServiceStop=32;
    [DllImport("advapi32.dll")] static extern bool ControlService(IntPtr handle, int control, out Status status);
    [DllImport("advapi32.dll")] static extern bool DeleteService(IntPtr service);
    [DllImport("advapi32.dll")] static extern bool CloseServiceHandle(IntPtr handle);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode)]
    static extern bool MoveFileEx(string path, string target, int flags);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern int MessageBox(IntPtr hwnd, string message, string title, int flags);

    static bool Exists(string path) {
        using (var k=Registry.LocalMachine.OpenSubKey(path)) return k!=null;
    }
    static bool Same(string a, string b) {
        return String.Equals(a,b,StringComparison.OrdinalIgnoreCase);
    }
    static bool Trusted(IdentityReference sid) {
        return sid.Value=="S-1-5-32-544" || sid.Value=="S-1-5-18" || // Administrators / SYSTEM
            sid.Value=="S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"; // TrustedInstaller
    }
    static bool Protected(string path, bool directory) {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint)!=0) return false;
        FileSystemSecurity acl=directory ? (FileSystemSecurity)Directory.GetAccessControl(path)
                                         : File.GetAccessControl(path);
        if (!Trusted(acl.GetOwner(typeof(SecurityIdentifier)))) return false;
        const FileSystemRights unsafeRights = FileSystemRights.Write | FileSystemRights.Delete |
            FileSystemRights.DeleteSubdirectoriesAndFiles | FileSystemRights.ChangePermissions |
            FileSystemRights.TakeOwnership | (FileSystemRights)0x50000000; // generic write/all
        foreach (FileSystemAccessRule rule in acl.GetAccessRules(true,true,typeof(SecurityIdentifier))) {
            if (rule.AccessControlType==AccessControlType.Allow &&
                (rule.PropagationFlags & PropagationFlags.InheritOnly)==0 &&
                !Trusted(rule.IdentityReference) && (rule.FileSystemRights & unsafeRights)!=0) return false;
        }
        return true;
    }
    static bool ValidParent() {
        using (var key=Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion")) {
            if (!Environment.Is64BitProcess || String.IsNullOrEmpty(Parent) || key==null ||
                !Same(Parent,key.GetValue("ProgramFilesDir") as string)) return false;
        }
        for (var dir=new DirectoryInfo(Parent); dir!=null; dir=dir.Parent)
            if ((dir.Attributes & FileAttributes.ReparsePoint)!=0) return false;
        return Protected(Parent,true);
    }
    // Set an explicit owner on every object. An account that later runs unelevated
    // must not have owner rights to change the service executable or its ACL.
    static void WriteFile(string path, Stream source) {
        var acl=new FileSecurity();
        acl.SetSecurityDescriptorSddlForm("O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FRFX;;;BU)");
        using (var dest=new FileStream(path, FileMode.CreateNew, FileSystemRights.Write,
            FileShare.None, 65536, FileOptions.None, acl)) source.CopyTo(dest);
        if (!Protected(path,false)) throw new UnauthorizedAccessException();
    }
    static void Extract(string path) {
        var acl=new DirectorySecurity();
        acl.SetSecurityDescriptorSddlForm("O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FRFX;;;BU)");
        Directory.CreateDirectory(path,acl);
        if (!Protected(path,true)) throw new UnauthorizedAccessException();
        foreach (var name in Files)
            using (var stream=Self.GetManifestResourceStream("payload."+name))
                WriteFile(Path.Combine(path,name),stream);
        using (var stream=File.OpenRead(Self.Location))
            WriteFile(Path.Combine(path,SetupExe),stream);
    }
    static bool HasPayload() {
        foreach (var name in Files)
            using (var s=Self.GetManifestResourceStream("payload."+name))
                if (s==null || s.Length==0) return false;
        return true;
    }
    static void Register() {
        using (var svc=Registry.LocalMachine.OpenSubKey(Services+Name,true)) svc.SetValue(Mark,Owner);
        using (var app=Registry.LocalMachine.CreateSubKey(Apps)) {
            app.SetValue(Mark,Owner);
            app.SetValue("DisplayName",Title);
            app.SetValue("Publisher","VK03 Community");
            app.SetValue("InstallLocation",Root);
            app.SetValue("UninstallString",Command);
            app.SetValue("NoModify",1);
            app.SetValue("NoRepair",1);
        }
    }
    static bool Ours() {
        using (var app=Registry.LocalMachine.OpenSubKey(Apps))
            if (app==null || (app.GetValue(Mark) as string)!=Owner ||
                !Same(app.GetValue("UninstallString") as string,Command) ||
                !Same(app.GetValue("InstallLocation") as string,Root)) return false;
        using (var svc=Registry.LocalMachine.OpenSubKey(Services+Name))
            if (svc!=null && ((svc.GetValue(Mark) as string)!=Owner ||
                !Same(svc.GetValue("ImagePath") as string,Image))) return false;
        if (!Directory.Exists(Root)) return !File.Exists(Root) && !Exists(Services+Name);
        if (!Protected(Root,true)) return false;
        foreach (var file in Directory.GetFileSystemEntries(Root)) {
            var name=Path.GetFileName(file);
            if ((name!=SetupExe && Array.IndexOf(Files,name)<0) ||
                Directory.Exists(file) || !Protected(file,false)) return false;
        }
        return true;
    }
    static bool Stop(IntPtr handle) {
        // ControlService cannot stop START_PENDING. Wait for a transition, bounded
        // by one deadline. Do not stop any other services that depend on ours.
        var timer=System.Diagnostics.Stopwatch.StartNew();
        using (var svc=new ServiceController(Name)) {
            bool sent=false;
            while (timer.Elapsed<Limit) {
                svc.Refresh();
                var state=svc.Status;
                if (state==ServiceControllerStatus.Stopped) return true;
                if (!sent && (state==ServiceControllerStatus.Running || state==ServiceControllerStatus.Paused)) {
                    Status status;
                    sent=ControlService(handle,1,out status);
                }
                System.Threading.Thread.Sleep(150);
            }
        }
        return false;
    }
    static void Rollback(string stage, IntPtr handle) {
        if (handle==IntPtr.Zero) {
            if (Directory.Exists(stage)) Cleanup(stage);
            return;
        }
        bool stopped=false;
        try { stopped=Stop(handle); } catch { }
        // Even a hung trial must be marked for deletion. It was never auto-start.
        if (!DeleteService(handle)) throw new InvalidOperationException();
        try { Registry.LocalMachine.DeleteSubKey(Apps,false); }
        finally {
            if (stopped) Cleanup(stage);
            else {
                // A process stuck in start-pending can still hold the image open.
                // Delay deletion of this exact protected manifest, never a tree.
                foreach (var file in Files)
                    if (!MoveFileEx(Path.Combine(stage,file),null,DelayUntilReboot)) throw new IOException();
                if (!MoveFileEx(SetupPath,null,DelayUntilReboot) ||
                    !MoveFileEx(stage,null,DelayUntilReboot)) throw new IOException();
            }
        }
    }
    // Only delete the finite manifest of files we own; never recurse through Program Files.
    static bool Cleanup(string path) {
        foreach (var file in Files) {
            for (int attempt=0;;attempt++) {
                try { File.Delete(Path.Combine(path,file)); break; }
                catch (IOException) { if (attempt>=20) throw; System.Threading.Thread.Sleep(100); }
            }
        }
        string setup=Path.Combine(path,SetupExe);
        if (Same(Self.Location,setup)) {
            // Running from Windows Installed Apps: Windows holds this executable open.
            // The SCM entry and service files have already been removed.
            if (!MoveFileEx(setup,null,DelayUntilReboot) || !MoveFileEx(path,null,DelayUntilReboot))
                throw new IOException();
            return true;
        }
        File.Delete(setup);
        Directory.Delete(path,false);
        return false;
    }
    static int Install(IntPtr scm) {
        if (!Exists(Services+"PawnIO")) return 10;
        if (Exists(Services+Name) || Exists(Apps) || Directory.Exists(Root) || File.Exists(Root))
            return Collision;
        if (!HasPayload()) return Payload;

        // Stage under a protected parent. Move fails if the destination already exists.
        string stage=Root+"-"+Guid.NewGuid().ToString("N");
        IntPtr handle=IntPtr.Zero;
        bool committed=false;
        try {
            Extract(stage);
            Directory.Move(stage,Root);
            stage=Root;
            // Commit automatic startup only after a successful demand-start trial.
            handle=CreateService(scm,Name,Title,Delete|ServiceStop|ChangeConfig,OwnProcess,DemandStart,ErrorNormal,
                                 Image,null,IntPtr.Zero,null,null,null);
            if (handle==IntPtr.Zero) return ServiceFailure;
            Register();
            using (var svc=new ServiceController(Name)) {
                svc.Start();
                svc.WaitForStatus(ServiceControllerStatus.Running,Limit);
            }
            if (!ChangeServiceConfig(handle,NoChange,AutoStart,NoChange,null,null,
                                     IntPtr.Zero,null,null,null,null)) return ServiceFailure;
            committed=true;
            return 0;
        } catch {
            return handle==IntPtr.Zero ? StorageFailure : ServiceFailure;
        } finally {
            try { if (!committed) Rollback(stage,handle); }
            finally { if (handle!=IntPtr.Zero) CloseServiceHandle(handle); }
        }
    }
    static int Remove(IntPtr scm) {
        if (!Ours()) return Collision;
        IntPtr handle=OpenService(scm,Name,Delete|ServiceStop);
        if (handle!=IntPtr.Zero) {
            try { if (!Stop(handle) || !DeleteService(handle)) return RemoveFailure; }
            finally { CloseServiceHandle(handle); }
        } else if (Marshal.GetLastWin32Error()!=1060) return RemoveFailure; // service absent
        bool pending=Directory.Exists(Root) && Cleanup(Root);
        Registry.LocalMachine.DeleteSubKey(Apps,false);
        if (pending) MessageBox(IntPtr.Zero,"高级硬件监控已卸载。重启后会清理卸载程序，届时可重新安装。",Title,64);
        return 0;
    }
    static int Execute(bool install) {
        if (!new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator))
            return 5;
        try {
            if (!ValidParent()) return Collision;
            IntPtr scm=OpenSCManager(null,null,install ? ScConnect|ScCreate : ScConnect);
            if (scm==IntPtr.Zero) return 5;
            try { return install ? Install(scm) : Remove(scm); }
            finally { CloseServiceHandle(scm); }
        } catch {
            return install ? StorageFailure : RemoveFailure;
        }
    }
    static int Main(string[] args) {
        if (args.Length!=1 || (args[0]!="--install" && args[0]!="--remove")) return 2;
        int result=Execute(args[0]=="--install");
        if (Same(Self.Location,SetupPath) && result!=0) {
            string help=result==5 ? "请使用管理员账户重试。" :
                result==Collision ? "安装目录或服务信息与记录不符，已停止操作。请检查安装目录是否添加了其他文件。" :
                "请关闭 Studio 和服务管理器，重启后在 Windows 已安装的应用中重试。";
            MessageBox(IntPtr.Zero,"操作未完成（"+result+"）。"+help+"\n"+Root,Title,16);
        }
        return result;
    }
}
