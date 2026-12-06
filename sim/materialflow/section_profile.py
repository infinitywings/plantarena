"""Opt-in section timers for the native robot cycle's frame loop (M1e-a revision 15d, --profile-sections).

Declared in docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md, "Fifth continuation". `lap(name)` charges the wall time
since the previous lap to `name`; the driver calls it after each part of the frame loop. Garbage collections are timed
per generation through gc.callbacks. Nothing here reads or writes simulation state. Without the flag the driver uses
`no_lap` and never constructs a SectionProfile.
"""
import gc
import json
import time
from pathlib import Path


def no_lap(name):
    return None


class SectionProfile:
    def __init__(self, path, flush_frames=1200):
        self.path = Path(path); self.flush_frames = flush_frames
        self.total = {}; self.count = {}; self.order = []
        self.frames = 0; self.window = []; self._window_start = None; self._window_frames = 0
        self.gc_s = {0: 0., 1: 0., 2: 0.}; self.gc_n = {0: 0, 1: 0, 2: 0}; self._gc_t = None
        self.extra = {}
        self.t = time.perf_counter(); self.started = self.t
        gc.callbacks.append(self._gc)

    def _gc(self, phase, info):
        if phase == 'start':
            self._gc_t = time.perf_counter()
        elif self._gc_t is not None:
            g = info.get('generation', 2); self.gc_s[g] += time.perf_counter() - self._gc_t; self.gc_n[g] += 1
            self._gc_t = None

    def lap(self, name):
        now = time.perf_counter()
        if name not in self.total:
            self.total[name] = 0.; self.count[name] = 0; self.order.append(name)
        self.total[name] += now - self.t; self.count[name] += 1; self.t = now

    def frame(self, frame, sim_s):
        """Called once per frame after its first lap; every flush_frames frames it records a window and rewrites the file."""
        self.frames += 1
        if self._window_start is None:
            self._window_start = (time.perf_counter(), frame, sim_s, dict(self.total), dict(self.gc_s))
        if self.frames % self.flush_frames == 0:
            t0, f0, s0, tot0, gc0 = self._window_start; now = time.perf_counter(); n = frame - f0
            self.window.append({'frame': frame, 'sim_s': sim_s, 'frames': n, 'ms_per_frame': (now - t0) * 1e3 / n if n else None,
                'section_ms_per_frame': {k: (self.total[k] - tot0.get(k, 0.)) * 1e3 / n for k in self.order} if n else {},
                'gc_ms_per_frame': {str(g): (self.gc_s[g] - gc0[g]) * 1e3 / n for g in self.gc_s} if n else {}})
            self._window_start = (now, frame, sim_s, dict(self.total), dict(self.gc_s))
            self.write()

    def write(self, final=False):
        wall = time.perf_counter() - self.started; n = max(self.frames, 1)
        data = {'scope': 'M1e-a revision 15d opt-in section timers; wall time only, no simulation value',
                'final': final, 'frames': self.frames, 'wall_s_since_loop_start': wall, 'ms_per_frame': wall * 1e3 / n,
                'sections': {k: {'total_s': self.total[k], 'laps': self.count[k], 'ms_per_frame': self.total[k] * 1e3 / n,
                                 'ms_per_lap': self.total[k] * 1e3 / self.count[k]} for k in self.order},
                'gc': {str(g): {'collections': self.gc_n[g], 'total_s': self.gc_s[g], 'ms_per_frame': self.gc_s[g] * 1e3 / n} for g in self.gc_s},
                'windows': self.window, **self.extra}
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, indent=1, allow_nan=False), encoding='utf-8'); tmp.replace(self.path)

    def close(self):
        if self._gc in gc.callbacks:
            gc.callbacks.remove(self._gc)
        self.write(final=True)


def render_benchmark(app, updates=600):
    """After every output is written and closed: app.update() timings with the active viewport's updates on and off.
    The timeline is paused, so physics is not stepped. Returns the per-update means in ms."""
    from omni.kit.viewport.utility import get_active_viewport
    view = get_active_viewport(); out = {'updates_per_case': updates, 'viewport': view is not None}
    if view is None:
        return out
    before = view.updates_enabled
    for label, enabled in (('viewport_updates_enabled', True), ('viewport_updates_disabled', False), ('viewport_updates_enabled_again', True)):
        view.updates_enabled = enabled
        for _ in range(30): app.update()
        t = time.perf_counter()
        for _ in range(updates): app.update()
        out[label + '_ms_per_update'] = (time.perf_counter() - t) * 1e3 / updates
    view.updates_enabled = before
    return out
