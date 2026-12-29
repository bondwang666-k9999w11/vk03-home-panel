// Console check for .NET Framework. Never call either Main method or start the service.
using System;
using System.IO;
using System.Reflection;
using System.ServiceProcess;

class TestBoardPayload {
    static void Main(string[] args) {
        var setup=Assembly.Load(File.ReadAllBytes(args[0]));
        using(var stream=setup.GetManifestResourceStream("payload.StudioBoardService.exe"))
        using(var copy=new MemoryStream()) {
            stream.CopyTo(copy);
            var service=Assembly.Load(copy.ToArray());
            if(setup.EntryPoint.DeclaringType.Name!="StudioBoardSetup" ||
               service.EntryPoint.DeclaringType.Name!="StudioBoardService") throw new Exception("Unexpected entry point");
            var type=service.GetType("StudioBoardService",true);
            var sampleType=service.GetType("StudioSensors+Sample",true);
            using(var host=(ServiceBase)Activator.CreateInstance(type,true)) {
                if(host.ServiceName!="VK03StudioBoard") throw new Exception("Unexpected service name");
                var sample=Activator.CreateInstance(sampleType,true);
                sampleType.GetField("admin").SetValue(sample,true);
                sampleType.GetField("pawn").SetValue(sample,true);
                var add=sampleType.GetMethod("Add");
                add.Invoke(sample,new object[]{"cpu_temp",57.3,"CPU Package",5});
                add.Invoke(sample,new object[]{"cpu_fan",1200.0,"CPU Fan",1});
                var snapshot=type.GetMethod("Snapshot",BindingFlags.NonPublic|BindingFlags.Instance);
                for(int i=0;i<2;i++) Console.WriteLine((string)snapshot.Invoke(host,new[]{sample}));
            }
        }
    }
}
