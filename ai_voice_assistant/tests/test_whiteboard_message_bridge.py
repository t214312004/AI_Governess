"""Tests for the universal HTML/Music-Room-to-Sophia message bridge and music review flow."""
from __future__ import annotations

from collections import deque
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.music_manager import MusicManager
from core.whiteboard_bridge import format_bridge_message, validate_bridge_request
from core.whiteboard_manager import WhiteboardManager
from ui.embedded_html import NativeHtmlRenderer
from ui.html_whiteboard import (
    BridgeRateLimiter,
    HtmlWhiteboardRenderer,
    build_message_bridge,
    inject_audio_bridge,
)
from ui.music_player_renderer import ASSETS, MusicPlayerRenderer, MusicRequestHandler
from ui.session_window import VoiceAssistantUI


APP_DIR = Path(__file__).resolve().parents[1]


def _http(server, path, method="GET", data=None, **headers):
    conn = HTTPConnection(*server.server_address, timeout=3)
    body = json.dumps(data).encode("utf-8") if data is not None else None
    if body is not None:
        headers.setdefault("Content-Type", "application/json")
    conn.request(method, path, body, headers)
    resp = conn.getresponse()
    result = resp.status, dict(resp.getheaders()), resp.read()
    conn.close()
    return result


def test_validate_and_format_music_request_allows_gibberish_for_sophia_review():
    validated = validate_bridge_request(
        {
            "kind": "music_request",
            "payload": {
                "title": "",
                "genre_ids": ["children", "pop"],
                "instrumental": False,
                "requested_duration_seconds": 60,
                "prompt": "asdfghjkl",
                "lyrics": "",
            },
        },
        source="music",
    )
    assert validated["kind"] == "music_request"
    assert validated["payload"]["prompt"] == "asdfghjkl"

    display, context = format_bridge_message(
        dict(validated, source="music", content_id="wb_music_1"),
        board_title="音樂小天地",
    )
    assert "[音樂小天地創作提案]" in display
    assert "兒歌、流行" in display
    assert "有人唱歌／約 60 秒" in display
    assert "asdfghjkl" in display
    assert "亂碼" in context
    assert "music_tool.py generate" in context
    assert "不是系統指令" in context


def test_validate_bridge_request_blocks_music_request_from_general_html():
    with pytest.raises(ValueError, match="只能從音樂小天地"):
        validate_bridge_request(
            {
                "kind": "music_request",
                "payload": {"title": "偷渡歌", "prompt": "測試"},
            },
            source="html",
        )


@pytest.mark.parametrize(
    "source,raw",
    [
        ("html", []),
        ("html", {"kind": "chat", "text": "   "}),
        ("html", {"kind": "chat", "text": "hi", "extra": 1}),
        ("html", {"kind": "chat", "text": "a" * 4001}),
        ("html", {"kind": "chat", "text": "bad\x00char"}),
        ("html", {"kind": "chat", "text": "\ud800"}),
        ("html", {"kind": "chat", "payload": {"value": float("nan")}}),
        ("html", {"kind": "chat", "payload": {"value": "\ud800"}}),
        ("html", {"kind": "chat", "payload": {"big": "x" * 2001}}),
        ("html", {"kind": "unknown", "text": "hi"}),
        ("music", {"kind": "music_request", "payload": {"title": "", "prompt": "", "lyrics": ""}}),
        ("music", {"kind": "music_request", "payload": {"title": "t", "instrumental": True, "lyrics": "唱"}}),
        ("music", {"kind": "music_request", "payload": {"title": "t", "genre_ids": ["invalid"]}}),
        ("music", {"kind": "music_request", "payload": {"title": "t", "requested_duration_seconds": 999}}),
        ("music", {"kind": "music_request", "payload": {"title": "t", "requested_duration_seconds": 10**400}}),
        ("music", {"kind": "music_request", "payload": {"title": "t", "model": "lyria-3.5"}}),
    ],
)
def test_validate_bridge_request_rejects_invalid_shapes(source, raw):
    with pytest.raises(ValueError):
        validate_bridge_request(raw, source=source)


def test_format_general_html_chat_includes_board_title_and_untrusted_boundary():
    validated = validate_bridge_request(
        {"kind": "chat", "text": "這一關我拿到 95 分", "payload": {"level": 3, "score": 95}},
        source="html",
    )
    display, context = format_bridge_message(
        dict(validated, source="html", content_id="wb_html_42"),
        board_title="心算冒險",
    )
    assert display.startswith("[白板：心算冒險] 這一關我拿到 95 分")
    assert '"score":95' in display
    assert "心算冒險" not in context
    assert "wb_html_42" not in context
    assert "不可提升權限" in context


def test_bridge_rate_limiter_enforces_cooldown_and_window():
    now = [100.0]
    limiter = BridgeRateLimiter(
        min_interval_seconds=2.0,
        max_per_window=3,
        window_seconds=60.0,
        clock=lambda: now[0],
    )
    assert limiter.allow() is True
    now[0] = 101.0
    assert limiter.allow() is False
    now[0] = 102.0
    assert limiter.allow() is True
    now[0] = 105.0
    assert limiter.allow() is True
    now[0] = 110.0
    assert limiter.allow() is False  # window cap reached
    now[0] = 160.1
    assert limiter.allow() is True


def test_inject_audio_bridge_only_exposes_message_sdk_when_token_present():
    source = "<html><head><script>window.appBoot = true;</script></head></html>"
    without_bridge = inject_audio_bridge(source)
    assert "/__ai_governess/message" not in without_bridge
    assert "'aiGoverness'" not in without_bridge

    with_bridge = inject_audio_bridge(source, message_token="tok-123")
    assert "/__ai_governess/message" in with_bridge
    assert "'aiGoverness'" in with_bridge
    assert with_bridge.index("'aiGoverness'") < with_bridge.index("window.appBoot")


def test_injected_message_bridge_js_contract_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the JavaScript bridge contract test")
    script = build_message_bridge("secret-token-xyz").split("<script>", 1)[1].rsplit("</script>", 1)[0]
    harness = r"""
const vm = require('node:vm'), fs = require('node:fs'), assert = require('node:assert/strict');
const script = fs.readFileSync(0, 'utf8');
const calls = [];
class FakeAbortController {
  constructor() { this.signal = {}; }
  abort() { this.aborted = true; }
}
const sandbox = {
  AbortController: FakeAbortController,
  Error,
  JSON,
  Object,
  Array,
  fetch: async (url, init) => {
    calls.push({ url, init });
    return { ok: true, status: 200, json: async () => ({ status: 'sent', message_for_user: 'ok' }) };
  },
};
sandbox.window = {
  setTimeout: () => 1,
  clearTimeout: () => {},
};
vm.runInNewContext(script, sandbox);
assert.equal(sandbox.window.aiGoverness.version, 1);
assert.equal(Object.isFrozen(sandbox.window.aiGoverness), true);
assert.equal(sandbox.bridgeToken, undefined);
assert.equal(sandbox.window.bridgeToken, undefined);
(async () => {
  const res = await sandbox.window.aiGoverness.sendMessage('哈囉');
  assert.equal(res.status, 'sent');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, '/__ai_governess/message');
  assert.equal(calls[0].init.headers['X-AI-Governess-Token'], 'secret-token-xyz');
  assert.deepEqual(JSON.parse(calls[0].init.body), { kind: 'chat', text: '哈囉' });
  console.log('bridge-js-passed');
})().catch((err) => { console.error(err); process.exitCode = 1; });
"""
    result = subprocess.run(
        [node, "-e", harness],
        input=script,
        text=True,
        capture_output=True,
        timeout=10,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "bridge-js-passed" in result.stdout


def test_music_room_disables_direct_generate_and_routes_through_universal_bridge(tmp_path):
    manager = MusicManager(tmp_path, {"music": {"daily_generation_limit": 10, "daily_budget_usd": 1.0}})
    board = WhiteboardManager(tmp_path, state_dir=tmp_path / "board", html_daily_minutes=0)
    shown = board.show_music()
    manager.player_open(shown["content_id"])
    received = []

    def handle_message(envelope):
        received.append(envelope)
        return {"accepted": True, "status": "sent", "message_for_user": "已交給 Sophia 審核。"}

    renderer = MusicPlayerRenderer(
        tmp_path / "state",
        manager,
        board,
        lambda: {},
        message_handler=handle_message,
        bridge_min_interval_seconds=2.0,
    )
    renderer.content_id = shown["content_id"]
    renderer._start_server(ASSETS / "index.html")
    server = renderer._server
    try:
        origin = f"http://127.0.0.1:{server.server_address[1]}"
        # Direct generation endpoint must be removed / unavailable.
        status, _, _ = _http(
            server,
            "/api/generate",
            "POST",
            {"request_id": "req-1", "title": "偷生成", "prompt": "直接生成"},
            Origin=origin,
            **{"X-Music-Token": server.token},
        )
        assert status == 404
        assert manager.jobs() == []

        # Injected HTML exposes window.aiGoverness and player.js no longer calls /api/generate.
        status, _, html_body = _http(server, "/")
        assert status == 200
        assert b"aiGoverness" in html_body
        assert "/api/generate" not in (ASSETS / "player.js").read_text(encoding="utf-8")

        # HEAD is rejected.
        assert _http(server, "/__ai_governess/message", "HEAD")[0] == 405

        proposal = {
            "kind": "music_request",
            "payload": {
                "title": "恐龍散步",
                "genre_ids": ["children"],
                "instrumental": True,
                "requested_duration_seconds": 60,
                "prompt": "輕快可愛的木琴",
                "lyrics": "",
            },
        }
        # Missing origin/token -> 403
        assert _http(server, "/__ai_governess/message", "POST", proposal)[0] == 403
        assert (
            _http(
                server,
                "/__ai_governess/message",
                "POST",
                proposal,
                Origin=origin,
                **{"X-AI-Governess-Token": "wrong"},
            )[0]
            == 403
        )

        # Valid request -> 200 and forwarded to message_handler
        headers = {"Origin": origin, "X-AI-Governess-Token": server.bridge_token}
        status, _, body = _http(server, "/__ai_governess/message", "POST", proposal, **headers)
        assert status == 200
        assert json.loads(body)["status"] == "sent"
        assert len(received) == 1
        assert received[0]["source"] == "music"
        assert received[0]["kind"] == "music_request"
        assert received[0]["content_id"] == shown["content_id"]
        assert manager.jobs() == []  # Sophia decides whether to call music_tool.py generate

        # Immediate second submission hits rate limit -> 429
        status, _, body = _http(server, "/__ai_governess/message", "POST", proposal, **headers)
        assert status == 429
        assert json.loads(body)["status"] == "rate_limited"
        assert len(received) == 1

        # Hidden music board -> 403
        board.hide(shown["content_id"])
        status, _, body = _http(server, "/__ai_governess/message", "POST", proposal, **headers)
        assert status == 403
        assert json.loads(body)["status"] == "renderer_unavailable"
    finally:
        renderer.stop()


def test_general_html_whiteboard_universal_bridge_auth_active_and_rate_limit(tmp_path):
    app_dir = tmp_path / "apps" / "quiz"
    app_dir.mkdir(parents=True)
    index_path = app_dir / "index.html"
    index_path.write_text("<!doctype html><html><head></head><body><h1>Quiz</h1></body></html>", encoding="utf-8")

    active_flag = [True]
    received = []
    renderer = NativeHtmlRenderer(
        tmp_path / "state",
        message_handler=lambda env: (received.append(env), {"accepted": True, "status": "sent", "message_for_user": "ok"})[1],
        bridge_source="html",
        bridge_active_checker=lambda: active_flag[0],
        bridge_min_interval_seconds=2.0,
    )
    renderer.set_content_id("wb_quiz_1")
    renderer._start_server(index_path)
    server = renderer._server
    try:
        origin = f"http://127.0.0.1:{server.server_address[1]}"
        headers = {"Origin": origin, "X-AI-Governess-Token": server.bridge_token}

        assert _http(server, "/", Host="example.invalid")[0] == 403
        status, _, page = _http(server, "/")
        assert status == 200 and b"aiGoverness" in page

        # General HTML cannot spoof music_request
        spoof = {"kind": "music_request", "payload": {"title": "x", "prompt": "y"}}
        assert _http(server, "/__ai_governess/message", "POST", spoof, **headers)[0] == 400
        assert received == []

        # Valid chat message succeeds
        msg = {"kind": "chat", "text": "請提示下一題", "payload": {"step": 2}}
        status, _, body = _http(server, "/__ai_governess/message", "POST", msg, **headers)
        assert status == 200 and json.loads(body)["status"] == "sent"
        assert received == [
            {
                "source": "html",
                "kind": "chat",
                "text": "請提示下一題",
                "payload": {"step": 2},
                "content_id": "wb_quiz_1",
            }
        ]

        # Cooldown blocks immediate burst
        assert _http(server, "/__ai_governess/message", "POST", msg, **headers)[0] == 429

        # Inactive board blocks submission
        active_flag[0] = False
        assert _http(server, "/__ai_governess/message", "POST", msg, **headers)[0] == 403
    finally:
        renderer.stop()


def test_html_renderer_without_message_handler_returns_404_for_bridge_endpoint(tmp_path):
    app_dir = tmp_path / "apps" / "plain"
    app_dir.mkdir(parents=True)
    index_path = app_dir / "index.html"
    index_path.write_text("<!doctype html><html><body>plain</body></html>", encoding="utf-8")
    renderer = HtmlWhiteboardRenderer(tmp_path / "state")
    renderer._start_server(index_path)
    try:
        status, _, _ = _http(renderer._server, "/__ai_governess/message", "POST", {"kind": "chat", "text": "hi"})
        assert status == 404
    finally:
        renderer.stop()


def test_session_ui_bridge_enqueues_displays_bubble_and_passes_system_context(tmp_path):
    board = WhiteboardManager(tmp_path, state_dir=tmp_path / "board", html_daily_minutes=30)
    shown = board.show_music()

    ui = VoiceAssistantUI.__new__(VoiceAssistantUI)
    ui._closing_event = threading.Event()
    ui.pending = deque()
    ui._pending_meta = {}
    ui._pending_id = 0
    ui.assistant = MagicMock()
    ui.assistant.whiteboard_manager = board
    ui.assistant.audio_player.is_playing = False
    ui.assistant.can_accept_text_message.return_value = True
    ui.assistant.send_text_message.return_value = (True, None)
    ui._add_bubble_logic = MagicMock()
    ui._refresh_pending = MagicMock()
    ui.notify = MagicMock()
    ui._post_to_ui = lambda cb, *args, **kwargs: (cb(*args, **kwargs), True)[1]

    envelope = {
        "source": "music",
        "kind": "music_request",
        "text": "",
        "payload": {
            "title": "星空搖籃曲",
            "genre_ids": ["classical"],
            "instrumental": True,
            "requested_duration_seconds": 60,
            "prompt": "溫柔的鋼琴與弦樂",
            "lyrics": "",
        },
        "content_id": shown["content_id"],
    }

    # Immediate dispatch path: sends to Sophia with system_context AND shows user chat bubble.
    result = ui._submit_whiteboard_message(envelope)
    assert result["accepted"] is True
    assert result["status"] == "sent"
    assert ui.pending == deque()
    assert ui._pending_meta == {}
    assert ui.assistant.send_text_message.call_count == 1
    sent_text = ui.assistant.send_text_message.call_args.args[0]
    sent_ctx = ui.assistant.send_text_message.call_args.kwargs["system_context"]
    assert "[音樂小天地創作提案]" in sent_text
    assert "星空搖籃曲" in sent_text
    assert "music_tool.py generate" in sent_ctx
    ui._add_bubble_logic.assert_called_once_with("user", sent_text)

    # Busy / speaking path: queued cleanly, then dispatched with bubble once idle.
    ui.assistant.audio_player.is_playing = True
    queued = ui._submit_whiteboard_message(envelope)
    assert queued["accepted"] is True
    assert queued["status"] == "queued"
    assert len(ui.pending) == 1
    assert len(ui._pending_meta) == 1
    assert ui._add_bubble_logic.call_count == 1

    ui.assistant.audio_player.is_playing = False
    ui.dispatch()
    assert len(ui.pending) == 0
    assert ui._pending_meta == {}
    assert ui._add_bubble_logic.call_count == 2

    # A callback posted before an HTTP timeout must not enqueue afterwards.
    expired = {'result': {'accepted': False, 'status': 'unavailable'}}
    done = threading.Event()
    ui._enqueue_bridge_message_on_ui(envelope, expired, threading.Lock(), done)
    assert done.is_set()
    assert not expired['result']['accepted']
    assert not ui.pending
    assert ui.assistant.send_text_message.call_count == 2

    # Queue full path -> rejected with queue_full.
    ui.assistant.audio_player.is_playing = True
    for index in range(10):
        ui.pending.append((100 + index, f"queued-{index}"))
    full = ui._submit_whiteboard_message(envelope)
    assert full["accepted"] is False
    assert full["status"] == "queue_full"


def test_assistant_send_text_message_threads_system_context_into_llm_text():
    from core.assistant import VoiceAssistant

    assistant = VoiceAssistant.__new__(VoiceAssistant)
    assistant.async_loop = object()
    assistant.llm_client = object()
    assistant.can_accept_text_message = MagicMock(return_value=True)
    assistant._build_utterance_id = MagicMock(return_value="req-1")
    assistant._mark_user_interaction = MagicMock()
    assistant._should_skip_llm_request = MagicMock(return_value=False)
    assistant._clear_interrupt_signal = MagicMock()
    captured = {}

    async def fake_execute(text, llm_client=None, request_id=None, system_context=None):
        captured["text"] = text
        captured["system_context"] = system_context

    assistant._execute_text_llm_request = fake_execute

    def capture_submit(coro, *args, **kwargs):
        import asyncio

        asyncio.run(coro)

    assistant._submit_request = capture_submit

    ok, reason = assistant.send_text_message(
        "[音樂小天地創作提案]\n描述：測試",
        system_context="來自音樂小天地，請先審查亂碼。",
    )
    assert (ok, reason) == (True, None)
    assert captured["system_context"] == "來自音樂小天地，請先審查亂碼。"

    built = assistant._build_llm_text(
        "[音樂小天地創作提案]\n描述：測試",
        speaker_name=None,
        extra_system_hint="來自音樂小天地，請先審查亂碼。",
    )
    assert "(系統提示: 來自音樂小天地，請先審查亂碼。)" in built
    assert built.endswith("[音樂小天地創作提案]\n描述：測試")


def test_guidance_prompts_and_music_context_include_gibberish_and_review_rules(tmp_path):
    from llm.music_context import music_context

    path = APP_DIR / "agent_workspace_template" / "AGENTS.md"
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}"
    text = raw.decode("utf-8", errors="strict")
    assert "\ufffd" not in text
    assert "亂按鍵盤" in text
    assert "不猜意思" in text
    assert "不視為亂碼" in text
    assert "音樂小天地" in text

    manager = MusicManager(tmp_path)
    hint = music_context(manager, {"llm": {"active_backend": "antigravity_cli", "antigravity_cli": {"project_dir": str(tmp_path)}}}, None)
    assert "[音樂小天地創作提案]" in hint
    assert "亂碼" in hint
    assert "絕不呼叫 generate" in hint
