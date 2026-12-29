// Read-only sampler. Optional CPU/board worker has output only and no command listener.
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using LibreHardwareMonitor.Hardware;

class StudioSensors {
    internal static readonly ManualResetEvent Stop = new ManualResetEvent(false);
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static readonly UTF8Encoding Utf8 = new UTF8Encoding(false);
    static readonly bool Admin = new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator);
    static bool Driver {
        get { using (var k=Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\PawnIO")) return k!=null; }
    }
    internal sealed class Sample {
        public Dictionary<string,double> values = new Dictionary<string,double>();
        public Dictionary<string,string> sources = new Dictionary<string,string>();
        public bool admin=Admin, pawn=Driver;
        public string state="ok";
        readonly Dictionary<string,int> rank=new Dictionary<string,int>();
        public void Add(string key, double v, string name, int priority) {
            if (Double.IsNaN(v) || Double.IsInfinity(v)) return;
            if (key.EndsWith("_temp") && (v<=0 || v>130)) return;
            if (key.EndsWith("_power") && (v<=0 || v>2000)) return;
            if (key.EndsWith("_fan") && (v<0 || v>30000)) return;
            if (key=="gpu" && (v<0 || v>100)) return;
            if (rank.ContainsKey(key) && (rank[key]>priority || (rank[key]==priority && values[key]>=v))) return;
            rank[key]=priority;
            values[key]=Math.Round(v,2);
            sources[key]=name;
        }
        public void Read(IHardware hw) {
            try {
                hw.Update();
                string id=hw.Identifier.ToString().ToLowerInvariant();
                bool cpu=id.StartsWith("/intelcpu/") || id.StartsWith("/amdcpu/");
                bool gpu=id.StartsWith("/gpu-");
                foreach (var s in hw.Sensors) {
                    float? value=s.Value;
                    if (!value.HasValue) continue;
                    double v=value.Value;
                    string n=s.Name, lower=n.ToLowerInvariant();
                    switch (s.SensorType) {
                        case SensorType.Temperature:
                            if (cpu && Admin && pawn) {
                                if (lower=="cpu package") Add("cpu_temp",v,n,5);
                                else if (lower.Contains("tctl/tdie") || lower.Contains("(tdie)")) Add("cpu_temp",v,n,4);
                                else if (lower=="core max") Add("cpu_temp",v,n,3);
                                else if (Regex.IsMatch(lower,@"^(?:[pe]-)?core #?\d+$")) Add("cpu_temp",v,"Core Max",1);
                            } else if (gpu && Regex.IsMatch(lower,@"^gpu (core|temperature|die)$")) Add("gpu_temp",v,n,2);
                            else if (!gpu && !cpu && Regex.IsMatch(lower,@"^(dimm|ddr[345]|dram|ram)(?:[\s#_:-]*\d+)?(?: temperature)?$"))
                                Add("ram_temp",v,"DIMM Max",2);
                            break;
                        case SensorType.Fan:
                            if (gpu && lower.Contains("fan")) Add("gpu_fan",v,"GPU Fan Max",2);
                            else if (!gpu && Regex.IsMatch(lower,@"^cpu(?:[ _-]*fan)?(?:[ #]*1)?$")) Add("cpu_fan",v,n,2);
                            break;
                        case SensorType.Power:
                            if (cpu && Admin && pawn && Regex.IsMatch(lower,@"^cpu (package|ppt|total)$")) Add("cpu_power",v,n,lower=="cpu package"?3:2);
                            if (gpu && Regex.IsMatch(lower,@"^(gpu (package|power|total)|board power)$")) Add("gpu_power",v,n,2);
                            break;
                        case SensorType.Load:
                            if (gpu && (lower=="gpu core" || lower=="gpu d3d 3d")) Add("gpu",v,n,lower=="gpu core"?3:1);
                            break;
                    }
                }
            } catch (Exception) { state="partial"; }
            foreach (var sub in hw.SubHardware) Read(sub);
        }
    }
    static void Emit(TextWriter output, Sample sample) {
        output.WriteLine(Json.Serialize(sample));
        output.Flush();
    }
    // Only one elevated sampler should open the same board, across all sessions.
    // This mutex never conveys authority. A busy or inaccessible lock fails closed.
    static Mutex TryBoardLock() {
        var acl=new MutexSecurity();
        acl.SetAccessRuleProtection(true,false);
        foreach (var id in new[] {WellKnownSidType.LocalSystemSid,WellKnownSidType.BuiltinAdministratorsSid})
            acl.AddAccessRule(new MutexAccessRule(new SecurityIdentifier(id,null),MutexRights.FullControl,AccessControlType.Allow));
        bool created;
        Mutex gate;
        try { gate=new Mutex(false,@"Global\VK03StudioBoard.Sampling.v1",out created,acl); }
        catch (UnauthorizedAccessException) { return null; }
        catch (WaitHandleCannotBeOpenedException) { return null; }
        try { if (gate.WaitOne(0)) return gate; }
        catch (AbandonedMutexException) { return gate; }
        gate.Dispose();
        return null;
    }
    internal static void Run(Action<Sample> emit, bool once, bool boardOnly=false, bool gpuOnly=false) {
        using (var gate=!gpuOnly && Admin && Driver ? TryBoardLock() : null) {
            if (boardOnly && gate==null) throw new InvalidOperationException("Board sampling unavailable.");
            try { Collect(emit,once,boardOnly,gate!=null); }
            finally { if (gate!=null) gate.ReleaseMutex(); }
        }
    }
    static void Collect(Action<Sample> emit, bool once, bool boardOnly, bool low) {
        var pc=new Computer();
        try {
            pc.IsCpuEnabled=low;
            pc.IsGpuEnabled=!boardOnly;
            if (!once) emit(new Sample {state="starting"});
            pc.IsMotherboardEnabled=low;
            pc.IsMemoryEnabled=low;
            bool partial=false;
            try { pc.Open(); }
            catch (Exception) {
                partial=true;
                try { pc.Close(); } catch { }
                pc=new Computer { IsCpuEnabled=low,IsGpuEnabled=!boardOnly };
                pc.Open();
            }
            int count=0;
            while (!Stop.WaitOne(0)) {
                var result=new Sample();
                if (partial) result.state="partial";
                var all=pc.Hardware;
                // Pick one physical GPU, preferring a discrete card over an iGPU.
                var card=all.Where(h=>h.Identifier.ToString().StartsWith("/gpu-"))
                    .OrderBy(h=>h.Identifier.ToString().StartsWith("/gpu-nvidia/")?0:h.Identifier.ToString().StartsWith("/gpu-amd/")?1:2).FirstOrDefault();
                foreach (var hw in all) if (!hw.Identifier.ToString().StartsWith("/gpu-") || hw==card) result.Read(hw);
                if (!once || ++count>=3) {
                    emit(result);
                    if (once) break;
                }
                if (Stop.WaitOne(1000)) break;
            }
        } finally { pc.Close(); }
    }
    static void WatchInput() {
        var t=new Thread(delegate() {
            try { Console.OpenStandardInput().ReadByte(); } catch { }
            Stop.Set();
        });
        t.IsBackground=true; t.Start();
    }
    static int Main(string[] args) {
        if (args.Length==2 && args[0]=="--board") {
            if (!Admin || !Driver || !Regex.IsMatch(args[1],@"\A[a-f0-9]{32}\z")) return 2;
            try {
                using(var pipe=new NamedPipeClientStream(".","VK03Studio-"+args[1],
                    PipeDirection.Out,PipeOptions.None,TokenImpersonationLevel.Anonymous)) {
                    pipe.Connect(5000);
                    using(var output=new StreamWriter(pipe,Utf8)) Run(s=>Emit(output,s),false,true);
                }
                return 0;
            } catch(IOException) { return 0; }
              catch(Exception) { return 3; }
        }
        if (args.Length!=1 || (args[0]!="--stream" && args[0]!="--gpu-stream" && args[0]!="--probe")) return 2;
        try {
            using (var output=new StreamWriter(Console.OpenStandardOutput(),Utf8)) {
                if (args[0]!="--probe") WatchInput();
                Run(s=>Emit(output,s),args[0]=="--probe",false,args[0]=="--gpu-stream");
            }
            return 0;
        } catch (IOException) { return 0; }
          catch (Exception) { return 3; }
    }
}
