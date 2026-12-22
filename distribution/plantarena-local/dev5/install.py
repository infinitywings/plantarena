"""Install the adjacent wheel on Windows using the exact CPython running this file.

Invoke with an absolute Python 3.12 executable path. This installer only reads
the adjacent release and the local uv cache. It never searches for Python by version.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import platform
import shutil
import struct
import subprocess
import sys


def check(ok,reason):
    if not ok:
        raise ValueError(reason)


def run(directory):
    home=Path(__file__).resolve().parent
    python=Path(sys.executable).resolve(strict=True)
    check(os.name=='nt' and sys.implementation.name=='cpython' and sys.version_info[:2]==(3,12) and
          struct.calcsize('P')==8 and platform.machine().upper() in {'AMD64','X86_64'},
          'Use an absolute path to Windows x64 CPython 3.12.')
    check(sys.prefix==sys.base_prefix,'Select a base Python 3.12 executable outside any existing environment.')
    probe='import os,sys,json,struct; print(json.dumps([sys.version.split()[0], struct.calcsize("P")*8,sys._base_executable]))'

    def identify(path):
        result=subprocess.run([str(path),'-I','-B','-c',probe],check=True,capture_output=True,text=True,timeout=30)
        version,bits,base=json.loads(result.stdout)
        check(version==platform.python_version() and bits==64 and python.samefile(base),
              'The new environment did not use the selected Python.')
        return version

    version=identify(python)
    uv=shutil.which('uv')
    check(uv,'Install uv and populate its locked dependencies before offline installation.')
    dest=directory.resolve()
    check(not dest.exists() and not directory.is_symlink() and dest.parent.is_dir(),
          'Choose a new environment directory with an existing parent.')
    wheel=home/'plantarena_local-0.1.0.dev5-py3-none-any.whl'
    lock=home/'requirements-win-py312.lock'
    checks=(home/'SHA256SUMS').read_text(encoding='ascii').splitlines()
    expected={wheel.name,lock.name,'install.py','sources.json','README.md','LEGACY.md'}
    checked=set()
    for row in checks:
        h,name=row.split('  ',1)
        check(name in expected and name not in checked and (home/name).resolve().parent==home and
              hashlib.sha256((home/name).read_bytes()).hexdigest()==h,'Missing or changed release member '+name)
        checked.add(name)
    check(checked==expected,'Incomplete SHA256SUMS')
    py=dest/'Scripts/python.exe'
    env={**os.environ,'UV_OFFLINE':'1','UV_PYTHON_DOWNLOADS':'never'}
    cmds=[[uv,'venv','--offline','--no-project','--no-config','--python',str(python),str(dest)],
          [uv,'pip','install','--offline','--no-config','--python',str(py),'--link-mode','copy','--only-binary',
           ':all:','-c',lock.name,wheel.name],
          [uv,'pip','check','--offline','--no-config','--python',str(py)]]
    for i,cmd in enumerate(cmds):
        # uv can tokenize spaces in a wheel's absolute path as a requirement list.
        # Resolve wheel and lock relative to the verified extraction directory.
        subprocess.run(cmd,cwd=home,env=env,check=True,stdout=sys.stderr,timeout=240)
        if i==0:
            identify(py)
    return dict(installed='0.1.0.dev5',selected_python=str(python),python=version,python_bits=64,
                environment_python=str(py),commands=cmds,release_members=len(checked),
                wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest())


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--venv',type=Path,default=Path('.venv'))
    try:
        print(json.dumps(run(parser.parse_args().venv),indent=2))
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        parser.exit(2,f'Installation failed. {exc}\n')
