using System;
using System.IO;
using System.Linq;
using System.Drawing;
using System.Windows.Forms;
using System.Reflection;
using System.Diagnostics;
using System.Threading;
using System.Security.Cryptography;
using VK03StudioRemoval;

namespace VK03StudioSetup {
 internal static class Program {
  [STAThread] static void Main() {
   Application.EnableVisualStyles();
   Application.SetCompatibleTextRenderingDefault(false);
   Application.Run(new Wizard(Suggest()));
  }
  internal static string Suggest() {
   try {
    foreach(string path in Registration.Locations())
     try { if(Installer.Inspect(Installer.Target(path))!=null)return path; } catch {}
   } catch {}
   try {
    using(var key=Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run")) {
     string cmd=key==null?null:key.GetValue("VK03Studio") as string;
     const string suffix="\\VK03Studio.exe\" --login";
     if(cmd!=null&&cmd.StartsWith("\"")&&cmd.EndsWith(suffix,StringComparison.OrdinalIgnoreCase)) {
      string path=Installer.Target(cmd.Substring(1,cmd.Length-suffix.Length-1));
      if(Installer.Inspect(path)!=null)return path;
     }
    }
   } catch {}
   return Installer.DefaultPath(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData));
  }
  internal static Stream Payload() {
   Stream zip=Assembly.GetExecutingAssembly().GetManifestResourceStream("studio.zip");
   if(zip==null)throw new IOException("缺少安装资源，请重新下载。");
   try {
    using(var hash=SHA256.Create())
     if(BitConverter.ToString(hash.ComputeHash(zip)).Replace("-","")!=Build.Digest)
      throw new IOException("安装资源损坏，请重新下载。");
    zip.Position=0;
    return zip;
   } catch { zip.Dispose(); throw; }
  }
 }

 internal sealed class Wizard : Form {
  static readonly Color Mint=Color.FromArgb(126,228,190), Ink=Color.FromArgb(17,22,30),
      Soft=Color.FromArgb(168,185,205), Tile=Color.FromArgb(38,48,63);
  readonly TextBox path=new TextBox();
  readonly CheckBox desktop=new CheckBox();
  readonly Label heading,detail,status;
  readonly Button browse,go,close;
  readonly ProgressBar bar=new ProgressBar();
  bool busy,done;

  T Put<T>(T control,int x,int y,int width,int height) where T:Control {
   control.SetBounds(x,y,width,height);
   Controls.Add(control);
   return control;
  }
  Label Line(string value,int y,float size,Color color,bool bold=false,int height=28) {
   return Put(new Label{Text=value,ForeColor=color,UseMnemonic=false,
      Font=new Font(Font.FontFamily,size,bold?FontStyle.Bold:FontStyle.Regular)},32,y,558,height);
  }
  Button ActionButton(string value,int x,int y,int w,bool main=false) {
   var b=Put(new Button{Text=value,FlatStyle=FlatStyle.Flat,BackColor=main?Mint:Tile,
        ForeColor=main?Ink:Color.White,Cursor=Cursors.Hand},x,y,w,36);
   b.FlatAppearance.BorderSize=0;
   return b;
  }
  internal Wizard(string initial) {
   Text="VK03 Studio 安装向导";
   Font=new Font("Microsoft YaHei UI",10);
   AutoScaleMode=AutoScaleMode.Dpi;
   AutoScaleDimensions=new SizeF(96,96);
   ClientSize=new Size(622,420);
   FormBorderStyle=FormBorderStyle.FixedDialog;
   StartPosition=FormStartPosition.CenterScreen;
   MaximizeBox=false;
   BackColor=Ink;
   ForeColor=Color.White;
   Line("VK03  STUDIO     /     "+Build.Version+"     ·     WINDOWS  x64",24,10,Mint,true);
   heading=Line("选择安装位置",59,19,Color.White,true,46);
   detail=Line("仅为当前用户安装。升级时，请先从托盘退出 Studio。",112,10,Soft);
   path.BackColor=Tile;
   path.ForeColor=Color.White;
   path.BorderStyle=BorderStyle.FixedSingle;
   path.Text=initial;
   Put(path,34,161,452,30);
   browse=ActionButton("浏览…",498,155,90);
   desktop.Text="创建桌面快捷方式";
   desktop.Checked=true;
   Put(desktop,34,210,260,28);
   Line("开始菜单可启动应用，Windows 设置可卸载。保留已有方案、素材和登录设置。",250,9,Soft,false,43);
   status=Line("可以选择空目录，或直接选择旧版 VK03Studio.exe 所在的文件夹。",300,9.5f,Mint,false,54);
   bar.Style=ProgressBarStyle.Marquee;
   Put(bar,34,218,554,6);
   bar.Hide();
   close=ActionButton("取消",346,360,92);
   go=ActionButton("检查并安装",451,360,137,true);
   AcceptButton=go;
   CancelButton=close;
   close.Click+=(s,e)=>Close();
   FormClosing+=(s,e)=>e.Cancel=busy;
   browse.Click+=(s,e)=>{
    using(var picker=new FolderBrowserDialog{Description="选择空目录或旧版程序所在文件夹",SelectedPath=path.Text}) {
     if(picker.ShowDialog(this)==DialogResult.OK)path.Text=picker.SelectedPath;
    }
   };
   go.Click+=(s,e)=>Start();
  }
  void LockUI(bool value) {
   busy=value;
   path.ReadOnly=value||done;
   browse.Enabled=go.Enabled=close.Enabled=desktop.Enabled=!value;
   bar.Visible=value;
   desktop.Visible=!value&&!done;
   browse.Visible=!done;
  }
  void Start() {
   try {
    if(done) {
     Process.Start(new ProcessStartInfo(Path.Combine(path.Text,"VK03Studio.exe")){WorkingDirectory=path.Text,UseShellExecute=false});
     Close();
     return;
    }
    string root=Installer.Target(path.Text.Trim());
    var current=Installer.Inspect(root);
    var target=new Version(Build.Version);
    if(current!=null&&current>target)throw new IOException("已安装更高版本，请另选目录。");
    if(current!=null) {
     string title=current==target?"重新安装":"覆盖升级";
     if(MessageBox.Show(this,title+"  "+current+"  →  "+target+"\r\n"+root+
       "\r\n\r\n将替换未修改的程序文件，保留方案、素材和设置。继续吗？",
       title,MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return;
    }
    path.Text=root;
    bool link=desktop.Checked;
    LockUI(true);
    heading.Text=current==null?"正在安装":"正在更新";
    status.Text="正在验证安装包…";
    var thread=new Thread(()=>{
     try {
      string note;
      using(var zip=Program.Payload())
       note=Installer.Apply(zip,root,target,current,p=>Registration.Install(p,Build.Version,link),
         msg=>BeginInvoke(new Action(()=>status.Text=msg)));
      BeginInvoke(new Action(()=>Finish(true,note)));
     } catch(Exception ex) {
      BeginInvoke(new Action(()=>Finish(false,ex.Message)));
     }
    });
    thread.SetApartmentState(ApartmentState.STA);
    thread.Start();
   } catch(Exception error) {
    LockUI(false);
    MessageBox.Show(this,error.Message,Text,MessageBoxButtons.OK,MessageBoxIcon.Warning);
   }
  }
  internal void Finish(bool ok,string note) {
   done=ok;
   LockUI(false);
   heading.Text=ok?"安装完成":"选择安装位置";
   if(ok) {
    detail.Text="可从这里启动 Studio，也可直接运行安装目录中的 VK03Studio.exe。";
    status.Text=String.IsNullOrEmpty(note)?"已安装 VK03 Studio "+Build.Version+"。":note;
    go.Text="启动 Studio";
    close.Text="完成";
    if(note.Length>65)MessageBox.Show(this,note,Text);
   } else {
    status.Text="安装未完成。请按提示处理后重试。";
    MessageBox.Show(this,note,Text,MessageBoxButtons.OK,MessageBoxIcon.Warning);
   }
  }
 }
}
