"""R2-0 probe: is the wsl.exe stdio relay a byte-exact, fast enough path from Windows to a TCP port inside WSL?

Starts a byte-echo server on the distro's loopback, connects through `sim/materialflow/wsl_stdio_relay.py`, sends
`--frames` binary frames of random length (all 256 byte values, including CR, LF, ^Z and NUL), and requires every echo
to be byte-identical. Reports the round-trip wall time. Development probe; writes one summary JSON.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow.wsl_stdio_relay import DEFAULT_DISTRO, WSL_PYTHON, WslRelaySocket  # noqa: E402
from sim.repo_paths import wsl_path  # noqa: E402  checkout relocation 2026-12-08

REPO_WSL = wsl_path(ROOT)
ECHO = r'''
import socket,sys
s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(("127.0.0.1",int(sys.argv[1])));s.listen(1)
print("listening",flush=True)
c,_=s.accept();c.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
while True:
    d=c.recv(65536)
    if not d:break
    c.sendall(d)
'''


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', type=int, default=15299)
    p.add_argument('--frames', type=int, default=2000)
    p.add_argument('--output', required=True)
    a = p.parse_args()
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    server = subprocess.Popen(['wsl.exe', '-d', DEFAULT_DISTRO, '--', WSL_PYTHON, '-c', ECHO, str(a.port)],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    line = server.stdout.readline()
    if b'listening' not in line:
        raise SystemExit(f'echo server failed: {line!r}')
    t0 = time.perf_counter()
    relay = WslRelaySocket(a.port, REPO_WSL)
    connect_s = time.perf_counter() - t0
    rng = random.Random(20261110)
    rtts, mismatches, digest = [], 0, hashlib.sha256()
    special = bytes([0, 10, 13, 26, 255])
    for i in range(a.frames):
        n = rng.randint(8, 260)
        frame = bytes(rng.randrange(256) for _ in range(n))
        if i % 7 == 0:
            frame = special + frame
        t = time.perf_counter()
        relay.sendall(frame)
        got = b''
        while len(got) < len(frame):
            chunk = relay.recv(len(frame) - len(got))
            if not chunk:
                break
            got += chunk
        rtts.append((time.perf_counter() - t) * 1e3)
        mismatches += got != frame
        digest.update(got)
    relay.close()
    server.wait(timeout=10)
    rtts.sort()
    summary = {
        'probe': 'wsl_stdio_relay', 'distro': DEFAULT_DISTRO, 'frames': a.frames, 'mismatches': mismatches,
        'echo_sha256': digest.hexdigest(), 'connect_s': round(connect_s, 3),
        'rtt_ms': {'median': round(statistics.median(rtts), 3), 'p99': round(rtts[int(.99 * len(rtts)) - 1], 3),
                   'max': round(rtts[-1], 3), 'mean': round(statistics.fmean(rtts), 3)},
        'passed': mismatches == 0,
    }
    out.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
