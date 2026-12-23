"""Windows session audit. Record only the bounded synthetic test window.
No microphone or system loopback. Audio tap precedes a silent hardware sink.
"""
import argparse
from collections import deque
import ctypes as C
from ctypes import wintypes as W
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from time import monotonic as now, sleep
from unittest.mock import MagicMock, patch

import av
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

LAB = Path(__file__).resolve().parents[1]
APP = LAB.parents[1] / 'ai_voice_assistant'
OUT = LAB / 'reports/v2-r25/session3'
OUT.mkdir(exist_ok=True)
CACHE = LAB / '.cache/v2-sync'
sys.path.insert(0, str(APP))
from config import config
from core.audio_player import AudioPlayer
from core.session_settings import SessionConfig
from core.state_machine import State
from core.whiteboard_manager import WhiteboardManager
from ui.session_window import VoiceAssistantUI
from ui.window_environment import desktop_available

RATE = 24000
TIMEBASE = Fraction(1, 90000)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def describe(values):
    values = np.array(values)
    return dict(n=len(values), p50=float(np.median(values)), p95=float(np.percentile(values,95)),
                p99=float(np.percentile(values,99)), maximum=float(values.max()))


class Tap(AudioPlayer):
    def __init__(self, capture):
        super().__init__(sample_rate=RATE,blocksize=config.get('audio','output_block_size'))
        self.blocks = []
        self.capture = capture
        self.callback_count = 0

    def _output_callback(self, outdata, frames, time_info, status):
        stamp = now()
        delay = time_info.outputBufferDacTime - time_info.currentTime
        try:
            super()._output_callback(outdata, frames, time_info, status)
            if self.capture:
                self.blocks.append((stamp, delay, outdata[:,0].copy()))
            self.callback_count += 1
        finally:
            # Exercise PortAudio scheduling without making household noise.
            outdata.fill(0)


def function(dll, name, result, *args):
    f = getattr(dll, name)
    f.restype, f.argtypes = result, args
    return f


def capture(root, rect, start, stop, file, result):
    """One GDI DIB. Do not collect any pixels outside the test application's rectangle."""
    user = C.WinDLL('user32', use_last_error=True)
    gdi = C.WinDLL('gdi32', use_last_error=True)
    ptr, integer = C.c_void_p, C.c_int
    point = function(user,'WindowFromPoint',ptr,W.POINT)
    ancestor = function(user,'GetAncestor',ptr,ptr,integer)
    left, top, width, height = rect
    probes = [W.POINT(left+x,top+y) for x in range(8,width,160) for y in range(8,height,120)]
    def owned():
        return all(ancestor(point(p),2)==root for p in probes)
    # The root DC omits DirectComposition child surfaces. Copy the composited
    # window rectangle only, after checking that the test still owns it.
    dc = function(user,'GetDC',ptr,ptr)(None)
    mem = function(gdi,'CreateCompatibleDC',ptr,ptr)(dc)
    info = (C.c_uint32*11)(40,width,(-height)&0xffffffff,(32<<16)|1)
    pixels = ptr()
    bitmap = function(gdi,'CreateDIBSection',ptr,ptr,ptr,integer,ptr,ptr,integer)(
        dc, C.byref(info),0,C.byref(pixels),None,0)
    select = function(gdi,'SelectObject',ptr,ptr,ptr)
    old = select(mem,bitmap)
    blit = function(gdi,'BitBlt',integer,ptr,integer,integer,integer,integer,ptr,integer,integer,W.DWORD)
    flush = function(gdi,'GdiFlush',integer)
    stamps, durations = [], []
    try:
        assert dc and mem and bitmap and pixels.value
        frame_data = np.ctypeslib.as_array((C.c_uint8*(width*height*4)).from_address(pixels.value)).reshape(height,width,4)
        with av.open(str(file),'w') as video:
            stream = video.add_stream('libx264',rate=30)
            stream.width, stream.height = width,height
            stream.pix_fmt = 'yuv420p'
            stream.codec_context.time_base = TIMEBASE
            stream.options = {'preset':'veryfast','crf':'15','tune':'zerolatency','threads':'4'}
            due = start
            while not stop.is_set():
                sleep(max(0,due-now()))
                if stop.is_set():
                    break
                if not owned():
                    raise RuntimeError('Test window obscured; discarding take')
                before = now()
                if not blit(mem,0,0,width,height,dc,left,top,0x00CC0020) or not flush():
                    raise C.WinError()
                after = now()
                if not owned():
                    raise RuntimeError('Test window obscured during capture')
                if frame_data[height//5:height//2,width//4:width//2:10,2].std()<10:
                    raise RuntimeError('Missing composited character surface')
                stamp = (before+after)*.5-start
                stamps.append(stamp)
                durations.append((after-before)*1000)
                frame = av.VideoFrame.from_ndarray(frame_data.reshape(height,width,4),format='bgra')
                frame.pts = round(stamp/TIMEBASE)
                frame.time_base = TIMEBASE
                for packet in stream.encode(frame):
                    video.mux(packet)
                due += 1/30
                if due < after-1/30:
                    due = after
            for packet in stream.encode():
                video.mux(packet)
        gaps = np.diff(stamps)*1000
        result.update(captureMs=describe(durations),frameMs=describe(gaps),
                      videoTimes=stamps,gapsOver50=int(sum(gaps>50)))
    except Exception as e:
        result['error']=repr(e)
        stop.set()
    finally:
        select(mem,old)
        function(gdi,'DeleteObject',integer,ptr)(bitmap)
        function(gdi,'DeleteDC',integer,ptr)(mem)
        function(user,'ReleaseDC',integer,ptr,ptr)(None,dc)


def mux(player, start, raw, movie, report):
    # Reconstruct the continuous device sample clock. Fit a single origin to
    # PortAudio estimates, never align speech to observed mouth movements.
    stamped = [t+d-start for t,d,_ in player.blocks]
    offsets = np.array(stamped)-np.arange(len(stamped))*player.blocksize/RATE
    origin = np.median(offsets)
    report.update(dacDelayMs=describe([1000*d for _,d,_ in player.blocks]),
                  dacFitAbsMs=describe(abs(offsets-origin)*1000), audioOrigin=origin)
    pcm = np.concatenate([x for _,_,x in player.blocks])
    length = round((report['videoTimes'][-1]+1/30)*RATE)
    cut = round(-origin*RATE)
    if report['mode'].endswith('cut'):
        # CallbackStop ends the stream after the last submitted block. Keep
        # that tail intact and pad only the remainder of the silent scene.
        assert report['callbackStoppedAt']>0
        report['submittedUntil']=len(pcm)/RATE+origin
        pcm=np.pad(pcm,(0,max(0,cut+length-len(pcm))))
    assert cut>=0 and cut+length<=len(pcm)
    pcm = pcm[cut:cut+length]
    with av.open(str(raw)) as src, av.open(str(movie),'w',options={'movflags':'+faststart'}) as dst:
        vid = dst.add_stream_from_template(src.streams.video[0])
        audio = dst.add_stream('aac',rate=RATE)
        audio.layout='mono'
        audio.bit_rate=96000
        n = 0
        for packet in src.demux(video=0):
            if packet.pts is None:
                continue
            while n < min(length, (float(packet.pts*packet.time_base)+.1)*RATE):
                chunk = pcm[n:n+1024]
                af = av.AudioFrame.from_ndarray(chunk[None,:],format='s16',layout='mono')
                af.sample_rate = RATE
                af.time_base = Fraction(1,RATE)
                af.pts = n
                for pkt in audio.encode(af):
                    dst.mux(pkt)
                n+=len(chunk)
            packet.stream=vid
            dst.mux(packet)
        assert n==length
        for pkt in audio.encode():
            dst.mux(pkt)
    report['sha256']=digest(movie)
    report['pcmSHA256']=hashlib.sha256(pcm.tobytes()).hexdigest()


def speech(name):
    signal,sr = sf.read(CACHE / (name+'.wav'))
    signal = resample_poly(signal,RATE,sr)
    signal *= .78/np.max(abs(signal))
    voiced = np.where(abs(signal)>.005)[0]
    return (signal[voiced[0]:voiced[-1]+1]*32767).astype(np.int16)


def programme(mode):
    if mode=='cut':
        return [(0,'IDLE_LISTEN'),(1.1,'SPEAKING'),(2,'play','tone'),(3.15,'mute'),
                (4.25,'unmute'),(5.2,'play','tone'),(6.45,'interrupt'),(8,'IDLE_LISTEN'),(10,'end')]
    if mode=='sync':
        return [(0,'IDLE_LISTEN'), (1.8,'SPEAKING'), (3,'play','sync'),
                (22.1,'HOT_LISTEN'), (24,'IDLE_LISTEN'), (26,'end')]
    return [(0,'IDLE_LISTEN'), (2.4,'COLLECTING'),
            (5.9,'user','午安，今天要先做什麼？'), (6,'SENDING'),
            (9,'SPEAKING'), (9.15,'assistant','午安。我們今天先整理行事曆，接著確認明天的會議時間。'),
            (9.65,'play','short'),(11,'play','long'),
            (16.9,'assistant','Are you ready for the next meeting?'),
            (17,'play','english'), (19.3,'HOT_LISTEN'), (22,'COLLECTING'),
            (24.6,'user','可以說小聲一點嗎？'), (24.7,'SENDING'),(26.7,'SPEAKING'),
            (26.85,'assistant','我會小聲一點。'), (27.2,'play','quiet'),
            (29.5,'HOT_LISTEN'),(32,'IDLE_LISTEN'),(35,'end')]


def session(temp, mode):
    settings = json.loads(Path(config.default_path).read_text(encoding='utf-8'))
    config._config=settings
    app=MagicMock()
    app.app_dir=str(temp)
    app.whiteboard_manager=WhiteboardManager(temp)
    app.schedule_manager.list_schedules.return_value={'schedules':[]}
    app.schedule_manager.count_pending_reports.return_value=0
    app.can_accept_text_message.return_value=True
    app.voice_input_unavailable_reason=None
    app.wake_word.unavailable_reason=None
    app.audio_player=Tap(True)
    ui=VoiceAssistantUI(app,SessionConfig('antigravity_cli','Live2D r25 · 本機測試','',False,True))
    ui.attributes('-topmost',True)
    return ui,app.audio_player


def run(mode):
    assert desktop_available(), 'Windows desktop unavailable'
    plan=deque(programme(mode.removeprefix('baseline-')))
    data={key:speech(key) for key in ('short','long','english','quiet')}
    data['quiet']=(data['quiet']*.31).astype('int16')
    track, sr=sf.read(CACHE/'sync.wav')
    data['sync']=(np.clip(resample_poly(track,RATE,sr),-1,1)*32767).astype('int16')
    data['tone']=(4400*np.sin(2*np.pi*330*np.arange(3*RATE)/RATE)).astype('int16')
    result={'mode':mode,'rate':RATE,'events':[], 'sessionSHA256':digest(APP/'assets/live2d/session.js')}
    stop=threading.Event()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory, \
         patch.object(VoiceAssistantUI,'_set_keyboard_shortcut_block',return_value=None):
        tmp=Path(directory)
        raw=tmp/'camera.mp4'
        ui,player=session(tmp,mode)
        worker=None
        errors=[]
        ui.report_callback_exception=lambda typ,err,tb:errors.append(repr(err))
        def pump(ms):
            ui.after(ms,ui.quit)
            ui.mainloop()
        try:
            deadline=now()+22
            while not ui.animator.active and ui.animator.job and now()<deadline:
                pump(100)
            assert ui.animator.active,errors
            stage=ui.animator.renderer
            if mode=='baseline-sync':
                import ui.live2d_renderer as host
                host.DISPLAY_LATENCY=0
            if mode=='baseline-cut':
                player.prefer_low_latency=False
            result['blocksize']=player.blocksize
            result['preferLowLatency']=player.prefer_low_latency
            player.start()
            pump(1300)
            result['deviceLatency']=player.stream.latency
            api=stage._viewport_api()
            root=api.GetAncestor(ui.winfo_id(),2)
            bounds=stage._client_screen_rect(api,root)
            scene=stage._client_screen_rect(api,ui.scene.winfo_id())
            rect=(bounds.left,bounds.top,bounds.width//2*2,bounds.height//2*2)
            result['scene']=(scene.left-bounds.left,scene.top-bounds.top,scene.width,scene.height)
            result['size']=rect[2:]
            start=now()+.25
            worker=threading.Thread(target=capture,args=(root,rect,start,stop,raw,result))
            worker.start()
            def tick():
                if stop.is_set() or errors or not ui.animator.active:
                    ui.quit()
                    return
                t=now()-start
                while plan and plan[0][0]<=t:
                    _,kind,*arg=plan.popleft()
                    result['events'].append([now()-start,kind,*arg])
                    if kind=='end':
                        stop.set()
                        ui.quit()
                        return
                    if kind=='play':
                        assert player.play(data[arg[0]])
                    elif kind in ('mute','unmute'):
                        player.set_muted(kind=='mute')
                    elif kind=='interrupt':
                        player.interrupt()
                    elif kind in ('user','assistant'):
                        ui.add_message_ui(kind,arg[0],update_existing=False)
                    else:
                        ui._update_state_logic(State[kind])
                ui.after(6,tick)
            ui.after(5,tick)
            pump(40000)
            result['status']=player.drain_status_events()
            if mode.endswith('cut') and player.software_silent_at:
                result['callbackStoppedAt']=player.software_silent_at-start
        finally:
            stop.set()
            if worker:
                worker.join()
            player.stop()
            ui._close_session()
        assert not result.get('error') and not plan and not errors,(result.get('error'),errors,len(plan))
        mux(player,start,raw,OUT/(mode+'.mp4'),result)
        print({k:v for k,v in result.items() if k not in ('videoTimes','events')})
        (OUT/(mode+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['native','sync','cut','baseline-sync','baseline-cut'])
    parser.add_argument('--stage4', action='store_true')
    options=parser.parse_args()
    if options.stage4:
        OUT=OUT.parent/'session4'
        OUT.mkdir(exist_ok=True)
    run(options.mode)
