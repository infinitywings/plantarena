"""Join all 340 recorded plant01 images at 10x to a locally synthesized English narration.

No interpolation, replacement images, simulated overlays or new plant run.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import wave

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT/'outputs/plantarena_plc_20261221/plant01'
ATTEMPT = STUDY/'short/run01/attempt_1'
READBACK = ROOT/'docs/evidence/plantarena-controller-20261221/plant01/closed01/report.json'
PIN='4792b86d25e1228a2c08c5d7d65ff4f9a33f2e69059f00dff529d3f7739acb32'
SEGMENTS = [
    (0, 'Plant Arena. Two liquid production lines share hot and cold utilities.'),
    (5, 'The two lines fill separate packages. A small cup collected the first liquid from line B, before the conveyor started moving.'),
    (16, 'The robot lifts the first package from line A and lowers it onto the inspection table.'),
    (23, 'The lid separates under load. The robot sends the package to the reject conveyor.'),
    (32, 'The same robot now picks up the first package from line B. Its lid passes the pull test.'),
    (40, 'A planned stop blocks new orders. The robot finishes work already in the cell.'),
    (48, 'Line B reaches the receiving dock. This first package stays in quality hold, pending a separate assay.'),
    (56, 'The cup rail failed its velocity check. This run is for testing only.'),
    (62, 'Finally, both lines go quiet. The controller restarts, and production resumes.')
]


def check(ok,text):
    if not ok:
        raise ValueError(text)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def subtitle(time):
    ms=round(1000*time)
    return f'00:{ms//60000:02d}:{(ms//1000)%60:02d},{ms%1000:03d}'


def make(out,ffmpeg):
    check(out.parent==STUDY and not out.exists(),'Use a fresh local video folder')
    check(sha(READBACK)==PIN,'Unexpected component result')
    proof=json.loads(READBACK.read_bytes())
    check(proof['verified'] and not proof['chain']['candidate_motion_ok'] and
          not proof['customer_release'] and proof['result']==sha(ATTEMPT/'result.json'),'Wrong outcomes')
    native=ATTEMPT/'native_recording.json'
    frames=json.loads(native.read_bytes())['frames']
    check(len(frames)==340 and all(r['file']==f'native_frames/{i:06d}.png'
          and abs(r['sim_s']-.1-2*i)<1e-7 and r['render_extra_physics_steps']==0
          and r['sha256']==sha(ATTEMPT/r['file']) for i,r in enumerate(frames)),'Raw image verification')
    out.mkdir()
    script=["$ErrorActionPreference='Stop'",'Add-Type -AssemblyName System.Speech']
    voice='Microsoft Zira Desktop'
    for i,(_,words) in enumerate(SEGMENTS):
        check("'" not in words,'Narration character')
        script += ['$s=[System.Speech.Synthesis.SpeechSynthesizer]::new()',
                   f"$s.SelectVoice('{voice}')",'$s.Rate=2',
                   f"$s.SetOutputToWaveFile((Join-Path $PWD 'voice{i}.wav'))",
                   f"$s.Speak('{words}')",'$s.Dispose()']
    commands=['powershell.exe','-NoProfile','-NonInteractive','-Command','\n'.join(script)]
    with (out/'synthesis.log').open('xb') as log:
        subprocess.run(commands,cwd=out,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
    segments=[]
    subs=[]
    data=None
    for i,(start,words) in enumerate(SEGMENTS):
        with wave.open(str(out/f'voice{i}.wav')) as w:
            spec=(w.getnchannels(),w.getsampwidth(),w.getframerate())
            if data is None:
                fmt=spec
                rate=fmt[-1]
                width=fmt[0]*fmt[1]
                data=bytearray(68*rate*width)
            check(spec==fmt,'Voice format drift')
            finish=start+w.getnframes()/rate
            limit=SEGMENTS[i+1][0] if i+1<len(SEGMENTS) else 68
            check(finish<=limit,f'Segment {i} overlaps by {finish-limit:.3f} s')
            pcm=w.readframes(w.getnframes())
            offset=rate*start*width
            data[offset:offset+len(pcm)]=pcm
            segments.append(dict(start=start,end=finish,text=words))
            subs.append(f'{i+1}\n{subtitle(start)} --> {subtitle(finish)}\n{words}\n')
    with wave.open(str(out/'guide.wav'),'wb') as wav:
        wav.setnchannels(fmt[0])
        wav.setsampwidth(fmt[1])
        wav.setframerate(rate)
        wav.writeframes(data)
    stem='PlantArena-S1-EN'
    (out/(stem+'.srt')).write_text('\n'.join(subs),encoding='utf8')
    def run(name,args):
        with (out/(name+'.log')).open('xb') as log:
            subprocess.run([str(ffmpeg),'-n','-hide_banner',*args],cwd=out,stdout=log,stderr=subprocess.STDOUT,
                           check=True,timeout=150)
    video=STUDY/'reel02/PlantArena-S1-native.mp4'
    check(sha(video)=='8e01f1e20226fa825238c0238012fc09e38af45fdb6ed0996ec6569cf6930f8b','Wrong native video')
    run('mux',['-i',str(video),'-i','guide.wav','-c:v','copy','-c:a','aac','-b:a','128k',
               '-movflags','+faststart',stem+'.mp4'])
    run('verify',['-i',stem+'.mp4','-map','0:v:0','-map','0:a:0',
                  '-c:v','libx264','-preset','ultrafast','-threads','2','-c:a','aac','-f','null','-'])
    log=(out/'verify.log').read_text(errors='replace')
    check('00:01:08.00' in log and 'frame=  340' in log and 'Audio: aac' in log,'Stream audit')
    proof=dict(scope='Development record. 340 actual frames at 5 fps, nominally 10x.',
               native_sha256=sha(native), encoded_video=sha(video), closed_readback=PIN, image_count=len(frames),
               ffmpeg_sha256=sha(ffmpeg), voice=voice, English=segments, duration_s=68,
               final_sha256=sha(out/(stem+'.mp4')), subtitles_sha256=sha(out/(stem+'.srt')),
               full_plant_admitted=False)
    (out/'receipt.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf8')
    print(proof['final_sha256'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--ffmpeg',type=Path,required=True)
    args=p.parse_args()
    make(args.output.resolve(),args.ffmpeg.resolve())
