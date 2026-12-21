"""Optional NVIDIA engine (Python, torch and CUDA) shared by Vocal Only and captions.

Its folder keeps the name of the feature it was first downloaded for, so computers
that already have it do not download several gigabytes again.
"""
import json,os,shutil,tempfile,time
from pathlib import Path
from .vocal_component import download,unzip,monitored,check_cancel,PYTHON_URL,PYTHON_SHA,PIP_URL,PIP_SHA

VERSION=2
FOLDER='ai-enhance-v1'

def component_root():
    from .config import DATA_DIR
    return DATA_DIR/'components'/FOLDER

def ready(root=None):
    root=Path(root or component_root())
    try:
        record=json.loads((root/'ready.json').read_text())
        return record.get('version') in (1,2) and record.get('acceleration')=='CUDA' and (root/'python.exe').is_file()
    except (OSError,ValueError,AttributeError):return False

def supported():
    """An NVIDIA graphics card is present."""
    if os.name!='nt':return False
    import ctypes
    from ctypes import wintypes
    class Display(ctypes.Structure):
        _fields_=[('cb',wintypes.DWORD),('name',wintypes.WCHAR*32),('description',wintypes.WCHAR*128),('flags',wintypes.DWORD),('identity',wintypes.WCHAR*128),('key',wintypes.WCHAR*128)]
    for n in range(32):
        display=Display();display.cb=ctypes.sizeof(display)
        if not ctypes.windll.user32.EnumDisplayDevicesW(None,n,ctypes.byref(display),0):break
        if 'NVIDIA' in display.description.upper() and display.flags&1:return True
    return False

def install(progress,cancel,root=None):
    root=Path(root or component_root()).resolve()
    if ready(root):return root
    if os.name!='nt':raise RuntimeError('This optional engine currently supports Windows.')
    root.parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(root.parent).free<12*1024**3:raise RuntimeError('Free at least 12 GB to set up the graphics engine.')
    with tempfile.TemporaryDirectory(prefix='engine-install-',dir=root.parent) as directory:
        directory=Path(directory);stage=directory/'runtime';stage.mkdir()
        archive=directory/'python.zip';download(PYTHON_URL,archive,PYTHON_SHA,progress,cancel,'Downloading optional Python runtime',0,10);unzip(archive,stage)
        (stage/'python311._pth').write_text('python311.zip\n.\nLib/site-packages\nimport site\n')
        wheel=directory/'pip.whl';download(PIP_URL,wheel,PIP_SHA,progress,cancel,'Preparing installer',10,12)
        packages=stage/'Lib/site-packages';packages.mkdir(parents=True);unzip(wheel,packages)
        python=str(stage/'python.exe')
        pip=[python,'-m','pip','--isolated','--disable-pip-version-check','install','--no-input','--no-cache-dir','--no-warn-script-location','--only-binary=:all:']
        monitored(pip+['setuptools==75.6.0','sympy==1.13.1','mpmath==1.3.0','numpy==1.26.4'],directory/'base-install.log',progress,cancel,'Installing optional runtime',15)
        monitored(pip+['torch==2.4.1','--index-url','https://download.pytorch.org/whl/cu121'],directory/'install.log',progress,cancel,'Installing the NVIDIA graphics engine',25,timeout=3600)
        monitored([python,'-c','import torch; assert torch.cuda.is_available(), "CUDA unavailable: update the NVIDIA driver"; print(torch.cuda.get_device_name(0))'],directory/'check.log',progress,cancel,'Checking the graphics engine',98)
        check_cancel(cancel);(stage/'ready.json').write_text(json.dumps({'version':VERSION,'acceleration':'CUDA'}))
        if root.exists():root.rename(root.with_name(root.name+'-incomplete-'+str(time.time_ns())))
        stage.rename(root)
    progress((100,'Graphics engine ready'));return root
