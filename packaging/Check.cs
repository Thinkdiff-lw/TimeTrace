using System;
using System.IO;
using System.Threading;
class Check {
    static void Main() {
        string key="Local\\TT-Setup-"+Guid.NewGuid().ToString("N");
        string folder=Path.Combine(Environment.CurrentDirectory,"tests","artifacts","安装测试 "+Guid.NewGuid().ToString("N"));
        Setup.Install(folder,key);
        string file=Path.Combine(folder,"TimeTrace-Desktop.exe");
        long size=new FileInfo(file).Length;
        if(size<1000000) throw new Exception("Missing payload");
        Directory.CreateDirectory(Path.Combine(folder,"data"));
        string marker=Path.Combine(folder,"data","marker");
        File.WriteAllText(marker,"keep");
        File.WriteAllText(file,"old");
        using(var mutex=new Mutex(false,key)) {
            bool blocked=false;
            try { Setup.Install(folder,key); } catch(IOException) {blocked=true;}
            if(!blocked || File.ReadAllText(file)!="old") throw new Exception("Busy");
        }
        Setup.Install(folder,key);
        string[] backups=Directory.GetFiles(Path.Combine(folder,"backups"),"TimeTrace-Desktop.exe",SearchOption.AllDirectories);
        if(backups.Length!=1 || File.ReadAllText(backups[0])!="old" || File.ReadAllText(marker)!="keep" || new FileInfo(file).Length!=size)
            throw new Exception("Upgrade");
        Console.WriteLine("PASS clean install, busy guard, upgrade, rollback copy, data preserved");
    }
}
