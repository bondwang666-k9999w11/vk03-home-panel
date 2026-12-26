// VK03 Screen Probe. Windows PnP metadata only. Never open a USB/HID handle.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using System.Threading.Tasks;
using Microsoft.Win32;
using System.Reflection;

[assembly: AssemblyTitle("VK03 屏幕诊断")]
[assembly: AssemblyProduct("VK03 Screen Probe")]
[assembly: AssemblyVersion("1.0.0.0")]

namespace VK03Probe {
internal class Node {
    internal uint Id, Parent, Problem;
    internal string Bus, Key, MI, Usage, UsbClass, Service, Version;
    internal bool Hint, Started, StatusKnown;
    internal string Status {
        get { return !StatusKnown ? "状态未知" : Problem!=0 ? "错误 "+Problem : Started ? "已启动" : "未启动"; }
    }
    internal static readonly Regex Pattern = new Regex(
        @"^(USB|HID)\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})(?=&|\\)([^\\]*)\\",RegexOptions.CultureInvariant);
    internal static Node Parse(string instance,string hardware,string compat,string product,string service,string version) {
        var m=Pattern.Match(instance.ToUpperInvariant());
        if(!m.Success) return null;
        var n=new Node();
        n.Bus=m.Groups[1].Value;
        n.Key=m.Groups[2].Value+":"+m.Groups[3].Value;
        n.MI=Regex.Match(m.Groups[4].Value,@"&MI_([0-9A-F]{2})(?:&|$)").Groups[1].Value;
        string codes=(hardware+" "+compat).ToUpperInvariant();
        var usage=Regex.Match(codes,@"UP:([0-9A-F]{4})_U:([0-9A-F]{4})\b");
        n.Usage=usage.Success?usage.Groups[1].Value+"/"+usage.Groups[2].Value:"";
        n.UsbClass=Regex.Match(codes,@"USB\\CLASS_([0-9A-F]{2})(?:&|\b)").Groups[1].Value;
        n.Hint=Regex.IsMatch(product,@"Valkyrie|瓦尔基里|VK03|MCVKC|MS[ -]?912|USB[ -]?Display|USB[ -]?Monitor|Touch[ -]?Screen|触摸屏|触控屏|Myth\.?Cool|Vk-Cop",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
        // User-controlled device names, IDs, paths and arbitrary driver strings never enter the report.
        string[] services={"usbccgp","hidusb","winusb","libusb0","libusbk","usbvideo","wudfrd","usbhub3","usbhub","mouhid","kbdhid","usbstor","usbser","usbaudio","usbaudio2","usbprint","usbscan","hidclass","uaspstor"};
        n.Service=service.Length==0?"未登记":services.FirstOrDefault(x=>String.Equals(x,service,StringComparison.OrdinalIgnoreCase))??"其他驱动";
        n.Version=Regex.IsMatch(version,@"\A[0-9]{1,5}(\.[0-9]{1,5}){1,3}\z")?version:"";
        return n;
    }
    internal string Summary() {
        return Bus+(MI==""?"":" MI_"+MI)+(UsbClass==""?"":" 类 "+UsbClass)+(Usage==""?"":" 用途 "+Usage)
            +"    "+Status+"    "+Service+" "+Version;
    }
}
internal class Group {
    internal Node Root;
    internal int Hub;
    internal List<Node> Items=new List<Node>();
    internal string Role {
        get {
            if(Root.Key=="345F:9132")return "Studio 显示 ID";
            if(Root.Key=="374A:A401")return "Studio 触摸 ID";
            if(Items.Any(i=>i.Usage=="000D/0004"))return "触摸候选";
            if(Items.Any(i=>i.Hint))return "名称匹配";
            if(Items.Any(i=>i.Usage=="FF00/0001") && Items.Any(i=>i.MI=="03"))return "复合接口候选";
            return "";
        }
    }
    internal static List<Group> Build(List<Node> nodes) {
        var groups=new List<Group>();
        var byId=nodes.ToDictionary(n=>n.Id);
        var map=new Dictionary<uint,Group>();
        var hubs=new Dictionary<uint,int>();
        foreach(var node in nodes.OrderBy(n=>n.Bus=="USB" && n.MI==""?0:n.Bus=="USB"?1:2)){
            var root=node;
            for(int depth=0;depth<5;depth++) {
                Node parent;
                if(root.Bus=="USB" && root.MI=="")break;
                if(!byId.TryGetValue(root.Parent,out parent)||parent.Key!=node.Key)break;
                root=parent;
            }
            Group g;
            if(!map.TryGetValue(root.Id,out g)){
                int hub=0;
                if(root.Parent!=0 && root.Bus=="USB" && root.MI==""){
                    if(!hubs.ContainsKey(root.Parent))hubs[root.Parent]=hubs.Count+1;
                    hub=hubs[root.Parent];
                }
                g=new Group{Root=root,Hub=hub};
                map.Add(root.Id,g);groups.Add(g);
            }
            g.Items.Add(node);
        }
        return groups.OrderBy(g=>g.Role=="").ThenBy(g=>g.Hub).ThenBy(g=>g.Root.Key).ToList();
    }
}
internal static class Inventory {
    [StructLayout(LayoutKind.Sequential)]
    struct Info { public uint Size; public Guid Class; public uint Id; public IntPtr Reserved; }
    [StructLayout(LayoutKind.Sequential)]
    struct Key { public Guid Guid; public uint Pid; }
    [DllImport("setupapi.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern IntPtr SetupDiGetClassDevsW(IntPtr cls,string enumerator,IntPtr window,uint flags);
    [DllImport("setupapi.dll",SetLastError=true)]
    static extern bool SetupDiEnumDeviceInfo(IntPtr set,uint index,ref Info info);
    [DllImport("setupapi.dll")]
    static extern bool SetupDiDestroyDeviceInfoList(IntPtr set);
    [DllImport("setupapi.dll",CharSet=CharSet.Unicode)]
    static extern bool SetupDiGetDeviceInstanceIdW(IntPtr set,ref Info info,StringBuilder buf,uint size,out uint need);
    [DllImport("setupapi.dll",CharSet=CharSet.Unicode)]
    static extern bool SetupDiGetDeviceRegistryPropertyW(IntPtr set,ref Info info,uint prop,out uint type,byte[] data,uint length,out uint need);
    [DllImport("setupapi.dll",CharSet=CharSet.Unicode)]
    static extern bool SetupDiGetDevicePropertyW(IntPtr set,ref Info info,ref Key key,out uint type,byte[] data,uint length,out uint need,uint flags);
    [DllImport("cfgmgr32.dll")]
    static extern uint CM_Get_Parent(out uint parent,uint dev,uint flags);
    [DllImport("cfgmgr32.dll")]
    static extern uint CM_Get_DevNode_Status(out uint state,out uint problem,uint dev,uint flags);
    static string Property(IntPtr set,ref Info info,uint prop) {
        byte[] b=new byte[8192];uint type,len;
        if(!SetupDiGetDeviceRegistryPropertyW(set,ref info,prop,out type,b,(uint)b.Length,out len)||(type!=1 && type!=7))return "";
        return Encoding.Unicode.GetString(b,0,(int)len).TrimEnd('\0').Replace('\0',' ');
    }
    static string TextKey(IntPtr set,ref Info info,string guid,uint pid){
        var key=new Key{Guid=new Guid(guid),Pid=pid};
        byte[] b=new byte[2048];uint type,len;
        if(!SetupDiGetDevicePropertyW(set,ref info,ref key,out type,b,(uint)b.Length,out len,0)||type!=18)return "";
        return Encoding.Unicode.GetString(b,0,(int)len).TrimEnd('\0');
    }
    internal static List<Group> Read() {
        var list=new List<Node>();
        IntPtr set=SetupDiGetClassDevsW(IntPtr.Zero,null,IntPtr.Zero,6); // present, all classes
        if(set==new IntPtr(-1))throw new InvalidOperationException();
        try{
            for(uint i=0;;i++){
                var info=new Info{Size=(uint)Marshal.SizeOf(typeof(Info))};
                if(!SetupDiEnumDeviceInfo(set,i,ref info)){
                    if(Marshal.GetLastWin32Error()==259) break;
                    throw new InvalidOperationException();
                }
                uint need;
                var b=new StringBuilder(512);
                if(!SetupDiGetDeviceInstanceIdW(set,ref info,b,512,out need))continue;
                var id=b.ToString();
                if(!Node.Pattern.IsMatch(id.ToUpperInvariant()))continue;
                var n=Node.Parse(id,Property(set,ref info,1),Property(set,ref info,2),
                    Property(set,ref info,0)+" "+Property(set,ref info,12)+" "+TextKey(set,ref info,"540b947e-8b40-45bc-a8a2-6a0b894cbda2",4),
                    Property(set,ref info,4),TextKey(set,ref info,"a8b865dd-2e3d-4094-ad97-e593a70c75d6",3));
                if(n==null)continue;
                n.Id=info.Id;
                if(CM_Get_Parent(out n.Parent,info.Id,0)!=0)n.Parent=0;
                uint status;
                n.StatusKnown=CM_Get_DevNode_Status(out status,out n.Problem,info.Id,0)==0;
                n.Started=(status&8)!=0;
                list.Add(n);
            }
        }finally{SetupDiDestroyDeviceInfoList(set);}
        return Group.Build(list);
    }
}

internal static class Report {
    public const string Version="1.0.0";
    internal static readonly string[] Models={"不确定","VK03","VK03-M","VK03TOU","其他"};
    internal static readonly string[] Sizes={"不确定","360×960","432×864","576×1152","480×480","其他"};
    static string SystemBuild(){
        try{
            string build=Registry.GetValue(@"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion","CurrentBuildNumber","") as string;
            if(build!=null && Regex.IsMatch(build,@"\A[0-9]{4,6}\z"))return build;
        }catch{}
        return "未知";
    }
    internal static string Render(List<Group> all,int model,int size,bool includeAll){
        var text=new StringBuilder();
        text.AppendLine("VK03 Screen Probe  "+Version+"   /   Windows x64  Build "+SystemBuild());
        text.AppendLine("用户选择    "+Models[model]+"    原厂分辨率 "+Sizes[size]);
        int d=all.Count(g=>g.Root.Bus=="USB" && g.Root.MI=="" && g.Root.Key=="345F:9132");
        int t=all.Count(g=>g.Root.Bus=="USB" && g.Root.MI=="" && g.Root.Key=="374A:A401");
        text.AppendLine("Studio 已知 ID    display="+d+"  touch="+t+"    系统 libusb0.dll "+
            (File.Exists(Path.Combine(Environment.SystemDirectory,"libusb0.dll"))?"存在（未加载）":"未找到"));
        if(size>=2)text.AppendLine("该分辨率尚未适配 Studio。请勿强制连接或替换驱动。");
        if(d==0 || t==0)text.AppendLine("没有找到完整的已知组合。可能是其他型号或设备未枚举。");
        else if(d>1 || t>1)text.AppendLine("同类设备不止一台，请注明是否同时接有水冷屏。");
        else text.AppendLine("已找到一组已知 ID。仅凭 ID 不能确认兼容性。");
        var show=all.Where(g=>includeAll || g.Role!="").ToList();
        text.AppendLine();
        text.AppendLine((includeAll?"全部 USB / HID（含其他外设）":"屏幕相关候选")+"    "+show.Count+" 组");
        if(show.Count==0)text.AppendLine("没有匹配的候选。可勾选「包含其他 USB 设备」后复查。");
        int index=0;
        foreach(Group g in show){
            text.AppendLine();
            text.AppendLine("["+(++index).ToString("00")+"]  "+g.Root.Key+"    "+(g.Role==""?"其他设备":g.Role)
                +"    上级分组 "+(g.Hub==0?"未知":"H"+g.Hub));
            foreach(var line in g.Items.Select(n=>n.Summary()).GroupBy(x=>x))text.AppendLine("  "+line.Key+(line.Count()>1?"  ×"+line.Count():""));
        }
        text.AppendLine();
        text.AppendLine("上级分组仅供本次对照。未读取芯片、视频端口或触摸事件。");
        return text.ToString();
    }
}

internal class ProbeForm:Form {
    readonly ComboBox model=Choice(Report.Models),size=Choice(Report.Sizes);
    readonly CheckBox more=new CheckBox {AutoSize=true,Text="包含其他 USB 设备（会列出其他外设的硬件 ID）",Margin=new Padding(0,9,0,6)};
    readonly TextBox report=new TextBox {Multiline=true,ReadOnly=true,WordWrap=true,ScrollBars=ScrollBars.Vertical,BorderStyle=BorderStyle.None,Dock=DockStyle.Fill,BackColor=Color.FromArgb(22,30,43),ForeColor=Color.FromArgb(227,235,246)};
    readonly Button scan=ActionButton("重新检测",false),copy=ActionButton("复制报告",false),save=ActionButton("保存 TXT",true);
    readonly Label note=Caption("",10,Color.LightSteelBlue);
    List<Group> devices;
    static ComboBox Choice(string[] entries) {
        var c=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList,Width=128,Margin=new Padding(4,5,24,0)};
        c.Items.AddRange(entries);c.SelectedIndex=0;return c;
    }
    static Label Caption(string text,float pts,Color color){
        return new Label{Text=text,AutoSize=true,Font=new Font("Microsoft YaHei UI",pts),ForeColor=color,Margin=new Padding(0,7,4,5)};
    }
    static Button ActionButton(string text,bool primary){
        var b=new Button{Text=text,Width=116,Height=38,FlatStyle=FlatStyle.Flat,Cursor=Cursors.Hand,
            BackColor=primary?Color.FromArgb(110,229,192):Color.FromArgb(48,64,84),
            ForeColor=primary?Color.FromArgb(11,34,35):Color.White,Margin=new Padding(0,6,12,0)};
        b.FlatAppearance.BorderSize=0;return b;
    }
    public ProbeForm(){
        Text="VK03 屏幕诊断   ·   "+Report.Version;
        AutoScaleMode=AutoScaleMode.Dpi;AutoScaleDimensions=new SizeF(96,96);
        BackColor=Color.FromArgb(13,19,29);ForeColor=Color.White;
        Font=new Font("Microsoft YaHei UI",10);StartPosition=FormStartPosition.CenterScreen;
        MinimumSize=new Size(680,480);ClientSize=new Size(820,626);
        var layout=new TableLayoutPanel{Dock=DockStyle.Fill,ColumnCount=1,RowCount=8,Padding=new Padding(22,12,22,12)};
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        for(int i=0;i<8;i++)layout.RowStyles.Add(new RowStyle(i==4?SizeType.Percent:SizeType.AutoSize,100));
        Controls.Add(layout);
        layout.Controls.Add(Caption("VK03   /   屏幕硬件诊断",17,Color.FromArgb(117,232,196)),0,0);
        layout.Controls.Add(Caption("仅查看 Windows 设备信息。无需关闭原厂软件，不操作屏幕，不联网。",10,Color.LightSteelBlue),0,1);
        var choices=new FlowLayoutPanel{AutoSize=true,Dock=DockStyle.Fill,Margin=new Padding(0,8,0,0)};
        choices.Controls.AddRange(new Control[]{Caption("机箱型号",10,Color.White),model,Caption("原厂显示的分辨率",10,Color.White),size});
        layout.Controls.Add(choices,0,2);layout.Controls.Add(more,0,3);
        var card=new Panel{Dock=DockStyle.Fill,BackColor=report.BackColor,Padding=new Padding(14,12,10,12),Margin=new Padding(0,6,0,6)};
        card.Controls.Add(report);layout.Controls.Add(card,0,4);
        layout.Controls.Add(Caption("报告不含完整序列号、设备路径或用户名。请先检查预览，再自行分享。",9,Color.LightSteelBlue),0,5);
        var row=new FlowLayoutPanel{AutoSize=true,Dock=DockStyle.Fill,Margin=Padding.Empty};
        row.Controls.AddRange(new Control[]{save,copy,scan});layout.Controls.Add(row,0,6);
        layout.Controls.Add(note,0,7);
        save.Enabled=copy.Enabled=false;
        size.SelectedIndexChanged+=delegate{RefreshReport();};
        model.SelectedIndexChanged+=delegate{RefreshReport();};
        more.CheckedChanged+=delegate{RefreshReport();};
        scan.Click+=delegate{Scan();};Shown+=delegate{Scan();};
        copy.Click+=delegate{
            try{Clipboard.SetText(report.Text);note.Text="已复制预览内容，请粘贴到反馈消息中。";}
            catch{note.Text="剪贴板暂不可用，请保存 TXT。";}
        };
        save.Click+=delegate{
            using(var dialog=new SaveFileDialog{Title="保存诊断报告",Filter="文本文件 (*.txt)|*.txt",FileName="VK03-Screen-Report.txt",DefaultExt="txt",OverwritePrompt=true}){
                if(dialog.ShowDialog(this)!=DialogResult.OK)return;
                try{File.WriteAllText(dialog.FileName,report.Text,new UTF8Encoding(true));note.Text="已保存 TXT。文件只在本地，请自行发送给开发者。";}
                catch{note.Text="保存失败，请选择可写入的文件夹。";}
            }
        };
    }
    async void Scan(){
        devices=null;scan.Enabled=save.Enabled=copy.Enabled=false;
        report.Text="正在读取设备列表…";note.Text="检测中";
        try{
            var found=await Task.Run(()=>Inventory.Read());
            if(IsDisposed)return;
            Present(found);
        }catch{
            if(IsDisposed)return;
            report.Text="未能读取 Windows 设备信息。请稍后重新检测。";
            note.Text="检测未完成，未生成报告。";
        }finally{if(!IsDisposed)scan.Enabled=true;}
    }
    internal void Present(List<Group> found){
        devices=found;save.Enabled=copy.Enabled=true;RefreshReport();
    }
    void RefreshReport(){
        if(devices==null)return;
        report.Text=Report.Render(devices,model.SelectedIndex,size.SelectedIndex,more.Checked);
        report.SelectionStart=0;report.ScrollToCaret();
        note.Text=more.Checked?"扩展报告含其他设备的 ID，发送前请核对。":"按原厂页面选择型号与分辨率。不确定可保留默认值。";
    }
    [STAThread]
    public static void Main(){
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new ProbeForm());
    }
}
}
