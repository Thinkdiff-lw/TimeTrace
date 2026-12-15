"""Build an offline Windows installer from a freshly built desktop executable."""
from pathlib import Path
import hashlib
import os
import runpy
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
version=runpy.run_path(str(root/'release_version.py'))['VERSION']
exe=Path(sys.argv[1]).resolve()
dest=exe.parent
compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
def checksum(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest().upper()

def build():
    scratch=root/'build'/('installer-'+dest.name)
    scratch.mkdir(parents=True,exist_ok=True)
    info=scratch/'Build.cs'
    info.write_text(f'''using System.Reflection;
[assembly: AssemblyVersion("{version}.0")]
[assembly: AssemblyFileVersion("{version}.0")]
[assembly: AssemblyProduct("TimeTrace")]
class Build {{
    public const string Version="{version}";
    public const string Hash="{checksum(exe)}";
}}
''','utf8')
    opts=[str(compiler),'/nologo','/optimize+','/win32icon:icon.ico','/resource:'+str(exe)+',desktop',
          '/reference:System.Windows.Forms.dll']
    sources=[str(root/'packaging/Setup.cs'),str(info)]
    setup=dest/('TimeTrace-Setup-'+version+'.exe')
    subprocess.run(opts+['/target:winexe','/out:'+str(setup)]+sources,cwd=root,check=True)
    check=scratch/'Check.exe'
    subprocess.run(opts+['/target:exe','/main:Check','/out:'+str(check),str(root/'packaging/Check.cs')]+sources,cwd=root,check=True)
    subprocess.run([str(check)],cwd=root,check=True)
    (dest/'SHA256SUMS.txt').write_text(''.join(checksum(f)+'  '+f.name+'\n' for f in [exe,setup]),'utf8')
    print(setup)

if __name__=='__main__':
    build()
