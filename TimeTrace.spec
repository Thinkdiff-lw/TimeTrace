# PyInstaller 打包配置；使用「打包.bat」生成独立构建目录。
from PyInstaller.utils.hooks import collect_data_files

from PyInstaller.utils.win32 import versioninfo as vi
import runpy
version = runpy.run_path('release_version.py')['VERSION']
numbers = tuple(map(int, version.split('.'))) + (0,)
fields = {'ProductName':'TimeTrace', 'FileDescription':'TimeTrace Desktop',
          'OriginalFilename':'TimeTrace-Desktop.exe','ProductVersion':version,'FileVersion':version}
win_version = vi.VSVersionInfo(
    ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers, flags=0, OS=0x40004, fileType=1),
    kids=[vi.StringFileInfo([vi.StringTable('080404b0', [vi.StringStruct(k,v) for k,v in fields.items()])]),
          vi.VarFileInfo([vi.VarStruct('Translation',[2052,1200])])])
block_cipher = None

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[('web', 'web'), ('icon.ico', '.')] + collect_data_files('webview', subdir='js'),
    hiddenimports=[
        'pystray._win32',            # 托盘 Windows 后端
        'PIL._tkinter_finder',
        'comtypes',
        'pycaw',
        'webview.platforms.winforms',
        'webview.platforms.edgechromium',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter'],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='TimeTrace-Desktop',
    version=win_version,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    runtime_tmpdir=None,
    console=False,                   # 无控制台（托盘程序）
    icon='icon.ico',
)
