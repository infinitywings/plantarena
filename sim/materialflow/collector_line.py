"""S1 V3 wet owner. The dry owner holds the only simulator PLC process."""
import asyncio
import json
import os
import sys
import traceback

from sim.materialflow.collector_worker import InstrumentLink, outputs, require
from sim.materialflow.collector_worker_v2 import image
from sim.materialflow.native_line_worker import NativeLine
from sim.materialflow.plc_restart import wet_drive


class ProductionLink(InstrumentLink):
    def __init__(self, link, line):
        super().__init__(link, line)
        self.sequence = link.sequence

    def exchange(self, tick, cfg, seen):
        self.sequence = self.sequence % 65535 + 1
        regs = image(self.sequence, tick, cfg, seen, self.line.signals)
        qw, ql = wet_drive(self.link, regs, self.sequence)
        cmd = outputs(qw)
        require(qw[0] == self.sequence and ql[0] == tick and cmd['echo'] == regs[14],
                'Collector response has a different time or sequence')
        if self.line.signals is None:
            require(not any(cmd.values()), 'Premature collector action')
        else:
            require(cmd['dose'] in (0, 1) and cmd['permit'] in (0, 1) and
                    not (cmd['dose'] and cmd['permit']), 'Conflicting B commands')
            self.line.last_image = dict(written=regs, qw=qw, ql=ql)
            # Only the witness sees this reconstructed request. NativeLine applies
            # the actual PLC outputs after independent recipe and grant checks.
            self.line.request['B'] = float(cmd['dose'] or (cmd['permit'] and self.line.request['B']))
        return qw, ql, regs


class ProductionLine(NativeLine):
    signals = None

    def wet_scan(self, seen):
        if not isinstance(self.wet, ProductionLink):
            self.wet = ProductionLink(self.wet, self)
        return super().wet_scan(seen)

    async def interval(self, payload):
        require(set(payload) == {'commands', 'signals', 'frame'} and
                type(payload['frame']) is int and payload['frame'] == 12*(1+self.tick-self.join_tick)
                and isinstance(payload['signals'], dict), 'Missing or shifted interval')
        self.last_image = None
        self.signals = payload['signals']
        try:
            await self.step(payload['commands'])
            require(self.last_image is not None, 'Missing PLC transaction')
            return dict(image=self.last_image, grants=self.public_grants)
        finally:
            self.signals = None


async def serve(channel):
    line = None
    seq = 0
    try:
        while True:
            raw = await asyncio.to_thread(sys.stdin.readline)
            if not raw:
                break
            seq += 1
            try:
                request = json.loads(raw)
                require(set(request) == {'sequence', 'operation', 'payload'}
                        and type(request['sequence']) is int and request['sequence'] == seq,
                        'Out of order transaction')
                op, payload = request['operation'], request['payload']
                if op == 'initialize':
                    require(seq == 1 and payload['wet_plc_port'] == 15206 and payload['report_grants']
                            and payload['dose_grant'] and payload['planned_stop'] and 'restore' not in payload,
                            'Requires local S1 controller')
                    line = ProductionLine()
                    result = await line.open(payload)
                elif op == 'step' and line:
                    result = await line.interval(payload)
                elif op in ('plc_disconnect', 'plc_reconnect') and line and not payload:
                    result = line.plc_connection(op == 'plc_reconnect')
                elif op == 'close' and line and not payload:
                    result = None
                    closing, line = line, None
                    await closing.close()
                else:
                    raise ValueError('Unsupported S1 transaction')
                response = dict(sequence=seq, ok=True, result=result, snapshot=(line or closing).read())
            except Exception as exc:
                traceback.print_exc()
                response = dict(sequence=seq, ok=False, error=repr(exc))
            channel.write(json.dumps(response, allow_nan=False) + '\n')
            if not response['ok'] or op == 'close':
                break
    finally:
        if line and hasattr(line, 'owner'):
            await line.close()


if __name__ == '__main__':
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), 'w', buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    asyncio.run(serve(protocol))
