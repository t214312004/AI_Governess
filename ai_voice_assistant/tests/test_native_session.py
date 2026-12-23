"""Opt-in Windows GUI checks. Run serially with AI_GOVERNESS_NATIVE_TESTS=1."""
from copy import deepcopy
import json
import os
from pathlib import Path
import time
import wave
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(os.environ.get('AI_GOVERNESS_NATIVE_TESTS') != '1',
    reason='Requires an unlocked interactive Windows desktop and Edge; run serially.')


@pytest.fixture
def native_ui(tmp_path,monkeypatch,request):
    from ui.window_environment import desktop_available
    if not desktop_available():
        pytest.skip('Requires an unlocked interactive Windows input desktop; Edge attach/focus and quota checks are unavailable.')
    from config import config
    from core.whiteboard_manager import WhiteboardManager
    from core.session_settings import SessionConfig
    from ui.session_window import VoiceAssistantUI
    # A user may have the real app open. Keep this temporary test renderer
    # isolated from its fixed production origin and browser profile.
    monkeypatch.setattr('ui.music_player_renderer.MusicPlayerRenderer._preferred_port',lambda *_:0)
    settings = json.loads(Path(config.default_path).read_text(encoding='utf-8'))
    old = config.snapshot()
    config._config = settings
    assistant = MagicMock()
    assistant.app_dir = str(tmp_path)
    assistant.whiteboard_manager = WhiteboardManager(tmp_path)
    assistant.schedule_manager.list_schedules.return_value = {'schedules': []}
    assistant.schedule_manager.count_pending_reports.return_value = 0
    if getattr(request, 'param', None) == 'live2d':
        from core.audio_player import AudioPlayer
        assistant.audio_player = AudioPlayer()
    else:
        assistant.audio_player.is_playing = False
    assistant.can_accept_text_message.return_value = True
    assistant.send_text_message.return_value = (True, None)
    ui = VoiceAssistantUI(assistant, SessionConfig('antigravity_cli', 'from-catalog', '', False, False))
    errors = []
    ui.report_callback_exception = lambda typ, value, trace: errors.append((typ.__name__, str(value)))
    ui.update()  # Map CTk once before installing bounded event-loop waits.
    yield ui, assistant, errors
    if not ui._is_closing():
        ui._close_session()
    ui.input_monitor.stop()
    ui.html_whiteboard_renderer.stop()
    ui._set_keyboard_shortcut_block(False)
    ui._set_screensaver_block(False)
    ui._set_display_awake(False)
    ui.animator.destroy()
    config._config = old


def pump(ui, seconds=.25):
    ui.after(max(1, int(seconds*1000)), ui.quit)
    ui.mainloop()


@pytest.mark.parametrize('native_ui', ['live2d'], indirect=True)
def test_live2d_session(native_ui):
    import numpy as np
    from core.state_machine import State
    from ui.live2d_controller import Live2DController
    from ui.live2d_renderer import PACKAGE
    if not (PACKAGE / 'manifest.json').exists():
        pytest.skip('Install the local Cubism package with npm run build:session')
    ui, assistant, errors = native_ui
    controller = ui.animator
    assert isinstance(controller, Live2DController)
    deadline = time.monotonic() + 21
    while not controller.active and controller.job and time.monotonic() < deadline:
        pump(ui, .2)
    assert controller.active, errors
    stage = controller.renderer
    assert stage.is_attached and not controller.fallback._after_id
    for state in State:
        ui._update_state_logic(state)
        if state == State.SPEAKING:
            # Exercise the actual callback without opening an audio device.
            player = assistant.audio_player
            pcm = np.full(48000, 6144, dtype=np.int16)
            assert player.play(pcm)
            player._output_callback(np.empty((len(pcm), 1), np.int16), len(pcm), None, None)
            assert player.output_level()[0] > .15
            pump(ui, 1.4)
            player.interrupt()
            assert player.output_level()[0] == 0
        pump(ui, 1.3)
        assert stage.state == state.name and stage.is_attached
    manager = assistant.whiteboard_manager
    manager.show_markdown({'markdown': '# Live2D stage check'})
    ui._render_whiteboard_state(manager.get_active())
    pump(ui, .5)
    assert stage.paused and ui.board_visible
    ui.hide_board()
    pump(ui, .5)
    assert not stage.paused and ui.restore_button.winfo_ismapped()
    ui.restore_board()
    ui.close_board()
    pump(ui, .5)
    assert stage.is_attached and controller.active
    assert time.monotonic() - stage.heartbeat < 3
    stage.last_error = 'simulated WebGL failure'
    pump(ui, .6)
    assert not controller.active and stage.closed.is_set()
    assert controller.fallback._current_state == State.HOT_LISTEN
    assert controller.fallback._has_images and not errors
    ui._update_state_logic(State.COLLECTING)
    deadline = time.monotonic() + 24
    while not controller.active and controller.job and time.monotonic() < deadline:
        pump(ui, .2)
    recovered = controller.renderer
    assert controller.active and recovered is not stage and recovered.is_attached
    assert recovered.state == State.COLLECTING.name and not controller.fallback._after_id
    assert assistant.audio_player.prefer_low_latency and not errors
    recovered.last_error = 'repeat failure'
    pump(ui, .6)
    assert not controller.active and controller.job is None and recovered.closed.is_set()
    assert controller.fallback._current_state == State.COLLECTING and not errors


@pytest.mark.parametrize('quota_mode',['zero','error'])
def test_music_is_attached_when_html_is_unavailable(native_ui,quota_mode):
    ui,assistant,errors=native_ui
    assistant.whiteboard_manager.html_daily_minutes=0
    html_budget = ui._budgets['html']
    music_budget = ui._budgets['music']
    if quota_mode == 'error': ui._quota_failed.add('html')
    else: html_budget.limit = 0
    ui.open_music()
    deadline=time.monotonic()+18
    while not ui.music_renderer.is_attached and time.monotonic()<deadline:pump(ui,.2)
    assert ui.music_renderer.is_attached,ui.music_renderer.last_error
    assert ui.board_visible and assistant.whiteboard_manager.get_active()['content_type']=='music'
    assert ui.quota_row.winfo_ismapped()
    before = html_budget.used
    remaining = music_budget.remaining
    pump(ui, 1.5)
    assert html_budget.used == before
    assert music_budget.remaining < remaining
    assert ui.quota_label.cget('text') != '30:00'
    textbox=ui.input._textbox
    textbox.event_generate('<Button-1>',x=20,y=20);textbox.event_generate('<ButtonRelease-1>',x=20,y=20)
    pump(ui)
    assert ui.focus_get() is textbox
    identifier=assistant.whiteboard_manager.get_active()['content_id']
    assistant.whiteboard_manager.hide(identifier)
    ui._render_whiteboard_state(assistant.whiteboard_manager.get_active())
    pump(ui)
    assert not ui.music_renderer.is_active
    assert ui.music_manager.player_status()['status']=='renderer_unavailable'
    remaining = music_budget.remaining
    pump(ui, .5)
    assert music_budget.remaining == remaining
    assistant.whiteboard_manager.restore(identifier)
    ui._render_whiteboard_state(assistant.whiteboard_manager.get_active())
    deadline=time.monotonic()+18
    while not ui.music_renderer.is_attached and time.monotonic()<deadline:pump(ui,.2)
    assert ui.music_renderer.is_attached
    music_budget.limit = music_budget.used
    ui.tick()
    assert assistant.whiteboard_manager.get_active() is None and not ui.board_visible
    assert not ui.music_renderer.is_active and not errors


def test_music_agent_commands_and_same_track_selection_pause_native_audio(native_ui,tmp_path):
    from math import sin
    import struct
    from uuid import uuid4
    ui,assistant,errors=native_ui
    path=tmp_path/'tone.wav'
    with wave.open(str(path),'wb') as stream:
        stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(8000)
        stream.writeframes(b''.join(struct.pack('<h',int(500*sin(i*.1))) for i in range(8000))*12)
    manager=ui.music_manager
    track=manager.publish(path,{'title':'Temporary native test','genre_ids':['classical']})
    ui.music_renderer.toggle_muted()  # exercise native playback without audible test tones
    ui.open_music()
    def until(predicate,timeout=15):
        deadline=time.monotonic()+timeout
        while not predicate() and time.monotonic()<deadline:pump(ui,.1)
        assert predicate()
    until(lambda:ui.music_renderer.is_attached and manager.player_status().get('renderer_ready'))
    def send(action,**fields):
        state=manager.player_status()
        result=manager.control(dict(request_id=uuid4().hex,content_id=state['content_id'],
            expected_revision=state['revision'],action=action,**fields),allow_select=True)
        assert result['status']=='accepted',result
        def applied():
            with manager.connect() as db:
                row=db.execute('SELECT state FROM commands WHERE id=?',(result['command_id'],)).fetchone()
                return row[0]=='applied'
        until(applied)
    send('set-volume',volume=.15)
    assert manager.player_status()['volume']==.15
    send('play',track_id=track['track_id'])
    assert manager.player_status()['playback_state']=='playing'
    send('select',track_id=track['track_id'])
    position=manager.player_status()['position_seconds']
    pump(ui,1.3)
    state=manager.player_status()
    assert state['playback_state']=='paused' and abs(state['position_seconds']-position)<.2
    assert state['volume']==.15 and not errors


def test_fullscreen_shortcuts_when_edge_is_foreground(native_ui):
    from pynput import keyboard

    ui, _, errors = native_ui
    ui.open_music()
    renderer = ui.music_renderer
    deadline = time.monotonic() + 15
    while not renderer.is_attached and time.monotonic() < deadline:
        pump(ui, .1)
    assert renderer.is_attached, renderer.last_error
    assert renderer.focus() and ui._keyboard_guard_in_scope()

    keys = keyboard.Controller()
    keys.tap(keyboard.Key.f11)
    pump(ui, .25)
    assert renderer.is_attached and not ui._is_closing()
    assert ui.attributes('-fullscreen')

    with keys.pressed(keyboard.Key.alt):
        keys.tap(keyboard.Key.f4)
    pump(ui, .5)
    assert ui._is_closing() and not renderer.is_active and not errors


@pytest.mark.parametrize('content_type', [None, 'markdown', 'html'])
def test_composer_accepts_keyboard_input_after_click(native_ui, content_type):
    ui, assistant, errors = native_ui
    pump(ui)
    manager = assistant.whiteboard_manager
    if content_type == 'markdown':
        manager.show_markdown({'markdown': '# Input check'})
    elif content_type == 'html':
        page = manager.apps_root / 'composer-check.html'
        page.write_text('<!doctype html><h1>Input check</h1>', encoding='utf-8')
        manager.show_html({'html_path': str(page)})
    if content_type:
        ui._render_whiteboard_state(manager.get_active())
        pump(ui)
    if content_type == 'html':
        deadline = time.monotonic() + 15
        while not ui.html_whiteboard_renderer.is_attached and time.monotonic() < deadline:
            pump(ui, .2)
        assert ui.html_whiteboard_renderer.is_attached
        assert ui.html_whiteboard_renderer.focus()
        pump(ui)
    textbox = ui.input._textbox
    textbox.event_generate('<Button-1>', x=20, y=20)
    textbox.event_generate('<ButtonRelease-1>', x=20, y=20)
    pump(ui)
    assert ui.focus_get() is textbox
    textbox.event_generate('<KeyPress>', keysym='a')
    textbox.event_generate('<KeyPress>', keysym='b')
    textbox.event_generate('<Return>')
    textbox.event_generate('<KeyPress>', keysym='c')
    pump(ui)
    assert ui.input.get('1.0', 'end-1c') == 'ab\nc'
    assistant.send_text_message.assert_not_called()
    textbox.event_generate('<Control-Return>')
    pump(ui)
    assistant.send_text_message.assert_called_once_with('ab\nc')
    assert ui.input.get('1.0', 'end-1c') == ''
    if content_type == 'html':
        assert ui.html_whiteboard_renderer.focus()
        pump(ui)
        assert ui.focus_get() is not textbox
        textbox.event_generate('<Button-1>', x=20, y=20)
        pump(ui)
        assert ui.focus_get() is textbox
    assert not errors


@pytest.mark.parametrize('content_type', ['music', 'html'])
@pytest.mark.parametrize('use_bopomofo', [False, pytest.param(True, marks=pytest.mark.skipif(
    os.environ.get('AI_GOVERNESS_BOPOMOFO_TESTS') != '1', reason='Requires active Microsoft Bopomofo in Chinese mode'))])
def test_native_clicks_switch_keyboard_input_between_chat_and_board(native_ui, monkeypatch, content_type, use_bopomofo):
    import ctypes
    from ctypes import wintypes
    import tkinter as tk
    from urllib.parse import urlsplit

    from pynput import keyboard, mouse
    from ui import html_whiteboard, music_player_renderer
    from ui.embedded_html import GA_ROOTOWNER

    ui, assistant, errors = native_ui
    board = assistant.whiteboard_manager
    observed = {}
    selector = '#query' if content_type == 'music' else '#field, #notes, #editable, #game'
    probe = """<script>
        let reportTimer;
        function reportFields() {
            clearTimeout(reportTimer);
            reportTimer = setTimeout(snapshotFields, 35);
        }
        function snapshotFields() {
            const fields = [...document.querySelectorAll(SELECTOR)].map(field => {
                const rect = field.getBoundingClientRect();
                return [field.id, {
                    x: Math.round((rect.left + rect.width / 2) * devicePixelRatio),
                    y: Math.round((rect.top + rect.height / 2) * devicePixelRatio),
                    value: field.value ?? field.textContent
                }];
            });
            fetch('/__focus_test', {method: 'POST', body: JSON.stringify(Object.fromEntries(fields))});
        }
        window.addEventListener('load', reportFields);
        window.addEventListener('resize', reportFields);
        document.addEventListener('input', reportFields, true);
        document.addEventListener('keyup', reportFields, true);
        </script>""".replace('SELECTOR', json.dumps(selector))

    inject = html_whiteboard.inject_audio_bridge
    monkeypatch.setattr(html_whiteboard, 'inject_audio_bridge', lambda html, **kw: inject(html, **kw) + probe)
    monkeypatch.setattr(music_player_renderer, 'inject_audio_bridge', lambda html, **kw: inject(html, **kw) + probe)
    handler = html_whiteboard._WhiteboardRequestHandler
    post = handler.do_POST

    def record_fields(request):
        if urlsplit(request.path).path != '/__focus_test':
            return post(request)
        observed.update(json.loads(request.rfile.read(int(request.headers['Content-Length']))))
        request._send_headers(204, 'text/plain', 0)

    monkeypatch.setattr(handler, 'do_POST', record_fields)
    music_post = music_player_renderer.MusicRequestHandler.do_POST
    monkeypatch.setattr(music_player_renderer.MusicRequestHandler, 'do_POST',
        lambda request: record_fields(request) if request.path == '/__focus_test' else music_post(request))

    api = ctypes.windll.user32
    api.WindowFromPoint.argtypes, api.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    api.GetForegroundWindow.restype = wintypes.HWND
    api.GetAncestor.argtypes, api.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    api.IsChild.argtypes, api.IsChild.restype = [wintypes.HWND, wintypes.HWND], wintypes.BOOL
    pointer, keys = mouse.Controller(), keyboard.Controller()

    def click(x, y, expected_hwnd):
        hwnd = api.WindowFromPoint(wintypes.POINT(x, y))
        assert hwnd == expected_hwnd or api.IsChild(expected_hwnd, hwnd)
        pointer.position = x, y
        pointer.click(mouse.Button.left)

    def type_at_focus(text):
        assert api.GetAncestor(api.GetForegroundWindow(), GA_ROOTOWNER) == ui._native_root
        if use_bopomofo:
            for vk in map(ord, 'SU3'):  # ㄋㄧˇ
                keys.tap(keyboard.KeyCode.from_vk(vk))
                pump(ui, .1)
            keys.tap(keyboard.Key.enter)
            pump(ui, .3)
        else:
            keys.type(text)
            pump(ui, .2)
        return {'你', '妳', '擬', '妮', '倪', '旎', '伱'} if use_bopomofo else {text}

    def check_insertion(actual, allowed, *, before='', after=''):
        assert actual.startswith(before) and actual.endswith(after)
        assert len(actual) == len(before) + 1 + len(after)
        assert actual[len(before)] in allowed, ascii(actual)
        return actual

    def chat_value():
        return ui.input.get('1.0', 'end-1c')

    def click_field(renderer, field):
        rect = observed[field]
        viewport = renderer._client_screen_rect(renderer._viewport_api(), renderer._find_input_window(renderer._hwnd))
        click(viewport.left + rect['x'], viewport.top + rect['y'], renderer._hwnd)
        pump(ui, .15)

    def wait_for_attach(renderer, fields):
        deadline = time.monotonic() + 15
        while not (renderer.is_attached and all(field in observed for field in fields)) and time.monotonic() < deadline:
            pump(ui, .1)
        assert renderer.is_attached, renderer.last_error
        assert all(field in observed for field in fields)

    ui.lift()
    ui.focus_force()
    pump(ui)
    textbox = ui.input._textbox
    chat_position = textbox.winfo_rootx() + 20, textbox.winfo_rooty() + 20
    pointer_before = pointer.position
    try:
        click(*chat_position, textbox.winfo_id())
        pump(ui, .15)
        allowed = type_at_focus('右')
        expected_chat = check_insertion(chat_value(), allowed)
        if content_type == 'music':
            ui.open_music()
            renderer = ui.music_renderer
            fields = ['query'] * 3
        else:
            page = board.apps_root / 'focus-check.html'
            page.write_text('''<!doctype html><input id="field"><p><textarea id="notes"></textarea></p>
                <p id="editable" contenteditable style="width:150px;height:30px"></p>
                <div id="game" tabindex="0" style="width:300px;height:50px"></div>
                <script>
                    const game = document.querySelector('#game');
                    for (const type of ['keydown', 'keyup']) {
                        game.addEventListener(type, event => {
                            if (event.isTrusted) game.textContent += `${event.type}:${event.code} `;
                        });
                    }
                </script>''', encoding='utf-8')
            board.show_html({'html_path': str(page)})
            ui._render_whiteboard_state(board.get_active())
            renderer = ui.html_whiteboard_renderer
            fields = ['field', 'notes', 'editable']
        wait_for_attach(renderer, fields)
        pump(ui, .3)
        allowed = type_at_focus('側')
        expected_chat = check_insertion(chat_value(), allowed, before=expected_chat)
        values = dict.fromkeys(fields, '')
        for index, field in enumerate(fields):
            click_field(renderer, field)
            keys.press(keyboard.Key.ctrl)
            try:
                keys.tap(keyboard.KeyCode.from_vk(ord('A')))
            finally:
                keys.release(keyboard.Key.ctrl)
            if use_bopomofo and index == 0:
                keys.tap(keyboard.KeyCode.from_vk(ord('S')))
                pump(ui, .15)
                keys.tap(keyboard.Key.esc)
                pump(ui, .15)
                assert observed[field]['value'] == ''
            allowed = type_at_focus(('左', '中', '末')[index])
            typed = check_insertion(observed[field]['value'], allowed)
            keys.tap(keyboard.Key.left)
            pump(ui, .1)
            allowed = type_at_focus('字')
            values[field] = check_insertion(observed[field]['value'], allowed, after=typed)
            assert {key: observed[key]['value'] for key in values} == values
            assert chat_value() == expected_chat
            if index == 1:  # A click in the right pane also selects the composer.
                header = ui.chat_header_holder
                click(header.winfo_rootx() + 10, header.winfo_rooty() + 10, header.winfo_id())
            else:
                click(*chat_position, textbox.winfo_id())
            pump(ui, .15)
            keys.tap(keyboard.Key.end)
            allowed = type_at_focus('字')
            expected_chat = check_insertion(chat_value(), allowed, before=expected_chat)
            assert {key: observed[key]['value'] for key in values} == values

        if not use_bopomofo:
            observed.clear()
            ui._reload_whiteboard_html()
            wait_for_attach(renderer, fields)
            allowed = type_at_focus('續')
            expected_chat = check_insertion(chat_value(), allowed, before=expected_chat)

        if content_type == 'html':
            from core.state_machine import State

            if not use_bopomofo:
                ui._toggle_schedule_panel()
                pump(ui, .3)
                title = next(widget._entry for widget in ui.schedule_form.winfo_children()
                             if isinstance(getattr(widget, '_entry', None), tk.Entry)
                             and str(widget._entry.cget('textvariable')) == str(ui.schedule_title_var))
                click(title.winfo_rootx() + 20, title.winfo_rooty() + 10, title.winfo_id())
                pump(ui, .15)
                keys.type('排')
                pump(ui, .2)
                assert ui.schedule_title_var.get() == '排'
                assert chat_value() == expected_chat
                ui._toggle_schedule_panel()
                pump(ui, .2)

            click_field(renderer, 'game')
            ui._update_state_logic(State.SPEAKING)
            ui._update_state_logic(State.IDLE_LISTEN)
            keys.tap(keyboard.KeyCode.from_vk(ord('W')))
            keys.tap(keyboard.Key.space)
            keys.tap(keyboard.Key.left)
            pump(ui, .25)
            assert observed['game']['value'].split() == [
                'keydown:KeyW', 'keyup:KeyW', 'keydown:Space', 'keyup:Space',
                'keydown:ArrowLeft', 'keyup:ArrowLeft',
            ]
        else:
            click_field(renderer, 'query')
        ui.hide_board()
        assert ui.focus_get() is ui.stage
        keys.type('停')
        pump(ui, .2)
        assert chat_value() == expected_chat
        assistant.send_text_message.assert_not_called()
    finally:
        pointer.position = pointer_before
    assert not errors


def test_production_layout_fullscreen_scrolling_hide_restore_and_queue(native_ui):
    ui, assistant, errors = native_ui
    pump(ui)
    host = ui._fullscreen_host
    assert host.window_bounds() == host.monitor_bounds()
    assert ui._screen_guard_proc and ui._keyboard_hook_handle
    manager = assistant.whiteboard_manager
    result = manager.show_markdown({'markdown': '# Document\n\n' + '\n\n'.join(f'Long paragraph {i}' for i in range(80))})
    assert result['status'] == 'shown'
    ui._render_whiteboard_state(manager.get_active())
    pump(ui)
    assert ui.whiteboard_body.winfo_height() > 1
    document = ui.whiteboard_markdown_renderer.widget
    assert document.winfo_height() > ui.board_body.winfo_height() * .9
    assert document._textbox.yview()[1] < 1
    assert ui.input_monitor._activity_paused
    ui.hide_board()
    assert not ui.board_visible and not ui.input_monitor._activity_paused
    assert manager.status()['hidden'] is True
    assert ui.restore_button.place_info()['anchor'] == 'sw'
    ui.restore_board()
    assert ui.whiteboard_markdown_renderer.widget is document
    assert manager.status()['hidden'] is False
    ui.close_board()
    ui.input.insert('1.0', '\n'.join(f'Line {i}' for i in range(30)))
    pump(ui)
    assert ui.input._textbox.yview()[1] < 1
    assistant.audio_player.is_playing = True
    ui.send()
    pump(ui)
    assert len(ui.pending) == 1
    assert ui.queue_frame.winfo_height()/ui.queue_frame._get_widget_scaling() < 170
    assistant.send_text_message.assert_not_called()
    assistant.audio_player.is_playing = False
    ui.dispatch()
    assistant.send_text_message.assert_called_once()
    assert not ui.pending
    assert not errors


def test_real_embedded_html_hide_restore_expiry_and_markdown(native_ui):
    ui, assistant, errors = native_ui
    manager = assistant.whiteboard_manager
    page = manager.apps_root / 'native-check.html'
    page.write_text('<!doctype html><html><body><h1>Native whiteboard</h1><button onclick="this.textContent=\'OK\'">Check</button></body></html>', encoding='utf-8')
    assert manager.show_html({'html_path': str(page)})['status'] == 'shown'
    ui._render_whiteboard_state(manager.get_active())
    deadline = time.monotonic()+15
    while not ui.html_whiteboard_renderer.is_attached and time.monotonic() < deadline:
        pump(ui, .2)
    assert ui.html_whiteboard_renderer.is_attached, ui.html_whiteboard_renderer.last_error
    assert ui.input_monitor._activity_paused
    budget = ui._budgets['html']
    before = budget.remaining
    pump(ui, 1.2)
    assert budget.remaining < before
    ui.hide_board()
    hidden = budget.remaining
    pump(ui, .5)
    assert budget.remaining == hidden
    assert not ui.html_whiteboard_renderer.is_active
    ui.restore_board()
    deadline = time.monotonic()+15
    while not ui.html_whiteboard_renderer.is_attached and time.monotonic() < deadline:
        pump(ui, .2)
    assert ui.html_whiteboard_renderer.is_attached
    budget.limit = budget.used
    ui.tick()
    assert manager.get_active() is None and not ui.board_visible
    assert manager.show_markdown({'markdown': '# Still readable'})['status'] == 'shown'
    ui._render_whiteboard_state(manager.get_active())
    assert ui.board_visible
    assert not errors


@pytest.mark.parametrize('content_type', ['markdown', 'image', 'html'])
def test_whiteboard_content_survives_native_ui_restart(native_ui, content_type):
    from PIL import Image
    from core.whiteboard_manager import WhiteboardManager
    from ui.session_window import VoiceAssistantUI
    ui, assistant, errors = native_ui
    manager = assistant.whiteboard_manager
    if content_type == 'markdown':
        result = manager.show_markdown({'markdown': '# Retained document\n\nSame content after restart.'})
    elif content_type == 'image':
        source = manager.payload_root / 'retained.png'
        Image.new('RGB', (320, 180), '#315E91').save(source)
        result = manager.show_image({'image_path': str(source)})
    else:
        source = manager.apps_root / 'retained.html'
        source.write_text('<!doctype html><h1>Retained HTML</h1>', encoding='utf-8')
        result = manager.show_html({'html_path': str(source)})
    assert result['status'] == 'shown'
    state = manager.get_active()
    ui._render_whiteboard_state(state)
    if content_type == 'html':
        deadline = time.monotonic()+18
        while not ui.html_whiteboard_renderer.is_attached and time.monotonic() < deadline:
            pump(ui, .2)
        assert ui.html_whiteboard_renderer.is_attached
        pump(ui, .7)
    session = ui.session
    ui._close_session()
    assert manager.get_active() == state  # Closing a session is not closing its board.
    used = json.loads((manager.state_dir / 'html-usage.json').read_text())['used_seconds']
    assistant.whiteboard_manager = WhiteboardManager(manager.app_dir)
    assert assistant.whiteboard_manager.get_active() == state
    reopened = VoiceAssistantUI(assistant, session)
    reopened.report_callback_exception = lambda typ, value, trace: errors.append((typ.__name__, str(value)))
    try:
        reopened.update()
        pump(reopened, .6)  # The normal state-file poll restores the board.
        assert reopened.board_visible and reopened._whiteboard_current_state == state
        assert reopened._budgets['html'].used >= used
        if content_type == 'html':
            deadline = time.monotonic()+18
            while not reopened.html_whiteboard_renderer.is_attached and time.monotonic() < deadline:
                pump(reopened, .2)
            assert reopened.html_whiteboard_renderer.is_attached
        elif content_type == 'markdown':
            assert 'Retained document' in reopened.whiteboard_markdown_renderer.widget.get('1.0', 'end')
        else:
            assert reopened._whiteboard_image_ref is not None
        assert not errors
    finally:
        reopened._close_session()


def test_partial_markdown_failure_releases_widget_and_timers(native_ui):
    ui, assistant, errors = native_ui
    manager = assistant.whiteboard_manager
    assert manager.show_markdown({'markdown': '# Render failure fixture'})['status'] == 'shown'
    with patch('ctk_markdown.CTkMarkdown.set_markdown', side_effect=ValueError('parse failure')):
        ui._render_whiteboard_state(manager.get_active())
    pump(ui, .6)
    assert len(ui.board_body.winfo_children()) == 1
    assert ui.whiteboard_markdown_renderer.widget.winfo_height() > ui.board_body.winfo_height() * .9
    ui.close_board()
    pump(ui, .6)
    assert not errors


def test_startup_draft_is_frozen_during_preparation():
    from config import config
    from ui.startup_window import StartupWindow
    settings = json.loads(Path(config.default_path).read_text(encoding='utf-8'))
    with patch.object(config, 'snapshot', return_value=settings):
        window = StartupWindow(MagicMock())
    errors = []
    window.report_callback_exception = lambda typ, value, trace: errors.append((typ.__name__, str(value)))
    try:
        window.update()
        view = window.view
        view.navigate(4)
        view.advance()  # Missing query returns to the first page without poisoning retry.
        assert view.step == 0 and not view.preparing
        view.set_preparing(True)
        view.navigate(3)
        view.advance()
        view.query()
        assert view.step == 0 and view.query_thread is None
        assert view.next.cget('state') == 'disabled'
        assert view.previous.cget('state') == 'disabled'
        assert all(control.cget('state') == 'disabled' for control in view.nav_buttons)
        view.set_preparing(False)
        assert view.next.cget('state') == 'normal'
        assert view.previous.cget('state') == 'disabled'  # First-page disabled state is retained.
        view.navigate(4)
        assert view.step == 4
        assert not errors
    finally:
        window._destroy_owned()
