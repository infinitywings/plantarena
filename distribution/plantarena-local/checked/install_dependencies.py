"""Install only the 24 pinned dependencies in a new Windows x64 CPython 3.12 environment."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile


HERE=Path(__file__).resolve().parent
INDEX='78cfe8bfd9322f00091283679b3de7fb819545f5023221d25d6f7cd6a7d83c34'
LOCK='c37ed8660f864a0c6d8ddedb49dfe103c6422300a2ab5994fcef29d0f7772cf5'


def check(ok,why):
    if not ok:
        raise ValueError(why)


def sha(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def norms(name):
    return re.sub('[-_.]+','-',name).lower()


def validate(wheels):
    inventory=HERE/'wheels-win-py312.json'
    lock=HERE/'requirements-win-py312.lock'
    check(sha(inventory)==INDEX and sha(lock)==LOCK,'Changed dependency list')
    pins=json.loads(inventory.read_bytes())
    required={r for r in lock.read_text(encoding='ascii').splitlines() if '==' in r}
    check(len(required)==len(pins)==24 and required=={p['name']+'=='+p['version'] for p in pins},
          'Wheel selection does not match the lock')
    wheelhouse=wheels.resolve(strict=True)
    check(not wheelhouse.drive.startswith('\\\\') and wheelhouse.is_dir(),'Use a local wheel directory')
    req=[]
    for p in pins:
        name=p['url'].rsplit('/',1)[-1]
        file=wheelhouse/name
        check(name.endswith('.whl') and not file.is_symlink() and file.parent==wheelhouse and file.is_file()
              and file.stat().st_size==p['size'] and sha(file)==p['sha256'],'Wrong or missing '+name)
        req.append(file.as_uri()+' --hash=sha256:'+p['sha256'])
    return pins,'\n'.join(req)+'\n'


def install(wheels,dest):
    check(sys.flags.isolated and sys.dont_write_bytecode,'Run the base interpreter with -I -B.')
    check(os.name=='nt' and platform.machine().upper() in ('AMD64','X86_64') and
          sys.version_info[:2]==(3,12) and sys.implementation.name=='cpython' and
          sys.base_prefix==sys.prefix and struct.calcsize('P')==8,'Use base CPython 3.12 x64 on Windows.')
    uv=shutil.which('uv')
    check(uv,'Install a trusted uv executable separately.')
    python=Path(sys.executable).resolve(strict=True)
    check(not dest.exists() and not dest.is_symlink() and dest.parent.is_dir(),'Select a new target with a writable parent.')
    dest=dest.resolve()
    check(not dest.drive.startswith('\\\\') and not dest.is_relative_to(wheels.resolve()) and
          not dest.is_relative_to(HERE),'Keep the environment outside the kit and wheel directory.')
    pins,reqs=validate(wheels)
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='offline-') as tmp:
        scratch=Path(tmp)
        cache=scratch/'empty cache'
        cache.mkdir()
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(
             ('UV_','PIP_','PYTHON','VIRTUAL_ENV','CONDA_'))}
        env.update(UV_OFFLINE='1',UV_CACHE_DIR=str(cache),PIP_NO_INDEX='1',
                   UV_PYTHON_DOWNLOADS='never',TEMP=tmp,TMP=tmp)
        file=scratch/'dependencies.txt'
        file.write_text(reqs,encoding='utf8')
        opts=['--no-config','--offline','--no-cache','--no-python-downloads']
        cli=str(dest/'Scripts/python.exe')
        commands=[[uv,'venv',*opts,'--no-project','--python',str(python),str(dest)],
            [uv,'pip','install',*opts,'--python',cli,'--no-index','--no-deps','--only-binary',':all:',
             '--require-hashes','--link-mode','copy','-r',str(file)],
            [uv,'pip','check',*opts,'--python',cli]]
        check(not any(cache.iterdir()),'Cache precondition')
        for cmd in commands:
            subprocess.run(cmd,cwd=scratch,env=env,check=True,timeout=300,stdout=sys.stderr)
        probe=('import importlib.metadata as m,json,sys,importlib.util as u; '
               'print(json.dumps([sys._base_executable,sys.prefix,sys.path,'
               '[(d.metadata["Name"],d.version) for d in m.distributions()],'
               '[n for n in ("sim","plantarena_local","isaacsim","rclpy","mujoco") if u.find_spec(n)]]))')
        base,actual,paths,apps,found=json.loads(subprocess.check_output(
            [cli,'-I','-B','-c',probe],cwd=scratch,env=env,timeout=30))
        check(python.samefile(base) and dest.samefile(actual) and not found,'Interpreter or import isolation')
        installed={norms(n):v for n,v in apps}
        check(len(apps)==24 and installed=={norms(p['name']):p['version'] for p in pins},'Installed dependencies differ')
        check(not any(cache.iterdir()),'Offline cache populated')
        return dict(status='installed',python=cli,version=platform.python_version(),requested_base=str(python),
                    installed=installed,empty_cache=True,index_sha256=INDEX,lock_sha256=LOCK,offline=True,
                    commands=commands,sys_path=paths,other_app_modules=found)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wheels',type=Path,required=True)
    parser.add_argument('--venv',type=Path,required=True)
    args=parser.parse_args()
    try:
        print(json.dumps(install(args.wheels,args.venv),indent=2))
    except (ValueError,subprocess.SubprocessError,OSError) as exc:
        parser.exit(2,f'Installation failed. {exc}\n')
