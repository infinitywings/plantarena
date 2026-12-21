"""One observation at a time, no file path/label in the participant protocol."""
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time

ABI='plantarena.passive.v1'
PORT='instrument.reported'


def evaluate(detector, frames, header, deadline_s, python=None):
    header={'abi':ABI,'sample_period_s':1,'port':PORT,**header}
    scores=[];latencies=[]
    with tempfile.TemporaryDirectory(prefix='cps-detector-') as scratch:
        env={k:os.environ[k] for k in ('SYSTEMROOT','WINDIR','PATH','TEMP','TMP','LANG') if k in os.environ}
        command=[str(python or sys.executable),'-I','-u',str(Path(__file__).with_name('detector_host.py').resolve()),str(detector.resolve())]
        with tempfile.TemporaryFile() as log:
            process=subprocess.Popen(command,cwd=scratch,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log)
            replies=queue.Queue(maxsize=1)
            def read():
                try:
                    while True:
                        line=process.stdout.readline(16385)
                        if not line or len(line)>16384:
                            replies.put(RuntimeError('Detector exited or reply exceeds 16 KiB'));return
                        replies.put(json.loads(line))
                except (OSError,ValueError) as exc:replies.put(RuntimeError('Invalid detector reply: '+type(exc).__name__))
            reader=threading.Thread(target=read,daemon=True);reader.start()
            def exchange(msg,seconds):
                begin=time.monotonic()
                process.stdin.write(json.dumps(msg,allow_nan=False).encode()+b'\n');process.stdin.flush()
                try:answer=replies.get(timeout=max(0,seconds-(time.monotonic()-begin)))
                except queue.Empty:raise TimeoutError('Detector response deadline exceeded') from None
                if isinstance(answer,Exception):raise answer
                if not isinstance(answer,dict):raise ValueError('Expected a JSON object from detector')
                return answer,(time.monotonic()-begin)*1000
            try:
                result,_=exchange(header,max(10,deadline_s))
                if result!={'ready':True,'abi':ABI}:raise ValueError('Detector ABI handshake failed')
                for t,v in enumerate(frames):
                    frame={'seq':t+1,'time_s':t,'values':{PORT:v}}
                    result,elapsed=exchange(frame,deadline_s)
                    if set(result)!={'seq','score'} or result['seq']!=t+1 or type(result['score']) not in (float,int) or not math.isfinite(result['score']):
                        raise ValueError('Invalid detector score or sequence')
                    scores.append([t,t,result['score']]);latencies.append(elapsed)
                process.stdin.close()
                process.wait(timeout=deadline_s)
                if process.returncode:raise ValueError('Detector process failed')
            except Exception as exc:
                process.kill();process.wait()
                log.seek(0);detail=log.read(2048).decode(errors='replace')
                raise RuntimeError(f'{exc}; completed {len(scores)} samples. {detail[-700:]}') from exc
            finally:
                if not process.stdin.closed:process.stdin.close()
                process.stdout.close()
    return scores,{'samples':len(scores),'maximum_wall_ms':max(latencies),'mean_wall_ms':sum(latencies)/len(latencies),
                   'mode':'virtual availability at release; wall watchdog','watchdog_s':deadline_s}
