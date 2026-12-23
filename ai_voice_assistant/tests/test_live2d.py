"""CPU-only playback and loopback tests. No model, browser or sound device needed."""
import hashlib
from http.client import HTTPConnection
import json
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest
import sounddevice as sd

from core.audio_player import AudioPlayer, PlaybackChunk
from core.state_machine import State
from ui.live2d_controller import Live2DController, session_animator
from ui.live2d_renderer import Live2DRenderer, load_assets


def render(player, samples, delay=0):
    data = np.array(samples, dtype=np.int16)
    assert player.play(data)
    info = SimpleNamespace(currentTime=1., outputBufferDacTime=1. + delay)
    player._output_callback(np.empty((len(data), 1), dtype=np.int16), len(data), info, None)


def test_low_latency_device_fallback():
    player = AudioPlayer(blocksize=512, device=7)
    player.prefer_low_latency = True
    stream = Mock()
    with patch('core.audio_player.sd.OutputStream', side_effect=[sd.PortAudioError('unsupported'), stream]) as open_device:
        player.start()
        assert open_device.call_count == 2
        preferred, default = (call.kwargs for call in open_device.call_args_list)
        assert preferred == dict(default, latency='low')
        assert default['device'] == 7 and default['blocksize'] == 512
        stream.start.assert_called_once()
        player.stop()


@pytest.mark.parametrize('meter', [False, True])
def test_speaking_covers_last_audible_sample(meter):
    player = AudioPlayer(sample_rate=1000)
    player.enable_output_levels(meter)
    with patch('core.audio_player.time.monotonic', return_value=10.) as clock:
        render(player, [8192] * 20, delay=.21)
        clock.return_value = 10.22
        assert player.is_playing
        if meter:
            assert player.output_level()[0] == .25
        clock.return_value = 10.231
        assert not player.is_playing
        render(player, [8192] * 20, delay=.21)
        player.interrupt()
        assert not player.is_playing
        clock.return_value = 10.45
        assert player.output_level()[0] == 0


def test_display_budget_cannot_predict_unbuffered_audio():
    player = AudioPlayer(sample_rate=1000)
    player.enable_output_levels(True)
    with patch('core.audio_player.time.monotonic', return_value=10.) as clock:
        render(player, [8192] * 20 + [0] * 20)
        assert player.output_level(display_latency=.030)[0] == .25
        render(player, [16384] * 20, delay=.2)
        clock.return_value = 10.16
        assert player.output_level(display_latency=.030)[0] == 0
        clock.return_value = 10.18
        assert player.output_level()[0] == 0
        assert player.output_level(display_latency=.030)[0] == .5
        player.interrupt()
        assert player.output_level(display_latency=.030)[0] == 0


def test_cancelled_first_slice_preserves_the_deadline_of_later_audio():
    player = AudioPlayer(sample_rate=1000)
    cancel = threading.Event()
    assert player.play(PlaybackChunk(np.full(20, 8192, dtype=np.int16), cancel_signal=cancel))
    assert player.play(np.full(21, 8192, dtype=np.int16))
    out = np.empty((41, 1), dtype=np.int16)

    def cancel_after_copying_second_slice(_metadata, count):
        if count == 21:
            cancel.set()

    with patch.object(player, '_advance_playback_progress', side_effect=cancel_after_copying_second_slice), \
            patch('core.audio_player.time.monotonic', return_value=10.) as clock:
        player._output_callback(out, len(out), None, None)
        assert np.all(out[:20] == 0) and np.all(out[20:] == 8192)
        clock.return_value = 10.03
        assert player.is_playing
        clock.return_value = 10.05
        assert not player.is_playing


def test_levels_use_dac_time_and_actual_silence():
    player = AudioPlayer(sample_rate=1000)
    with patch('core.audio_player.time.monotonic', return_value=5.) as clock:
        render(player, [16384] * 20)
        assert player.output_level()[0] == 0
        player.enable_output_levels(True)
        render(player, [-16384] * 20 + [0] * 20 + [8192] * 3, .1)
        for seconds, expected in [(5.01, 0), (5.11, .5), (5.13, 0), (5.141, .25), (5.144, 0)]:
            clock.return_value = seconds
            assert player.output_level()[0] == pytest.approx(expected)


@pytest.mark.parametrize('cut', ['mute', 'interrupt', 'generation', 'stop', 'detach'])
def test_old_level_cannot_reopen_mouth(cut):
    player = AudioPlayer()
    player.enable_output_levels(True)
    with patch('core.audio_player.time.monotonic', return_value=10):
        render(player, [32767] * 1024)
        level, epoch = player.output_level()
        assert level > .99
        if cut == 'mute':
            player.set_muted(True)
            with patch.object(player, 'start'):
                player.set_muted(False)
        elif cut == 'interrupt':
            player.interrupt()
        elif cut == 'generation':
            player.set_response_generation(2)
        elif cut == 'stop':
            player.stop()
        else:
            player.enable_output_levels(False)
        level, current = player.output_level()
        assert level == 0
        if cut not in ('stop', 'detach'):
            assert epoch != current


def test_corrupt_asset_is_rejected(tmp_path):
    (tmp_path / 'index.html').write_bytes(b'tampered')
    files = {'index.html': hashlib.sha256(b'good').hexdigest()}
    (tmp_path / 'manifest.json').write_text(json.dumps({'revision': 'v3-r3', 'files': files}))
    digest = hashlib.sha256((tmp_path / 'manifest.json').read_bytes()).hexdigest()
    with patch('ui.live2d_renderer.MANIFEST_SHA256', digest):
        with pytest.raises(ValueError, match='Corrupt Live2D asset: index.html'):
            load_assets(tmp_path, 0)


def test_manifest_must_match_approved_stage(tmp_path):
    (tmp_path / 'manifest.json').write_text(json.dumps({'revision': 'v3-r3', 'files': {}}))
    with pytest.raises(ValueError, match='Corrupt Live2D asset: manifest.json'):
        load_assets(tmp_path, 0)


def test_stage_pins_match_installer():
    from pathlib import Path
    from ui.live2d_renderer import BACKGROUND_SHA256, MANIFEST_SHA256
    source = Path(__file__).resolve().parents[2] / 'live2d'
    lock = json.loads((source / 'stage4.lock.json').read_bytes())
    assert (MANIFEST_SHA256, BACKGROUND_SHA256) == (lock['manifestSHA256'], lock['background'])
    for name, digest in lock['character'].items():
        data = (source / 'character' / name).read_bytes()
        if name.endswith('.json'):
            data = data.replace(b'\r\n', b'\n')
        assert hashlib.sha256(data).hexdigest() == digest, name


def test_missing_package_keeps_image_animator(tmp_path):
    win = Mock(settings={'ui': {'live2d_enabled': True}})
    win.assistant.audio_player = AudioPlayer()
    with patch('ui.live2d_controller.PACKAGE', tmp_path):
        assert session_animator(win, tmp_path) is win.animator
    assert not win.assistant.audio_player.prefer_low_latency


def test_local_stage_only_serves_package_and_anonymous_levels(tmp_path):
    player = AudioPlayer()
    stage = Live2DRenderer(tmp_path, player, 0, None)
    with patch('ui.live2d_renderer.load_assets', return_value={'/': b'viewer'}):
        stage._start_server(tmp_path / 'manifest.json')
    port = stage._server.server_port
    local = {'Sec-Fetch-Site': 'same-origin'}
    def request(method, path, headers=None, expected=200):
        connection = HTTPConnection('127.0.0.1', port, timeout=2)
        try:
            connection.request(method, path, headers=headers or {})
            with connection.getresponse() as response:
                assert response.status == expected
                return response.readline()
        finally:
            connection.close()
    try:
        assert request('GET', '/') == b'viewer'
        request('GET', '/../config.local.json', expected=404)
        request('GET', '/', {'Host': 'other.example'}, 403)
        request('POST', '/failed', {'Origin': 'https://other.example'}, 403)
        request('GET', '/events', expected=403)
        stage.state = 'SPEAKING'
        event = request('GET', '/events', local)
        assert json.loads(event.removeprefix(b'data: ')) == dict(
            state='SPEAKING', paused=False, rms=0, epoch='0:0')
        request('POST', '/ready', local, 204)
        assert stage.heartbeat and not stage.last_error
    finally:
        stage.stop()
    assert stage.closed.is_set() and stage._server is None


def test_disabled_switch_and_failure_restore_images(tmp_path):
    win = Mock(settings={'ui': {'live2d_enabled': False}}, board_visible=False)
    win._is_closing.return_value = False
    win.assistant.audio_player = AudioPlayer()
    fallback = win.animator
    fallback.image_size = (500, 500)
    assert session_animator(win, tmp_path) is fallback
    animator = Live2DController(win, tmp_path, win.assistant.audio_player, fallback)
    animator.active = True
    stage = animator.renderer = Mock(last_error='WebGL')
    animator.frame = Mock()
    animator.set_state(State.SPEAKING)
    animator.set_image_size(420, 370)
    fallback.set_state.assert_not_called()
    animator._tick()
    stage.stop.assert_called_once()
    fallback.set_image_size.assert_called_once_with(420, 370)
    fallback.set_state.assert_called_once_with(State.SPEAKING)
    fallback.start.assert_called_once()
    animator.destroy()
    stage.stop.assert_called_once()
