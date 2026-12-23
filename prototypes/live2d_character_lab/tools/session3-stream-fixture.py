"""No account or microphone. Inject segmented HTTP responses before the Gemini SSE parser.
This covers the local application only. It cannot certify Gemini, the CLI, or a speaker.
"""
import asyncio
import base64
from contextlib import ExitStack
from importlib.util import spec_from_file_location, module_from_spec
import json
import os
from pathlib import Path
import tempfile
from time import monotonic as now
from unittest.mock import patch
import httpx

spec=spec_from_file_location('testhost',Path(__file__).with_name('foreground-session.py'))
host=module_from_spec(spec)
spec.loader.exec_module(host)
camera=host.camera
from llm.base_client import BaseLLMClient
from tts.gemini_tts_engine import GeminiTTSEngine

class Reply(BaseLLMClient):
    async def send_message(self,prompt):
        for text in ('收到，','我會先整理行事曆，','再確認明天的會議時間。'):
            await asyncio.sleep(.05)
            yield text

    async def cancel(self):
        pass


def run():
    origin=now()
    result={'sessionSHA256':camera.digest(host.host.PACKAGE/'session.js'),
            'source':'offline mock LLM, mock HTTP SSE / Windows SAPI PCM, silent hardware','events':[]}
    def record(name,**fields):
        result['events'].append(dict(t=round(now()-origin,4),name=name,**fields))
    requests=[]
    signal=camera.speech('long').tobytes()

    class Stream(httpx.AsyncByteStream):
        def __init__(self,row):
            self.row=row

        async def __aiter__(self):
            # Fragment both the encoded lines and the PCM near a syllable.
            for k in range(0,len(signal),4800):
                await asyncio.sleep(.065)
                self.row['chunks']+=1
                data=base64.b64encode(signal[k:k+4800]).decode()
                event=dict(event_type='step.delta',delta=dict(type='audio',data=data))
                encoded=('data: '+json.dumps(event)+'\n\n').encode()
                yield encoded[:9]
                yield encoded[9:]
            self.row['complete']=True
            yield b'data: {"event_type":"interaction.completed","interaction":{"status":"completed"}}\n\n'

        async def aclose(self):
            self.row['closed']=True

    def respond(request):
        assert json.loads(request.content)['stream']
        row={'chunks':0,'complete':False,'closed':False}
        requests.append(row)
        record('http_fixture',index=len(requests))
        return httpx.Response(200,stream=Stream(row))

    original=httpx.AsyncClient
    with ExitStack() as stack:
        temp=Path(stack.enter_context(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        stack.enter_context(patch('core.assistant.create_llm_client',return_value=Reply()))
        stack.enter_context(patch.object(httpx,'AsyncClient',lambda **kw: original(
            **dict(kw,transport=httpx.MockTransport(respond)))))
        ui,app,player=host.production(stack,temp)
        assert isinstance(app.tts_engine,GeminiTTSEngine)
        app.tts_engine.api_key='offline-only'
        path=camera.OUT/'stream-fixture.json'
        result['requests']=requests
        def exercise():
            limit=now()+24
            while not ui.animator.active and now()<limit: yield 50
            assert ui.animator.active
            stage=ui.animator.renderer
            for turn in (1,2):
                record('send',turn=turn)
                assert app.send_text_message('請整理明天的行程。' if turn==1 else '打斷後重新說明。')[0]
                limit=now()+14
                while now()<limit:
                    rms,epoch=player.output_level()
                    if rms>0 and stage.state=='SPEAKING': break
                    yield 15
                assert rms>0 and stage.state=='SPEAKING' and len(requests)==turn
                record('speaking',turn=turn,received=requests[-1]['chunks'])
                assert not requests[-1]['complete']
                if turn==1:
                    yield 560
                    assert player.is_playing and not requests[-1]['complete']
                    record('interrupt')
                    t=now()
                    assert app.interrupt(source='text')
                    yield 75
                    assert player.output_level()[0]==0
                    if player.software_silent_at:
                        result['softwareSilentMs']=round(1000*(player.software_silent_at-t),2)
                    limit=now()+1.1
                    zeros=0
                    while now()<limit:
                        assert player.output_level()[0]==0
                        zeros+=1
                        yield 20
                    record('quiet',checks=zeros,state=stage.state)
                    assert requests[0]['closed'] and not requests[0]['complete']
                else:
                    limit=now()+18
                    while now()<limit and (player.is_playing or not requests[-1]['closed'] or stage.state=='SPEAKING'):
                        yield 40
                    assert requests[-1]['closed'] and requests[-1]['complete'] and not player.is_playing
                    assert stage.state!='SPEAKING' and ui.animator.active
                    record('finished',state=stage.state)
        steps=exercise()
        def tick():
            try:
                delay=next(steps)
            except StopIteration:
                result['complete']=True
                path.write_text(json.dumps(result,indent=2))
                ui._close_session()
            else:
                ui.after(delay,tick)
        def error(typ,exc,tb):
            import traceback
            traceback.print_exception(typ,exc,tb)
            if not ui._is_closing(): ui._close_session()
        ui.report_callback_exception=error
        ui.after(100,tick)
        ui.run()
        print(result)
        assert result.get('complete')

if __name__=='__main__':
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as logs:
        os.environ['AI_GOVERNESS_LOG_DIR']=logs
        run()
