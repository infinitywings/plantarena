"""Encode the Isaac captures with an English instrument panel from replay.json."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

def stamp(s):
    cs=round(100*s)
    return f'0:{cs//6000:02d}:{cs//100%60:02d}.{cs%100:02d}'

def main(folder,ffmpeg,output):
    if folder!=output:
        output.mkdir(parents=True,exist_ok=False)
    data=json.loads((folder/'replay.json').read_text())
    frames=data['frames']
    if len(frames)!=319:
        raise ValueError('Use a complete movie render')
    fps=12
    lines=['''[Script Info]
ScriptType: v4.00+
PlayResX: 1600
PlayResY: 1020
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Normal,Segoe UI,28,&H00FFFFFF,&HFFFFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text''']
    for i,r in enumerate(frames):
        if r['index']!=i or hashlib.sha256((folder/r['file']).read_bytes()).hexdigest()!=r['sha256']:
            raise ValueError('Altered or missing capture')
        begin=stamp(i/fps)
        end=stamp((i+1)/fps)
        def draw(text,layer=1):
            lines.append(f'Dialogue: {layer},{begin},{end},Normal,,0,0,0,,{text}')
        def color(rgb):
            return rgb[4:6]+rgb[2:4]+rgb[:2]
        def label(x,y,value,size=28,ink='F7FCFF',bold=False):
            draw(r'{\pos(%d,%d)\fs%d\b%d\1c&H%s&}'%(x,y,size,int(bold),color(ink))+value)
        def bar(x,y,w,h,ink='09192B',alpha='00'):
            draw(r'{\pos(%d,%d)\1c&H%s&\1a&H%s&\p1}m 0 0 l %d 0 %d %d 0 %d{\p0}'%
                 (x,y,color(ink),alpha,w,w,h,h),0)
        cam=r['camera']; t=r['native_s']; u=r['packaging_s']
        teal='37E5C1'; amber='FFB847'; faint='B7C8DB'
        if cam=='process':
            title='Batch preparation'
            if t<400:
                details=('Water and concentrate enter','two separate mixing trains.')
            elif t<680:
                details=('Each mix feeds a reactor','on the next level down.')
            elif t<1460:
                details=('Shared hot water heats','the two reactor jackets.')
            elif t<2260:
                details=('Cold water removes heat.','The recipes run out of phase.')
            else:
                details=('Product flows through buffers','to the two receiving tanks.')
            speed='240×'; step=1
        elif cam=='plant':
            title='Packaging joins'
            details=('Empty containers approach','the two filling heads.')
            speed='7.2×'; step=2
        else:
            title='Dual filling'
            details=('Each nozzle feeds the','container directly below it.') if u<75.5 else ('Flow stops. The filled','containers move on.')
            speed='4.8×'; step=3
        bar(26,26,379,190,'09192B','14')
        bar(26,26,5,190,teal)
        label(49,43,f'PLANTARENA   /   S1     0{step}  OF  03',20,teal,True)
        label(49,76,title,38,bold=True)
        for j,txt in enumerate(details):
            label(49,133+j*30,txt,25,'E9F1FA')
        if cam=='process':
            for x,y,w,txt,ink in [(1230,85,295,'Water + concentrate',faint),
                     (58,292,330,'Hot + cold utilities',faint),(1208,297,302,'Mixing vessels',faint),
                     (54,519,273,'Receiving tanks',faint)]:
                bar(x,y,w,44,'11273C','18')
                label(x+15,y+5,txt,25,ink,True)
            for x,y,w in [(1156,107,74),(389,315,82),(1046,318,162),(327,541,112)]:
                bar(x,y,w,2,'D3E6EE')
        bar(0,900,1600,120)
        bar(0,900,int(1600*(i+1)/len(frames)),4,teal)
        label(36,921,'ISAAC SIM   /   TRACE REPLAY',20,faint,True)
        label(36,956,f'{t:,.1f} s     {speed}',32,bold=True)
        for lane,x,ink in [('A',405,teal),('B',985,amber)]:
            a=r[lane]
            bar(x,929,4,64,ink)
            if cam=='process':
                line=f"LINE {lane}    /    {a['phase'].upper()}"
                value=f"{a['reactor_c']:.1f} °C reactor     {a['receiver_kg']:.2f} kg in tank"
            elif cam=='plant':
                line=f"LINE {lane}    /    CONTAINER {lane}000"
                value=f"{a['receiver_kg']:.2f} kg in receiving tank"
            else:
                line=f"LINE {lane}    /    CONTAINER {lane}000"
                value=f"{a['received_kg']:.3f} kg filled      {max(0.,a['flow_kg_s'])*1000:.1f} g/s"
            label(x+22,921,line,22,ink,True)
            label(x+22,957,value,29,bold=True)
    (output/'instruments.ass').write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')
    cmd=[str(ffmpeg),'-loglevel','error','-n','-framerate',str(fps),'-i',str(folder/'%04d.png'),
         '-vf','pad=1600:1020:0:0:color=0x09192B,ass=instruments.ass,fps=24,tpad=stop_mode=clone:stop_duration=1.5',
         '-c:v','libx264','-crf','16','-preset','fast','-pix_fmt','yuv420p','-movflags','+faststart','wet_line.mp4']
    subprocess.run(cmd,cwd=output,check=True)
    subprocess.run([str(ffmpeg),'-loglevel','error','-xerror','-i','wet_line.mp4','-f','null','-'],cwd=output,check=True)
    for idx,name in [(17,'mixing'),(64,'heating'),(200,'overview'),(268,'filling')]:
        subprocess.run([str(ffmpeg),'-loglevel','error','-n','-ss',str(idx/fps),'-i','wet_line.mp4',
                        '-frames:v','1',name+'.png'],cwd=output,check=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('folder',type=Path)
    ap.add_argument('--output',type=Path)
    ap.add_argument('--ffmpeg',type=Path,default=Path('outputs/media_tools/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe'))
    cfg=ap.parse_args()
    main(cfg.folder.resolve(),cfg.ffmpeg.resolve(),(cfg.output or cfg.folder).resolve())
