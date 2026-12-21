"""Make an English time-lapse exclusively from recorded S1 native viewport frames."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

def stamp(x):
    cs=round(x*100)
    return f'0:{cs//6000:02}:{cs//100%60:02}.{cs%100:02}'

def render(attempt,folder,encoder):
    folder.mkdir(parents=True,exist_ok=False)
    load=lambda name:json.loads((attempt/name).read_bytes())
    frames=load('native_recording.json')['frames']
    result=load('result.json')
    status=result['planned_stop']
    log=load('native_line/result.json')['controller_log']
    removals=load('boundary_removals.json')
    events=load('inspection_history.json')['A000']['events']
    a=next(q['tick']/600 for q in events if q.get('event')=='proof_verdict')
    b=result['inspection_records']['B000']['qualified_since_tick']/600
    assert result['inspection_records']['A000']['verdict']=='REJECT'
    assert removals['A000']['route']=='REJECT' and removals['B000']['route']=='GOOD'
    assert status['restart']['restored']['redrive']['mismatches']==0
    bkg,btr,_=result['contents']['items']['B000']
    grade=btr/bkg/2e-6
    assert grade<.57
    subs=['''[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 852
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Data,Segoe UI,24,&H00FFFFFF,&HFFFFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text''']
    # The final recorded viewport precedes RUN by 0.05 s. Use the actual
    # end-of-run still for final readback and identify its provenance.
    n=len(frames)
    def caption(i,j,x,y,text,size=26,color='FFFFFF',bold=0):
        subs.append(f'Dialogue: 1,{stamp(i/10)},{stamp(j/10)},Data,,0,0,0,,'+
            (r'{\pos(%d,%d)\fs%d\b%d\1c&H%s&}'%(x,y,size,bold,color))+text)
    for i,f in enumerate(frames):
        path=attempt/f['file']
        if hashlib.sha256(path.read_bytes()).hexdigest()!=f['sha256'] or f['render_extra_physics_steps']:
            raise ValueError('Invalid native recording')
        c=f['control']
        t=f['sim_s']
        native=c['wet_native_s']
        if f['file']!=f'native_frames/{i:06d}.png' or abs(t-2*i-.1)>1e-5:
            raise ValueError('Unexpected frame sequence')
        phases=[[e['to'] for e in log if e.get('line')==line and 'to' in e and e['time_s']<=native+1e-6][-1] for line in (1,2)]
        state='RUN' if f['tick']<status['stop_issued'] else 'STOPPING' if f['tick']<status['stopped_at'] else 'STOPPED'
        if t<85: title='First batch at the fillers. Both wet lines are already cleaning.'
        elif t<165: title='The capper applies a weak closure to A000 only. Both packages pass weighing.' if t>=126 else 'The capper applies a weak closure to A000 only.'
        elif t<a:title='The robot presents A000 to the closure test fixture.'
        elif t<305:title='The lid separates under load. The robot routes A000 to REJECT.'
        elif t<b:title='B000 enters inspection with a nominal closure.'
        elif t<470:title='B000 passes the closure check. The stop request follows at 400 s.'
        elif t<570:title='Collection continues while the wet lines finish their cleaning cycles.'
        elif t<635:title='Line A waits for line B. Both original containers remain accounted for.'
        elif t<668:title='B000 leaves via GOOD. Its stock share is below the recipe limit.'
        else:title='Both lines are held. The PLC restarts with the process clock paused.'
        caption(i,i+1,28,733,'PLANTARENA     /     S1     +     NATIVE CAPTURE     /     20×',19,'D9D5A5',1)
        caption(i,i+1,665,733,f'{t:05.1f} s     {state}     /     A   {phases[0].replace("_"," ").upper()}     /     B   {phases[1].replace("_"," ").upper()}',19,'D9D5A5',1)
        caption(i,i+1,28,767,title,27,'FFFFFF',1)
        caption(i,i+1,28,808,'OpenModelica    /    OpenPLC    /    Isaac Sim    /    ROS2                   Coupled time shown. Each frame spans 2 simulated seconds.',19,'D9C6B5')
    caption(n,n+40,28,733,'END-OF-RUN STILL    /    679.2 s    /    BOTH LINES CHARGING THE NEXT BATCH',19,'D9D5A5',1)
    caption(n,n+40,28,767,f'A000 rejected. B000 passed closure but measured {grade:.2%} stock against a 57% minimum.',26,'FFFFFF',1)
    caption(n,n+40,28,808,'The PLC replayed 69,433 transactions with zero differences. This commissioning run does not certify production quality.',20,'D9C6B5')
    (folder/'captions.ass').write_text('\n'.join(subs)+'\n',encoding='utf-8-sig')
    movie='S1_native.mp4'
    subprocess.run([str(encoder),'-n','-loglevel','error','-framerate','10','-i',str(attempt/'native_frames/%06d.png'),
        '-loop','1','-framerate','10','-t','4','-i',str(attempt/'packaging.png'),'-filter_complex',
        '[0:v]format=yuv420p[a];[1:v]format=yuv420p[b];[a][b]concat=n=2:v=1:a=0,pad=1280:852:0:0:color=0x0c2034,ass=captions.ass,fps=20[out]',
        '-map','[out]','-c:v','libx264','-preset','fast','-crf','17','-pix_fmt','yuv420p','-movflags','+faststart',movie],
        cwd=folder,check=True)
    for time,nm in [(11.9,'inspection'),(33.6,'stop'),(36,'final')]:
        subprocess.run([str(encoder),'-n','-loglevel','error','-ss',str(time),'-i',movie,'-frames:v','1',nm+'.png'],cwd=folder,check=True)
    subprocess.run([str(encoder),'-loglevel','error','-xerror','-i',movie,'-f','null','-'],cwd=folder,check=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('attempt',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--encoder',type=Path,default=Path('outputs/media_tools/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe'))
    a=parser.parse_args()
    render(a.attempt.resolve(),a.output.resolve(),a.encoder.resolve())
