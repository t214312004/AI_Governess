"""Five-minute Windows session test. No screenshots, sound, input or external services."""
from importlib.util import spec_from_file_location, module_from_spec
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import os
import sys
import tempfile
from time import monotonic as now
from unittest.mock import patch
import numpy as np

spec=spec_from_file_location('camera',Path(__file__).with_name('record-session.py'))
camera=module_from_spec(spec)
spec.loader.exec_module(camera)
from ui import live2d_renderer as host

# In-memory probe, only in this test process. Observe actual draws after the
# animation callback, never the 60/144 Hz callbacks skipped by the 30 Hz limiter.
probe=b"""
(()=>{
 const gl=WebGL2RenderingContext.prototype, clear=gl.clear;
 const raf=window.requestAnimationFrame.bind(window),send=window.fetch.bind(window);
 let drawn=false, times=[];
 gl.clear=function(...args){drawn=true;return clear.apply(this,args)};
 window.requestAnimationFrame=cb=>raf(t=>{
   drawn=false;cb(t);
   if(drawn)times.push(performance.now());
 });
 window.fetch=(url,options)=>{
  if(url==='/ready'){
   const data={times:times.splice(0),hidden:document.hidden};
   return send(url,{...options,body:JSON.stringify(data)});
  }
  return send(url,options);
 };
})();
"""
post=host.StageRequest.do_POST
load=host.load_assets
samples=[]
frames=[]
hidden=[]
def measured_assets(root, offset):
    assets=load(root,offset)
    assets['/session.js']=probe+assets['/session.js']
    return assets


def measured_post(self):
    if self.path=='/ready' and self._allowed(internal=True):
        size=int(self.headers.get('Content-Length',0))
        if 0<size<65536:
            value=json.loads(self.rfile.read(size))
            frames.extend(value['times'])
            hidden.append(value['hidden'])
    post(self)


class Counters(C.Structure):
    _fields_=[('cb',W.DWORD),('faults',W.DWORD)]+[(x,C.c_size_t) for x in
        ('peak','working','a','b','c','d','page','peakpage','private')]


def memory(pids):
    kernel=C.WinDLL('kernel32',use_last_error=True)
    op=camera.function(kernel,'OpenProcess',W.HANDLE,W.DWORD,W.BOOL,W.DWORD)
    close=camera.function(kernel,'CloseHandle',W.BOOL,W.HANDLE)
    get=camera.function(kernel,'K32GetProcessMemoryInfo',W.BOOL,W.HANDLE,C.c_void_p,W.DWORD)
    total=working=0
    count=0
    for pid in pids:
        process=op(0x0410,False,pid)
        if not process:
            continue
        try:
            counters=Counters()
            counters.cb=C.sizeof(counters)
            if get(process,C.byref(counters),counters.cb):
                total+=counters.private
                working+=counters.working
                count+=1
        finally:
            close(process)
    return dict(read=count,pids=len(pids),privateMiB=round(total/2**20,2),workingMiB=round(working/2**20,2))

def run():
    focus='--foreground' in sys.argv
    prefix='foreground' if focus else 'windows'
    output=camera.OUT/(prefix+'-performance.json')
    report=dict(samples=samples,sessionSHA256=camera.digest(host.PACKAGE/'session.js'))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
         patch.object(camera.VoiceAssistantUI,'_set_keyboard_shortcut_block',return_value=None), \
         patch.object(host,'load_assets',measured_assets),patch.object(host.StageRequest,'do_POST',measured_post):
        ui,player=camera.session(Path(tmp),'perf')
        player.capture=False
        ui.attributes('-topmost',False)
        ui.lift()
        errors=[]
        ui.report_callback_exception=lambda typ,error,tb:errors.append(repr(error))
        def pump(ms):
            ui.after(ms,ui.quit)
            ui.mainloop()
        try:
            deadline=now()+22
            while not ui.animator.active and ui.animator.job and now()<deadline:
                pump(100)
            assert ui.animator.active,errors
            stage=ui.animator.renderer
            api=stage._viewport_api()
            root=api.GetAncestor(ui.winfo_id(),2)
            player.start()
            report.update(blocksize=player.blocksize,deviceLatency=player.stream.latency)
            audio=camera.speech('long')
            pump(7000)
            if focus:
                # Same guarded native activation as test_native_session.py.
                # Only the empty header of this temporary window is eligible.
                from pynput import mouse
                ui.attributes('-topmost',True)
                pump(400)
                pointer=mouse.Controller()
                prior=pointer.position
                bounds=stage._client_screen_rect(api,root)
                xy=(bounds.left+bounds.width//3,bounds.top+30)
                point=camera.function(api,'WindowFromPoint',W.HWND,W.POINT)
                assert api.GetAncestor(point(W.POINT(*xy)),2)==root
                assert pointer.position==prior
                pointer.position=xy
                try:
                    if pointer.position==xy and api.GetAncestor(point(W.POINT(*xy)),2)==root:
                        pointer.click(mouse.Button.left)
                finally:
                    if pointer.position==xy:
                        pointer.position=prior
                    ui.attributes('-topmost',False)
                pump(400)
                assert api.GetForegroundWindow()==root, 'No Windows foreground activation'
            assert frames, 'no frame timestamps'
            start=now()
            frames.clear()
            hidden.clear()
            last=''
            cycles=0
            foreground=total=0
            while not errors and now()-start<308:
                if ui._is_closing() or not ui.animator.active:
                    break
                t=now()-start
                phase=t%15
                state=('IDLE_LISTEN' if phase<1.7 else 'COLLECTING' if phase<3.8 else
                       'SENDING' if phase<5.6 else 'SPEAKING' if phase<12.9 else 'HOT_LISTEN')
                if state!=last:
                    ui._update_state_logic(camera.State[state])
                    if state=='SPEAKING':
                        player.invalidate_generation()
                        assert player.play(audio)
                    if state=='HOT_LISTEN':
                        cycles+=1
                    last=state
                total+=1
                foreground+=int(api.GetForegroundWindow()==root)
                if t>=10*len(samples):
                    # Avoid measuring unbounded MagicMock call history.
                    if focus:
                        ui.assistant.reset_mock()
                    samples.append(dict(t=round(t,3),frames=len(frames),foreground=foreground,total=total,
                                        edge=memory(stage._job.pids()),python=memory([os.getpid()]),
                                        levels=len(player._output_levels),queue=player.playback_queue.qsize(),
                                        callbacks=player.callback_count,cycles=cycles))
                    output.write_text(json.dumps(report,indent=2))
                if frames and frames[-1]-frames[0]>=300000 and cycles>=20 and t>=300:
                    break
                pump(75)
            observed=np.array(frames)
            assert len(observed)>0
            intervals=np.diff(observed)
            report.update(errors=errors,active=ui.animator.active,seconds=(observed[-1]-observed[0])/1000,
                          foregroundSamples=foreground,checks=total,hiddenHeartbeats=sum(hidden),heartbeats=len(hidden),
                          callbacks=player.callback_count,cycles=cycles,audioStatus=player.drain_status_events(),
                          ms=camera.describe(intervals),over40=int(sum(intervals>40)),over100=int(sum(intervals>100)))
            report['fiveMinutes']=bool(report['seconds']>=300)
            report['p95Under40']=bool(report['ms']['p95']<=40)
            output.write_text(json.dumps(report,indent=2))
            np.savetxt(camera.OUT/(prefix+'-frames-ms.csv'),observed-observed[0],fmt='%.3f',header='render_end_ms')
            print({k:v for k,v in report.items() if k!='samples'})
        finally:
            player.stop()
            if not ui._is_closing():
                ui._close_session()


if __name__=='__main__':
    run()
