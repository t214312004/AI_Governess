"""Interactive r25 stage 3. Run serially on Windows. Never open microphone or send prompts."""
from time import monotonic as now, time as wall
boot = now()
from contextlib import ExitStack
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from unittest.mock import patch
import csv
import json
import os
import sys
import tempfile
import numpy as np

spec = spec_from_file_location('perf',Path(__file__).with_name('perf-session.py'))
perf = module_from_spec(spec)
spec.loader.exec_module(perf)
camera, host = perf.camera, perf.host
from core.assistant import VoiceAssistant
from core.audio_capture import AudioCapture
import sounddevice as sd

probe = b"""
(()=>{
 const gl=WebGL2RenderingContext.prototype, clear=gl.clear;
 const raf=window.requestAnimationFrame.bind(window),send=window.fetch.bind(window);
 let drawn=false, times=[], state='', sounding=false;
 window.EventSource=class extends EventSource {
   constructor(...args){
     super(...args);
     this.addEventListener('message',e=>{
       const msg=JSON.parse(e.data);
       state=msg.state;sounding=msg.rms>0;
     });
   }
 };
 gl.clear=function(...args){drawn=true;return clear.apply(this,args)};
 window.requestAnimationFrame=cb=>raf(t=>{
   drawn=false;cb(t);
   if(drawn)times.push([performance.timeOrigin+performance.now(),state,+sounding,+document.hidden]);
 });
 window.fetch=(url,options)=>{
  if(url==='/ready')return send(url,{...options,body:JSON.stringify(times.splice(0))});
  return send(url,options);
 };
})();
"""
frames = []
def measured_assets(root, offset):
    assets = perf.load(root,offset)
    assets['/session.js'] = probe+assets['/session.js']
    return assets

def measured_post(self):
    if self.path=='/ready' and self._allowed(internal=True):
        size=int(self.headers.get('Content-Length',0))
        if 0<size<65536:
            frames.extend(json.loads(self.rfile.read(size)))
    perf.post(self)


def production(stack, temp):
    # Snapshot the layered config. Relocate all mutable assistant state for this process.
    cfg = camera.config.snapshot()
    cfg['interaction']['voice_input']=False
    assert cfg['interaction']['voice_output'] and cfg['ui']['live2d_enabled']
    assert cfg['audio']['output_sample_rate']==camera.RATE
    for service in ['heartbeat','schedule','whisper_audio_archive']:
        cfg.setdefault(service,{})['enabled']=False
    cfg['schedule']['state_dir']=str(temp/'schedule')
    cfg['whiteboard'].update(state_dir=str(temp/'board'),tool_payload_dir=str(temp/'payload'))
    cfg['llm'][cfg['llm']['active_backend']]['project_dir']=str(temp)
    stack.enter_context(patch.object(camera.config,'_config',cfg))
    for obj,key in [(sd,'InputStream'),(sd,'RawInputStream'),(AudioCapture,'start')]:
        stack.enter_context(patch.object(obj,key,side_effect=AssertionError('input forbidden')))
    for key in ['_bootstrap_schedule_tool','_bootstrap_whiteboard_tool','_warm_up_llm']:
        stack.enter_context(patch.object(VoiceAssistant,key,return_value=None))
    stack.enter_context(patch.object(camera.VoiceAssistantUI,'_set_keyboard_shortcut_block',return_value=None))
    app=VoiceAssistant()
    app.app_dir=str(temp)
    assert not app.voice_input_enabled and app.transcriber is None
    player=app.audio_player
    original=player._output_callback
    player.callback_count=0
    def silent(outdata,*args):
        try:
            original(outdata,*args)
            player.callback_count+=1
        finally:
            outdata.fill(0)
    player._output_callback=silent
    ui=camera.VoiceAssistantUI(app)
    stack.enter_context(patch.object(ui.input_monitor,'start',return_value=None))
    return ui,app,player


def run(switches, gestures=False):
    assert camera.desktop_available()
    out=camera.OUT
    prefix='gestures' if gestures else 'switches' if switches else 'foreground'
    report=dict(sessionSHA256=camera.digest(host.PACKAGE/'session.js'),events=[],samples=[],
                config='merged, no mic, external requests, input monitor, shortcut block, archive or scheduled tasks',
                driver='VoiceAssistantUI.run / VoiceAssistant.start / state machine, local PCM, silent DAC')
    path=out/(prefix+'.json')
    def save():
        path.write_text(json.dumps(report,indent=2),encoding='utf8')
    def event(name):
        report['events'].append([round(now()-boot,4),name])
    with ExitStack() as stack:
        temp=Path(stack.enter_context(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        if not switches:
            stack.enter_context(patch.object(host,'load_assets',measured_assets))
            stack.enter_context(patch.object(host.StageRequest,'do_POST',measured_post))
        ui,app,player=production(stack,temp)
        event('ui_created')
        def error(typ,exc,tb):
            import traceback
            traceback.print_exception(typ,exc,tb)
            report['error']=typ.__name__
            save()
            if not ui._is_closing(): ui._close_session()
        ui.report_callback_exception=error
        ctrl=ui.animator
        def exercise():
            while not ctrl.active and now()-boot<32: yield 50
            assert ctrl.active and app.running
            stage=ctrl.renderer
            api=stage._viewport_api()
            root=api.GetAncestor(ui.winfo_id(),2)
            event('first_active')
            screen=ui._fullscreen_host
            assert screen.window_bounds()==screen.monitor_bounds()
            report.update(fullscreen=True,size=[ui.winfo_width(),ui.winfo_height()],
                          blocksize=player.blocksize,latency=player.stream.latency)
            if gestures:
                # Input-off production sessions route HOT_LISTEN to idle. Exercise
                # its real UI callback separately, without changing capture flags.
                report['driver']='Production session / scheduled state callbacks / no microphone'
                for state,delay in [('IDLE_LISTEN',1600),('COLLECTING',1900),('SENDING',1900),
                                    ('SPEAKING',10300),('HOT_LISTEN',2600),('IDLE_LISTEN',1900)]:
                    event(state)
                    if state=='HOT_LISTEN':
                        app.on_state_change(camera.State.HOT_LISTEN)
                    else:
                        app._update_state(camera.State[state])
                    if state=='SPEAKING':
                        assert player.play(camera.speech('long'))
                    yield delay
                    assert stage.state==state and ctrl.active and now()-stage.heartbeat<2
                yield 1200
                actual=sorted(set(row[1] for row in frames))
                report.update(actualStates=actual,frames=len(frames),hidden=sum(row[3] for row in frames))
                assert len(actual)==5 and report['hidden']==0
                return
            if switches:
                manager=app.whiteboard_manager
                manager.show_markdown({'markdown':'# Live2D test'})
                ui._render_whiteboard_state(manager.get_active())
                yield 750
                assert stage.paused and ui.board_visible
                event('board_open_paused')
                ui.hide_board()
                yield 1400
                assert not stage.paused and ui.restore_button.winfo_ismapped()
                event('board_hidden_resumed')
                ui.restore_board()
                yield 600
                assert stage.paused and ui.board_visible
                event('board_restored')
                ui.close_board()
                yield 1400
                assert not ui.board_visible and stage.is_attached and not stage.paused
                assert now()-stage.heartbeat<2
                event('board_closed_resumed')
                app._update_state(camera.State.SENDING)
                yield 800
                assert stage.state=='SENDING'
                event('inject_failure')
                stage.last_error='stage3 test'
                yield 650
                assert stage.closed.is_set() and not ctrl.active and ctrl.fallback._has_images
                assert ctrl.fallback._current_state==camera.State.SENDING
                event('image_fallback')
                app._update_state(camera.State.COLLECTING)
                limit=now()+24
                while not ctrl.active and now()<limit: yield 75
                assert ctrl.active and ctrl.renderer is not stage and ctrl.renderer.is_attached
                assert ctrl.renderer.state=='COLLECTING' and not ctrl.fallback._after_id
                event('recovered_collecting')
                ctrl.renderer.last_error='second test'
                yield 750
                assert not ctrl.active and ctrl.job is None and ctrl.fallback._has_images
                event('repeat_fault_stays_fallback')
                return
            yield 2500
            # Only activate this test window, once. Do not reclaim focus if the user switches.
            if api.GetForegroundWindow()!=root:
                ui.attributes('-topmost',True)
                ui.lift()
                ui.focus_force()
                yield 450
                if api.GetForegroundWindow()!=root:
                    from pynput import mouse
                    from ctypes import wintypes as W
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
                yield 350
            assert api.GetForegroundWindow()==root, 'window not foreground'
            assert frames
            audio=np.concatenate([camera.speech('long'),camera.speech('english')])
            start=now()
            origin=wall()*1000
            report['originMs']=origin
            event('start')
            last=''
            count=cycles=fg=0
            first=None
            while now()-start<1810:
                assert ctrl.active and ctrl.renderer is stage and app.running
                t=now()-start
                phase=t%20
                state=('IDLE_LISTEN' if phase<2 else 'COLLECTING' if phase<4.3 else
                       'SENDING' if phase<6.3 else 'SPEAKING' if phase<16.6 else 'HOT_LISTEN')
                if state!=last:
                    app._update_state(camera.State[state])
                    if state=='SPEAKING':
                        player.invalidate_generation()
                        assert player.play(audio)
                    if state=='HOT_LISTEN': cycles+=1
                    event(state)
                    last=state
                count+=1
                foreground=api.GetForegroundWindow()==root
                fg+=int(foreground)
                if foreground!=report.get('focused'):
                    event('focus' if foreground else 'blur')
                    report['focused']=foreground
                if t>=10*len(report['samples']):
                    report['samples'].append(dict(t=round(t,3),frames=len(frames),foreground=fg,total=count,
                        edge=perf.memory(stage._job.pids()),python=perf.memory([os.getpid()]),
                        levels=len(player._output_levels),queue=player.playback_queue.qsize(),
                        callbacks=player.callback_count,cycles=cycles))
                    save()
                if first is None and frames[-1][0]>=origin:
                    first=next(row[0] for row in frames if row[0]>=origin)
                if first and frames[-1][0]-first>=1800000 and t>=1800: break
                yield 75
            data=sorted(r for r in frames if r[0]>=origin)
            times=np.array([r[0] for r in data])
            delta=np.diff(times)
            with (out/'foreground-frames.csv').open('w',newline='') as f:
                w=csv.writer(f)
                w.writerow(['render_end_ms','interval_ms','state','nonzero_rms','hidden'])
                for i,(stamp,*flags) in enumerate(data):
                    w.writerow([round(stamp-origin,3),round(delta[i-1],3) if i else '',*flags])
            def gap(i):
                return dict(t=round((times[i]-origin)/1000,4),ms=round(float(delta[i]),3),
                            before=data[i][1:],after=data[i+1][1:])
            report.update(seconds=float((times[-1]-times[0])/1000),wallSeconds=now()-start,
                          foregroundSamples=fg,checks=count,hidden=sum(r[3] for r in data),
                          actualStates=sorted(set(r[1] for r in data)),callbacks=player.callback_count,
                          cycles=cycles,audioStatus=player.drain_status_events(),ms=camera.describe(delta),
                          worst=gap(int(delta.argmax())),gaps=[gap(i) for i in np.where(delta>100)[0]],
                          **{'over'+str(v):int(sum(delta>v)) for v in [40,100,250,1000]})
            event('end')
        steps=exercise()
        def tick():
            try:
                delay=next(steps)
            except StopIteration:
                report['complete']=True
                save()
                ui._close_session()
            else:
                ui.after(delay,tick)
        ui.after(50,tick)
        ui.run()
        assert report.get('complete')
        print({k:v for k,v in report.items() if k not in ('samples','events','gaps')})

if __name__=='__main__':
    run('--switches' in sys.argv,'--gestures' in sys.argv)
