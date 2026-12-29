// SCM-only host. No pipes, commands, file paths or layouts from user sessions.
using System;
using System.Diagnostics;
using System.Security.AccessControl;
using System.Security.Principal;
using System.ServiceProcess;
using System.Threading;
using System.Web.Script.Serialization;
using Microsoft.Win32;

sealed class StudioBoardService : ServiceBase {
    const string NameInScm="VK03StudioBoard";
    const string KeyPath=@"SYSTEM\CurrentControlSet\Services\"+NameInScm;
    readonly JavaScriptSerializer json=new JavaScriptSerializer();
    readonly int pid=Process.GetCurrentProcess().Id;
    long sequence;
    Thread worker;

    StudioBoardService() {
        ServiceName=NameInScm;
        CanStop=true;
        CanShutdown=true;
        AutoLog=false;
    }

    static void Main() {
        Environment.CurrentDirectory=AppDomain.CurrentDomain.BaseDirectory;
        ServiceBase.Run(new StudioBoardService());
    }

    // SCM must get a prompt response even if PawnIO starts late or probing is slow.
    protected override void OnStart(string[] args) {
        // Fail installation immediately if the read-only channel cannot be created.
        using (var output=OpenOutput()) output.DeleteValue("Sample",false);
        StudioSensors.Stop.Reset();
        worker=new Thread(Collect) { IsBackground=true, Name="VK03 board sampling" };
        worker.Start();
    }

    protected override void OnShutdown() { OnStop(); }

    protected override void OnStop() {
        StudioSensors.Stop.Set();
        if (worker!=null) worker.Join(6000);
        // Don't leave a last reading behind, even on a stalled hardware call.
        try {
            using (var parent=Registry.LocalMachine.OpenSubKey(KeyPath,true))
                if (parent!=null) parent.DeleteSubKey("Readings",false);
        } catch (Exception) { } // Clients also require a live SCM PID and a fresh timestamp.
    }

    static RegistryKey OpenOutput() {
        var acl=new RegistrySecurity();
        acl.SetAccessRuleProtection(true,false);
        foreach (var id in new[] {WellKnownSidType.LocalSystemSid,WellKnownSidType.BuiltinAdministratorsSid})
            acl.AddAccessRule(new RegistryAccessRule(new SecurityIdentifier(id,null),RegistryRights.FullControl,AccessControlType.Allow));
        acl.AddAccessRule(new RegistryAccessRule(new SecurityIdentifier(WellKnownSidType.BuiltinUsersSid,null),
            RegistryRights.ReadKey,AccessControlType.Allow));
        using (var parent=Registry.LocalMachine.OpenSubKey(KeyPath,true)) {
            if (parent==null) throw new InvalidOperationException("Service key unavailable.");
            return parent.CreateSubKey("Readings",RegistryKeyPermissionCheck.ReadWriteSubTree,RegistryOptions.Volatile,acl);
        }
    }

    string Snapshot(StudioSensors.Sample sample) {
        return json.Serialize(new {pid=pid, utc_ms=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
                                   seq=++sequence, sample=sample});
    }

    // One volatile REG_SZ, replaced atomically. No history is retained.
    int retrySeconds=1;
    void SampleBoard(RegistryKey output, ServiceController driver) {
        int empty=0;
        StudioSensors.Run(sample=>{
            if (StudioSensors.Stop.WaitOne(0)) return;
            driver.Refresh();
            if (driver.Status!=ServiceControllerStatus.Running || !sample.admin || !sample.pawn)
                throw new InvalidOperationException("PawnIO not ready.");
            if (sample.values.Count>0) {
                retrySeconds=1;
                empty=0;
            } else if (++empty>30) {
                throw new InvalidOperationException("No readings. Reopen the board.");
            }
            output.SetValue("Sample",Snapshot(sample),RegistryValueKind.String);
        },once:false,boardOnly:true);
    }

    void Collect() {
        while (!StudioSensors.Stop.WaitOne(0)) {
            try {
                using (var output=OpenOutput())
                using (var driver=new ServiceController("PawnIO")) {
                    try {
                        if (driver.Status==ServiceControllerStatus.Running) SampleBoard(output,driver);
                    } finally { output.DeleteValue("Sample",false); }
                }
            } catch (Exception) {
                // Hardware can be unavailable during boot or resume. Never start a driver,
                // prompt a user or keep returning stale values while waiting for it.
            }
            if (StudioSensors.Stop.WaitOne(retrySeconds*1000)) return;
            retrySeconds=Math.Min(60,retrySeconds*2);
        }
    }
}
