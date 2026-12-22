"""Register the on-demand worker for this install, then publish its MiniC entry."""
from pathlib import Path
import os,sys,subprocess,json,zlib,time
root=Path(__file__).resolve().parent
data=root.parent
jobs=root/'jobs'
loader=data/'plugins'/'pixelm8tic.c'
jobs.mkdir(exist_ok=True)
(root/'results').mkdir(exist_ok=True)
tag=f'Pixelm8tic-{zlib.crc32(os.fsencode(root)):08x}'
python=Path(sys.executable)
remove='--remove' in sys.argv

def watch():
    import ctypes
    # Only one lightweight watcher for this user and installation.
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.restype=ctypes.c_void_p
    mutex=kernel.CreateMutexW(None,False,'Local\\'+tag)
    if not mutex or ctypes.get_last_error()==183:
        return
    while (root/'watch.enabled').exists():
        if (jobs/'wake').exists():
            subprocess.run([python,'-X','utf8',root/'helper.py','--on-demand'],cwd=root)
        time.sleep(.5)

def register():
    if sys.platform.startswith('linux'):
        subprocess.run([python,root/'Autostart','remove' if remove else 'install'],check=True)
    elif sys.platform=='win32':
        import winreg
        key=r'Software\Microsoft\Windows\CurrentVersion\Run'
        args=[str(python.with_name('pythonw.exe')),str(root/'register.py'),'--watch']
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,key) as startup:
            if remove:
                (root/'watch.enabled').unlink(missing_ok=True)
                try:winreg.DeleteValue(startup,tag)
                except FileNotFoundError:pass
            else:
                (root/'watch.enabled').touch()
                winreg.SetValueEx(startup,tag,0,winreg.REG_SZ,subprocess.list2cmdline(args))
                subprocess.Popen(args,cwd=root,close_fds=True,creationflags=subprocess.CREATE_NO_WINDOW)
    elif sys.platform=='darwin':
        import plistlib
        agent=Path.home()/'Library/LaunchAgents'/(tag+'.plist')
        agent.parent.mkdir(exist_ok=True,parents=True)
        scope=f'gui/{os.getuid()}'
        if agent.exists():
            subprocess.run(['launchctl','bootout',scope,str(agent)],check=False)
            agent.unlink()
        if not remove:
            agent.write_bytes(plistlib.dumps(dict(Label=tag,ProgramArguments=[str(python),str(root/'helper.py'),'--on-demand'],WatchPaths=[str(jobs)])))
            subprocess.run(['launchctl','bootstrap',scope,str(agent)],check=True)

if '--watch' in sys.argv:
    watch()
    sys.exit()
if remove:
    register()
    if loader.exists() and not os.access(loader.parent,os.W_OK):
        print("Remove the system plugin entry with administrator permission:",loader)
    elif loader.exists() and root.as_posix() in loader.read_text(encoding='utf8'):
        loader.unlink()
    sys.exit()

import numpy, PIL, scipy.spatial, scipy.ndimage, helper, density
code=(root/'pixelm8tic.c').read_text(encoding='utf8')
for key in ['ready','wake']:
    code=code.replace('@'+key.upper()+'@',(jobs/key).as_posix().replace('"','\\"'))
if '--system' not in sys.argv and loader.exists() and not (root/'install.json').exists():
    (root/'previous-loader.txt').write_bytes(loader.read_bytes())
register()
if '--system' not in sys.argv:
    tmp=loader.with_suffix('.tmp')
    tmp.write_text(code,encoding='utf8')
    tmp.replace(loader)
(root/'install.json').write_text(json.dumps(dict(python=sys.version.split()[0],worker=tag)))
print(sys.version.split()[0])
