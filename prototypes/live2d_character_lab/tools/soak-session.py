"""Wall-clock production stage + real AudioPlayer callback, simulated output clock."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

lab = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(lab.parents[1] / 'ai_voice_assistant'))
from core.audio_player import AudioPlayer
from ui.live2d_renderer import Live2DRenderer, PACKAGE

seconds = int(sys.argv[1]) if len(sys.argv)>1 else 1800
out = lab / 'reports/v2-r25/session' / f'soak-{seconds}.json'
audio, rate = sf.read(lab / 'fixtures/audio/demo.wav')
pcm = (np.clip(resample_poly(audio,24000,rate),-1,1)*32767).astype('int16')
player = AudioPlayer()
player.enable_output_levels(True)
block = np.zeros((1024,1), np.int16)
period = 1024/24000
with tempfile.TemporaryDirectory() as temp:
    stage = Live2DRenderer(temp,player,-100,None)
    stage._start_server(PACKAGE/'manifest.json')
    stage.mounted.set()
    url = f'http://127.0.0.1:{stage._server.server_port}/'
    proc = subprocess.Popen(['node',lab/'tools/soak-session.mjs',url,str(seconds),out])
    start = next_time = time.monotonic()
    heartbeat_gap = 0
    callbacks = 0
    history = []
    try:
        while proc.poll() is None:
            now = time.monotonic()
            t = now - start
            if t > seconds+65 or stage.last_error:
                raise RuntimeError(stage.last_error or 'timeout')
            if stage.heartbeat:
                heartbeat_gap = max(heartbeat_gap,now-stage.heartbeat)
            phase = t % 18
            state = ('IDLE_LISTEN' if phase < 2 else 'COLLECTING' if phase < 4 else
                     'SENDING' if phase < 6 else 'SPEAKING' if phase < 16 else 'HOT_LISTEN')
            if state != stage.state:
                stage.state = state
                if state == 'SPEAKING':
                    player.invalidate_generation()
                    player.play(pcm)
            player._output_callback(block,1024,None,None)
            callbacks += 1
            if t>=30*len(history):
                history.append(dict(t=t,levels=len(player._output_levels),queue=player.playback_queue.qsize(),
                                    activeThreads=__import__('threading').active_count()))
            next_time = max(next_time+period,now)
            time.sleep(max(0,next_time-time.monotonic()))
        assert proc.returncode==0
        result=json.loads(out.read_text())
        result.update(callbacks=callbacks,maxHeartbeatGap=heartbeat_gap,python=history,
                      sessionSHA256=hashlib.sha256(stage._server.assets['/session.js']).hexdigest())
        out.write_text(json.dumps(result,indent=2))
        print(out,result['intervals'])
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
        stage.stop()
        player.stop()
