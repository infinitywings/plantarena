"""Verify saved native recording bytes, timestamps and physics-step deltas.

This is recording provenance/clock consistency, not visual physics validation.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import zlib
from setup.run_result import RunRefused,refused,load_run_result,finish  # M1e-a process change B


def png_size(data):
    if data[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('Invalid PNG signature')
    offset=8;size=None;idat=False
    while offset<len(data):
        if offset+12>len(data):raise ValueError('Truncated PNG chunk header')
        length=struct.unpack('>I',data[offset:offset+4])[0];end=offset+12+length
        if end>len(data):raise ValueError('Truncated PNG chunk')
        kind=data[offset+4:offset+8];payload=data[offset+8:end-4];crc=struct.unpack('>I',data[end-4:end])[0]
        if zlib.crc32(kind+payload)&0xffffffff!=crc:raise ValueError('PNG CRC mismatch')
        if size is None:
            if kind!=b'IHDR' or length!=13:raise ValueError('PNG IHDR missing')
            size=struct.unpack('>II',payload[:8])
        idat |= kind==b'IDAT'
        if kind==b'IEND':
            if length or end!=len(data) or not idat or min(size)<=0:raise ValueError('Invalid PNG completion')
            return size
        offset=end
    raise ValueError('PNG IEND missing')


def audit(folder):
    folder=Path(folder).resolve();load=lambda n:json.loads((folder/n).read_text())
    m=load('manifest.json');recording=load('native_recording.json');result,partial=load_run_result(folder)
    # M1e-a process change B: in a partial run final_sim_s is the fault time, the end of the judged span
    frames=recording['frames'];dt=m['plan']['physics_dt_s'];macro=m['plan']['control_period_s']
    checks={'actual_capture_requested':m['native_recording']['actual_viewport'] is True and m['native_recording']['period_s']>0,
            'nonempty_complete_requested_window':bool(frames),'all_native_frame_bytes_match':True,
            'all_PNG_files_complete':True,'one_camera_resolution':True,'canonical_frame_times':True,
            'physics_step_deltas_match_simulation':True,'declared_render_only':recording['physics_clock_modified'] is False,
            'explicit_recording_scope':recording['recording_alone_qualifies_testbed'] is False}
    checks['manifest_capture_window_matches']=all(m['native_recording'][k]==recording[k] for k in ('period_s','after_s','before_s'))
    previous=None;offset=None;resolution=None;seen=set();period=recording['period_s']
    for i,row in enumerate(frames):
        path=(folder/row['file']).resolve()
        if not path.is_relative_to(folder/'native_frames') or path in seen:raise ValueError('Invalid/duplicate native frame path')
        seen.add(path);data=path.read_bytes();checks['all_native_frame_bytes_match'] &= hashlib.sha256(data).hexdigest()==row['sha256']
        try:size=png_size(data);valid=True
        except ValueError:valid=False
        checks['all_PNG_files_complete'] &= valid
        if valid:
            resolution=resolution or size;checks['one_camera_resolution'] &= size==resolution
        sim=row['sim_s'];tick=row['tick'];step=row['physics_step'];sample=round(sim/dt)
        checks['canonical_frame_times'] &= math.isfinite(sim) and tick==round(sim*600) and sim>=recording['after_s']-1e-7 and sim<=result['final_sim_s']+1e-7 and (recording['before_s'] is None or sim<=recording['before_s']+1e-7)
        checks['declared_render_only'] &= row['render_extra_physics_steps']==0
        offset=step-sample if offset is None else offset;checks['physics_step_deltas_match_simulation'] &= step-sample==offset
        if previous:
            delta=sim-previous['sim_s'];checks['canonical_frame_times'] &= period-1e-7<=delta<=period+macro+1e-7 and tick>previous['tick'] and step>previous['physics_step']
        else:checks['nonempty_complete_requested_window'] &= recording['after_s']-1e-7<=sim<=recording['after_s']+macro+1e-7
        previous=row
    end=min(result['final_sim_s'],recording['before_s']) if recording['before_s'] is not None else result['final_sim_s']
    if frames:checks['nonempty_complete_requested_window'] &= end-frames[-1]['sim_s']<period+macro+1e-7
    checks['no_unindexed_native_frames']=seen=={p.resolve() for p in (folder/'native_frames').glob('*.png')}
    checks={k:bool(v) for k,v in checks.items()}
    return finish({'passed':all(checks.values()),'checks':checks,'frame_count':len(frames),'resolution_px':resolution,
            'first_sim_s':frames[0]['sim_s'] if frames else None,'last_sim_s':frames[-1]['sim_s'] if frames else None,
            'simulation_seconds_per_video_frame':period,'physics_step_offset':offset,
            'scope':'Native recording byte/clock consistency only; no production, physics or whole-testbed qualification.',
            'whole_testbed_qualified':False,'auditor_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},partial)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);parser.add_argument('--output',type=Path,required=True);a=parser.parse_args()
    try:r=audit(a.folder)
    except RunRefused as exc:r=refused(exc)
    except Exception as exc:r={'passed':False,'error':repr(exc),'whole_testbed_qualified':False}
    a.output.write_text(json.dumps(r,indent=2,allow_nan=False),encoding='utf-8');print(json.dumps(r,indent=2));raise SystemExit(0 if r['passed'] else 1)


if __name__=='__main__':main()
