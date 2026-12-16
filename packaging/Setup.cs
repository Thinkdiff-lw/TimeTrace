using System;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

class Setup {
    static string L(string zh, string en) {
        return System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh" ? zh : en;
    }
    const string Name = "TimeTrace-Desktop.exe";
    static string Title = "TimeTrace " + Build.Version + L(" 安装与升级"," Setup and Upgrade");

    static string DefaultFolder() {
        string cmd = Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run","TimeTrace","") as string;
        if (!String.IsNullOrEmpty(cmd)) {
            int i = cmd.IndexOf(Name,StringComparison.OrdinalIgnoreCase);
            if(i>=0) {
                string file = cmd.Substring(0,i+Name.Length).TrimStart('"');
                if(Path.IsPathRooted(file) && File.Exists(file)) return Path.GetDirectoryName(file);
            }
        }
        string here=AppDomain.CurrentDomain.BaseDirectory;
        if(File.Exists(Path.Combine(here,Name))) return here;
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"TimeTrace");
    }

    static string Hash(string file) {
        using(var sha=SHA256.Create())
        using(var input=File.OpenRead(file))
            return BitConverter.ToString(sha.ComputeHash(input)).Replace("-","");
    }

    internal static void Install(string folder,string mutexName) {
        bool created;
        using(var guard=new Mutex(false,mutexName,out created)) {
            if(!created) throw new IOException(L("请先右键托盘图标退出 TimeTrace，等待几秒再安装。","Exit TimeTrace from the system tray and wait a few seconds before installing."));
            Directory.CreateDirectory(folder);
            string target=Path.Combine(folder,Name);
            string id=Guid.NewGuid().ToString("N");
            string stage=target+"."+id+".tmp";
            using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("desktop"))
            using(var output=new FileStream(stage,FileMode.CreateNew,FileAccess.Write))
                stream.CopyTo(output);
            if(Hash(stage)!=Build.Hash) throw new IOException(L("安装文件校验失败，原程序未更改。","Verification failed. The original program is unchanged."));
            if(File.Exists(target)) {
                string backup=Path.Combine(folder,"backups","upgrade-"+id);
                Directory.CreateDirectory(backup);
                File.Replace(stage,target,Path.Combine(backup,Name));
            } else File.Move(stage,target);
        }
    }

    [STAThread]
    static void Main() {
        Application.EnableVisualStyles();
        try {
            string folder=DefaultFolder();
            using(var picker=new FolderBrowserDialog()) {
                picker.Description=L("选择 TimeTrace 程序目录。升级时请选择原 EXE 所在目录，保留旁边的 data 文件夹。","Choose the TimeTrace program folder. To upgrade, select the folder containing the existing EXE and keep its data folder in place.");
                if(!Directory.Exists(folder)) {
                    var choice=MessageBox.Show(L("安装到 ","Install to ")+folder+L("？\n如已有历史记录，请选“否”并指定旧程序目录。","?\nIf you already have records, choose No and select the previous program folder."),Title,MessageBoxButtons.YesNoCancel);
                    if(choice==DialogResult.Cancel) return;
                    if(choice==DialogResult.No) folder=null;
                } else {
                    picker.SelectedPath=folder;
                    folder=null;
                }
                if(folder==null) {
                    if(picker.ShowDialog()!=DialogResult.OK) return;
                    folder=picker.SelectedPath;
                }
            }
            if(File.Exists(Path.Combine(folder,"activity.db"))) throw new IOException(L("请选 data 文件夹的上一级目录。","Choose the parent folder of data."));
            bool existing=File.Exists(Path.Combine(folder,Name));
            bool data=File.Exists(Path.Combine(folder,"data","activity.db"));
            string prompt=(existing?L("升级并备份原程序","Back up and upgrade"):L("安装","Install"))+L("到\n"," in\n")+folder+"\n\n"+
                (data?L("已找到本地记录。首次运行新版将校验备份。","Local records found. TimeTrace will verify the backup on first launch."):L("未找到历史记录，启动时将创建新数据库。","No existing records found. TimeTrace will create a database on first launch."))+L("\n确认继续？","\nContinue?");
            if(MessageBox.Show(prompt,Title,MessageBoxButtons.OKCancel)!=DialogResult.OK) return;
            Install(folder,@"Local\TimeTrace-application");
            MessageBox.Show(L("安装完成，请双击运行\n","Installation complete. Double-click to start\n")+Path.Combine(folder,Name)+L("\n需要 Microsoft Edge WebView2 运行时。","\nMicrosoft Edge WebView2 Runtime is required."),Title);
        } catch(Exception ex) {MessageBox.Show(ex.Message,Title,MessageBoxButtons.OK,MessageBoxIcon.Error);}
    }
}
