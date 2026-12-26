using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows.Forms;
namespace VK03Probe {
internal class Tests {
    static void Check(bool ok,string name){if(!ok)throw new Exception(name);}
    static Node Fake(uint id,uint parent,string instance,string hw,string product,string service) {
        Node n=Node.Parse(instance+@"\PRIVATE-123456789",hw,"",product,service,"1.0.0.3");
        n.Id=id;n.Parent=parent;n.StatusKnown=true;n.Started=true;return n;
    }
    [STAThread]
    public static void Main(){
        var test=new List<Node>{
            Fake(1,9,@"USB\VID_345F&PID_9132","","","usbccgp"),
            Fake(2,1,@"USB\VID_345F&PID_9132&MI_03",@"USB\Class_FF&SubClass_00","MS USB Display","libusb0"),
            Fake(3,9,@"USB\VID_374A&PID_A401","","","hidusb"),
            Fake(4,3,@"HID\VID_374A&PID_A401&COL01","HID_DEVICE_UP:000D_U:0004","Touch screen",""),
            Fake(5,8,@"USB\VID_0123&PID_4567","","Valkyrie PRIVATE",@"C:\Users\PRIVATE"),
            Fake(6,7,@"USB\VID_FFFF&PID_1234","","PRIVATE","USBSTOR")
        };
        test[4].Started=false;test[4].Problem=28;
        var groups=Group.Build(test);
        var s=Report.Render(groups,3,2,false);
        Check(groups.Count==4 && groups[0].Hub==groups[1].Hub,"parent groups");
        Check(s.Contains("MI_03") && s.Contains("000D/0004") && s.Contains("libusb0 1.0.0.3"),"interfaces");
        Check(s.Contains("VK03TOU") && s.Contains("432×864") && s.Contains("尚未适配"),"unverified resolution");
        Check(s.Contains("0123:4567") && s.Contains("28") && !s.Contains("FFFF:1234"),"candidates");
        string all=Report.Render(groups,0,0,true);
        Check(all.Contains("FFFF:1234") && !all.Contains("PRIVATE") && !all.Contains(@"\") && !all.Contains("VID_"),"privacy");
        Check(Node.Parse(@"USB\VID_5678&PID_9012\private","","","","","1.2\nPRIVATE").Version=="","driver filtering");
        Check(!Report.Render(Group.Build(new List<Node>()),0,0,false).Contains("已找到一组"),"no devices");
        test.Add(Fake(7,8,@"USB\VID_345F&PID_9132","","",""));
        Check(Report.Render(Group.Build(test),0,0,false).Contains("display=2  touch=1"),"duplicates");
        var unknown=Group.Build(test.GetRange(4,2));
        Check(Report.Render(unknown,0,0,false).Contains("display=0  touch=0"),"unknown devices");
        Application.EnableVisualStyles();
        using(var f=new ProbeForm()){
            f.CreateControl();f.PerformLayout();f.Present(groups);
            Check(f.Controls.Count>0,"form");
        }
        Console.WriteLine("PASS grouping, MI, HID usage, unknown, missing driver, duplicates, reports, filtering, UI");
    }
}
}
