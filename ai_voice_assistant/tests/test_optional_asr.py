"""Startup regression tests. Never start a device, service or model download."""
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import MagicMock

import pytest

from core import assistant
from utils.startup_diagnostics import is_windows_app_control_block


def test_entrypoint_import_does_not_request_optional_native_asr():
    script = """
import sys
class RejectNativeASR:
    def find_spec(self, fullname, *args):
        if fullname in {'torch', 'faster_whisper', 'ctranslate2', 'sherpa_onnx'}:
            raise AssertionError(fullname)
sys.meta_path.insert(0, RejectNativeASR())
import main
from core.assistant import VoiceAssistant
from ui.session_window import VoiceAssistantUI
"""
    subprocess.run([sys.executable, '-B', '-c', script], check=True,
                   cwd=Path(__file__).resolve().parents[1], timeout=30)


@pytest.fixture
def settings(monkeypatch):
    data = json.loads(Path(assistant.config.default_path).read_bytes())
    data['interaction'].update(voice_input=True, voice_output=True)
    data['whisper'].update(backend='local', local_profile='standard')
    monkeypatch.setattr(assistant.config, '_config', data)
    monkeypatch.setattr('utils.audio_devices.resolve_audio_device', MagicMock())
    for name in ('AudioPlayer', 'AudioCapture', 'WakeWordDetector',
                 'WhisperAudioArchive', 'ScheduleManager', 'WhiteboardManager',
                 'create_llm_client', 'create_tts_engine'):
        monkeypatch.setattr(assistant, name, MagicMock())
    for name in ('_create_voice_activity_detector', '_create_speaker_recognizer'):
        monkeypatch.setattr(assistant.VoiceAssistant, name, MagicMock())
    return data


def prepare_and_start(app, monkeypatch):
    # Exercise the production startup gates with no loop, network, devices or polling.
    for name in ('_ensure_async_loop', '_bootstrap_schedule_tool', '_bootstrap_whiteboard_tool',
                 '_warm_up_llm', 'apply_heartbeat_settings', 'apply_schedule_settings'):
        monkeypatch.setattr(app, name, MagicMock())
    monkeypatch.setattr(app, '_submit_coroutine', lambda coro: coro.close())
    status = []
    app.prepare_for_gui(status.append)
    app.start()
    assert app.can_accept_text_message()
    assert app.voice_paused and not app.voice_input_enabled
    assert app.perception_thread is None
    app.capture.start.assert_not_called()
    app.audio_player.start.assert_called_once()
    assert app.voice_output_enabled and not app.output_muted
    return status


def test_text_session_skips_recognition(settings, monkeypatch):
    settings['interaction']['voice_input'] = False
    monkeypatch.setattr(assistant, 'BackgroundTranscriber', MagicMock())
    app = assistant.VoiceAssistant()
    status = prepare_and_start(app, monkeypatch)
    assert not any('Whisper' in message for message in status)
    assert app.voice_input_unavailable_reason is None
    for component in (app._create_voice_activity_detector, assistant.BackgroundTranscriber,
                      assistant.WakeWordDetector, app._create_speaker_recognizer):
        component.assert_not_called()


@pytest.mark.parametrize('stage', ['vad', 'whisper'])
def test_blocked_voice_only_disables_input_for_current_session(settings, monkeypatch, stage):
    if stage == 'vad':
        error = OSError('private details')
        error.winerror = 4551
        assistant.VoiceAssistant._create_voice_activity_detector.side_effect = error
        monkeypatch.setattr(assistant, 'BackgroundTranscriber', MagicMock())
    else:
        # Use the real BackgroundTranscriber thread, including its error handoff.
        model = MagicMock(side_effect=ImportError('private details: 應用程式控制原則已封鎖這個檔案。'))
        monkeypatch.setattr('core.transcriber._create_whisper_model', model)
    app = assistant.VoiceAssistant()
    worker = app.transcriber
    status = prepare_and_start(app, monkeypatch)
    if stage == 'vad':
        assistant.BackgroundTranscriber.assert_not_called()
    else:
        model.assert_called_once()
        assert worker._closed
    assert app.transcriber is app.vad is app.wake_word is app.speaker_recognizer is None
    assert settings['interaction']['voice_input'] is True
    assert any(app.voice_input_unavailable_reason in message and '文字輸入' in message for message in status)
    assert 'private details' not in app.voice_input_unavailable_reason


def test_unrelated_model_failure_still_aborts_startup():
    app = assistant.VoiceAssistant.__new__(assistant.VoiceAssistant)
    app.transcriber = MagicMock(load_error=RuntimeError('invalid model'))
    app.transcriber.wait_until_ready.return_value = False
    with pytest.raises(RuntimeError, match='invalid model'):
        app._wait_for_transcriber_ready()


def test_policy_detection_is_specific():
    assert is_windows_app_control_block(ImportError('An Application Control policy has blocked this file.'))
    assert is_windows_app_control_block(ImportError('此程式已由群組原則封鎖。'))
    assert not is_windows_app_control_block(ImportError('DLL load failed'))
    assert not is_windows_app_control_block(ValueError('invalid model: application control policy'))
