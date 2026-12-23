"""Interactive HTML whiteboard hosted by an embedded Microsoft Edge app window."""
from __future__ import annotations

import ctypes
from collections import deque
import hashlib
import hmac
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from core.whiteboard_bridge import MAX_BRIDGE_BODY_BYTES, validate_bridge_request


_WINDOW_ENUM_CALLBACK_TYPE = None


def _window_enum_callback_type():
    global _WINDOW_ENUM_CALLBACK_TYPE
    if _WINDOW_ENUM_CALLBACK_TYPE is None:
        _WINDOW_ENUM_CALLBACK_TYPE = ctypes.WINFUNCTYPE(
            ctypes.c_bool,
            ctypes.c_void_p,
            ctypes.c_void_p,
        )
    return _WINDOW_ENUM_CALLBACK_TYPE


HTML_AUDIO_BRIDGE = r"""
<script>
(() => {
  'use strict';
  const nativeConnect = window.AudioNode && window.AudioNode.prototype.connect;
  const masters = new Map();
  const mediaVolumes = new WeakMap();
  let currentLevel = 1;

  if (nativeConnect) {
    window.AudioNode.prototype.connect = function(destination, ...args) {
      if (window.AudioDestinationNode && destination instanceof window.AudioDestinationNode) {
        const context = destination.context;
        let master = masters.get(context);
        if (!master) {
          master = context.createGain();
          master.gain.value = currentLevel;
          nativeConnect.call(master, destination);
          masters.set(context, master);
        }
        return nativeConnect.call(this, master, ...args);
      }
      return nativeConnect.call(this, destination, ...args);
    };
  }

  function applyMediaVolume(level) {
    document.querySelectorAll('audio, video').forEach((element) => {
      if (!mediaVolumes.has(element)) mediaVolumes.set(element, element.volume);
      element.volume = Math.max(0, Math.min(1, mediaVolumes.get(element) * level));
    });
  }

  // App-owned media controls update the base volume; ducking/mute is a
  // separate multiplier and must never restore a stale initial slider value.
  window.__aiGovernessSetMediaVolume = (element, rawVolume) => {
    const volume = Number(rawVolume);
    if (!element || !Number.isFinite(volume)) return;
    mediaVolumes.set(element, Math.max(0, Math.min(1, volume)));
    element.volume = mediaVolumes.get(element) * currentLevel;
  };

  window.__aiGovernessSetGameVolume = (rawLevel) => {
    const level = Math.max(0, Math.min(1, Number(rawLevel)));
    if (!Number.isFinite(level)) return;
    currentLevel = level;
    masters.forEach((master, context) => {
      const now = context.currentTime;
      master.gain.cancelScheduledValues(now);
      master.gain.setTargetAtTime(level, now, 0.035);
    });
    applyMediaVolume(level);
  };

  async function syncAudioState() {
    try {
      const response = await fetch('/__ai_governess/audio', { cache: 'no-store' });
      if (response.ok) {
        const state = await response.json();
        window.__aiGovernessSetGameVolume(state.volume);
      }
    } catch (_) {}
    applyMediaVolume(currentLevel);
  }

  syncAudioState();
  window.setInterval(syncAudioState, 100);
})();
</script>
"""

HTML_KEYBOARD_BRIDGE = r"""
<script>
(() => {
  'use strict';
  const forwardedKeys = new Set();
  const forwardedKeyMap = new Map([
    [32, [' ', 'Space']],
    [37, ['ArrowLeft', 'ArrowLeft']],
    [38, ['ArrowUp', 'ArrowUp']],
    [39, ['ArrowRight', 'ArrowRight']],
    [40, ['ArrowDown', 'ArrowDown']],
    [65, ['a', 'KeyA']],
    [68, ['d', 'KeyD']],
    [83, ['s', 'KeyS']],
    [87, ['w', 'KeyW']]
  ]);
  let inputSyncPending = false;
  let lastInputSequence = 0;

  const activationTarget = document.createElement('div');
  activationTarget.id = '__ai_governess_input_activation_target';
  activationTarget.setAttribute('aria-hidden', 'true');
  const activationStyle = {
    position: 'fixed', left: '0', top: '0', width: '4px', height: '4px',
    opacity: '0', zIndex: '2147483647', pointerEvents: 'auto',
    background: 'transparent'
  };
  Object.entries(activationStyle).forEach(([name, value]) => {
    activationTarget.style.setProperty(
      name.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`),
      value,
      'important'
    );
  });
  document.documentElement.appendChild(activationTarget);
  const swallowActivationEvent = (event) => {
    if (event.target !== activationTarget) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    try {
      window.focus();
    } catch (_) {}
  };
  ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'click'].forEach((eventName) => {
    window.addEventListener(eventName, swallowActivationEvent, true);
  });
  window.addEventListener('pointerdown', (event) => {
    if (event.target === activationTarget) return;
    fetch('/__ai_governess/focus', {
      method: 'POST', cache: 'no-store', keepalive: true
    }).catch(() => {});
  }, true);

  function forwardedKeyboardTarget() {
    const active = document.activeElement;
    if (active && active !== document.documentElement) return active;
    return document.body || document.documentElement || document;
  }

  function dispatchForwardedInput(inputEvent) {
    const vkCode = Number(inputEvent.vkCode);
    const mapping = forwardedKeyMap.get(vkCode);
    if (!mapping) return;
    const isDown = inputEvent.type === 'keydown';
    let [key, code] = mapping;
    if (inputEvent.shiftKey && key.length === 1 && key !== ' ') key = key.toUpperCase();
    const forwardedEvent = new KeyboardEvent(inputEvent.type, {
      key,
      code,
      bubbles: true,
      cancelable: true,
      composed: true,
      repeat: Boolean(inputEvent.repeat),
      altKey: Boolean(inputEvent.altKey),
      ctrlKey: Boolean(inputEvent.ctrlKey),
      shiftKey: Boolean(inputEvent.shiftKey),
      metaKey: Boolean(inputEvent.metaKey)
    });
    try {
      Object.defineProperty(forwardedEvent, 'keyCode', { get: () => vkCode });
      Object.defineProperty(forwardedEvent, 'which', { get: () => vkCode });
    } catch (_) {}
    if (isDown) forwardedKeys.add(vkCode);
    else forwardedKeys.delete(vkCode);
    forwardedKeyboardTarget().dispatchEvent(forwardedEvent);
  }
  async function syncForwardedInput() {
    if (inputSyncPending) return;
    inputSyncPending = true;
    try {
      const response = await fetch(
        `/__ai_governess/input?since=${encodeURIComponent(lastInputSequence)}`,
        { cache: 'no-store' }
      );
      if (!response.ok) return;
      const state = await response.json();
      const events = Array.isArray(state.events) ? state.events : [];
      events
        .filter((inputEvent) => Number(inputEvent.sequence) > lastInputSequence)
        .sort((left, right) => Number(left.sequence) - Number(right.sequence))
        .forEach((inputEvent) => {
          dispatchForwardedInput(inputEvent);
          lastInputSequence = Math.max(lastInputSequence, Number(inputEvent.sequence) || 0);
        });

      // Reconcile against the authoritative state in case the bounded event
      // journal rolled over while the renderer was stalled.
      const pressed = new Set(Array.isArray(state.pressed) ? state.pressed : []);
      forwardedKeyMap.forEach(([key, code], vkCode) => {
        const isDown = pressed.has(vkCode);
        const wasDown = forwardedKeys.has(vkCode);
        if (isDown === wasDown) return;
        dispatchForwardedInput({
          type: isDown ? 'keydown' : 'keyup',
          vkCode,
          repeat: false
        });
      });
      lastInputSequence = Math.max(lastInputSequence, Number(state.sequence) || 0);
    } catch (_) {
    } finally {
      inputSyncPending = false;
    }
  }

  syncForwardedInput();
  window.setInterval(syncForwardedInput, 30);
})();
</script>
"""


def build_message_bridge(token: str) -> str:
    """Build the restricted one-way JS bridge that posts user messages to Sophia."""
    encoded_token = json.dumps(str(token))
    return (
        "\n<script>\n"
        "(() => {\n"
        "  'use strict';\n"
        f"  const bridgeToken = {encoded_token};\n"
        "  async function sendMessage(input) {\n"
        "    const body = typeof input === 'string'\n"
        "      ? { kind: 'chat', text: input }\n"
        "      : (input && typeof input === 'object' && !Array.isArray(input) ? input : null);\n"
        "    if (!body) {\n"
        "      throw new Error('傳送給愛管家的訊息格式無效。');\n"
        "    }\n"
        "    const controller = new AbortController();\n"
        "    const timer = window.setTimeout(() => controller.abort(), 5000);\n"
        "    try {\n"
        "      const response = await fetch('/__ai_governess/message', {\n"
        "        method: 'POST',\n"
        "        cache: 'no-store',\n"
        "        signal: controller.signal,\n"
        "        headers: {\n"
        "          'Content-Type': 'application/json',\n"
        "          'X-AI-Governess-Token': bridgeToken\n"
        "        },\n"
        "        body: JSON.stringify(body)\n"
        "      });\n"
        "      let data = {};\n"
        "      try {\n"
        "        data = await response.json();\n"
        "      } catch (_) {}\n"
        "      if (!response.ok) {\n"
        "        const error = new Error(data.message_for_user || '目前無法傳送訊息給愛管家，請稍後再試。');\n"
        "        error.status = response.status;\n"
        "        error.code = data.status || 'error';\n"
        "        throw error;\n"
        "      }\n"
        "      return data;\n"
        "    } catch (error) {\n"
        "      if (error && error.name === 'AbortError') {\n"
        "        throw new Error('傳送訊息逾時，請稍後再試。');\n"
        "      }\n"
        "      throw error;\n"
        "    } finally {\n"
        "      window.clearTimeout(timer);\n"
        "    }\n"
        "  }\n"
        "  Object.defineProperty(window, 'aiGoverness', {\n"
        "    value: Object.freeze({ version: 1, sendMessage }),\n"
        "    writable: false,\n"
        "    configurable: false\n"
        "  });\n"
        "})();\n"
        "</script>\n"
    )


class BridgeRateLimiter:
    """Thread-safe cooldown + sliding-window limiter for HTML bridge posts."""

    def __init__(
        self,
        *,
        min_interval_seconds: float = 2.0,
        max_per_window: int = 10,
        window_seconds: float = 60.0,
        clock=time.monotonic,
    ):
        self.min_interval_seconds = max(0.0, float(min_interval_seconds))
        self.max_per_window = max(1, int(max_per_window))
        self.window_seconds = max(1.0, float(window_seconds))
        self._clock = clock
        self._lock = threading.Lock()
        self._timestamps: deque[float] = deque()

    def allow(self) -> bool:
        now = float(self._clock())
        with self._lock:
            cutoff = now - self.window_seconds
            while self._timestamps and self._timestamps[0] <= cutoff:
                self._timestamps.popleft()
            if self._timestamps and now - self._timestamps[-1] < self.min_interval_seconds:
                return False
            if len(self._timestamps) >= self.max_per_window:
                return False
            self._timestamps.append(now)
            return True


def inject_audio_bridge(
    html_text: str,
    *,
    keyboard_fallback: bool = True,
    message_token: str | None = None,
) -> str:
    """Insert the host bridges before application scripts start running."""
    bridge = HTML_AUDIO_BRIDGE + HTML_KEYBOARD_BRIDGE if keyboard_fallback else HTML_AUDIO_BRIDGE
    if message_token:
        bridge += build_message_bridge(message_token)
    head_match = re.search(r"<head\b[^>]*>", html_text, flags=re.IGNORECASE)
    if head_match:
        return html_text[: head_match.end()] + bridge + html_text[head_match.end() :]
    html_match = re.search(r"<html\b[^>]*>", html_text, flags=re.IGNORECASE)
    if html_match:
        return html_text[: html_match.end()] + bridge + html_text[html_match.end() :]
    doctype_match = re.match(r"\s*<!doctype\b[^>]*>", html_text, flags=re.IGNORECASE)
    if doctype_match:
        return html_text[: doctype_match.end()] + bridge + html_text[doctype_match.end() :]
    return bridge + html_text


class _WhiteboardHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address,
        source_root: Path,
        entry_path: Path,
        volume_getter,
        input_getter,
        keyboard_capture_notifier,
    ):
        self.source_root = source_root.resolve()
        self.entry_path = entry_path.resolve()
        self.volume_getter = volume_getter
        self.input_getter = input_getter
        self.keyboard_capture_notifier = keyboard_capture_notifier
        super().__init__(server_address, _WhiteboardRequestHandler)

    def handle_error(self, _request, _client_address):
        # Edge can cancel in-flight polling requests while its child window closes.
        return


class _WhiteboardRequestHandler(BaseHTTPRequestHandler):
    keyboard_fallback = True
    server_version = "AIGovernessWhiteboard/1.0"

    def log_message(self, _format, *_args):
        return

    def _send_headers(self, status: int, content_type: str, content_length: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(content_length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self' data: blob:; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' data: blob:; "
            "font-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; "
            "frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'",
        )
        self.end_headers()

    def _send_json(self, value: dict, status: int = 200) -> None:
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self._send_headers(status, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def _valid_host(self) -> bool:
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_address[1]}"

    def _is_valid_bridge_origin(self) -> bool:
        return (self._valid_host()
                and self.headers.get("Origin") == "http://" + self.headers["Host"])

    def _is_bridge_active(self) -> bool:
        checker = getattr(self.server, "bridge_active_checker", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:
                return False
        active_method = getattr(self, "_active", None)
        if callable(active_method):
            try:
                return bool(active_method())
            except Exception:
                return False
        return True

    def _handle_bridge_message_post(self) -> None:
        handler = getattr(self.server, "message_handler", None)
        token = getattr(self.server, "bridge_token", None)
        if not callable(handler) or not token:
            self.send_error(404)
            return
        supplied_token = self.headers.get("X-AI-Governess-Token", "")
        if (not self._is_valid_bridge_origin() or not supplied_token.isascii()
                or not hmac.compare_digest(supplied_token, token)):
            self.send_error(403)
            return
        if not self._is_bridge_active():
            self._send_json(
                {
                    "status": "renderer_unavailable",
                    "message_for_user": "目前白板未顯示，無法傳送訊息。",
                },
                403,
            )
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= MAX_BRIDGE_BODY_BYTES:
                raise ValueError("訊息大小超過限制或為空。")
            raw_payload = json.loads(self.rfile.read(length).decode("utf-8"))
            source = str(getattr(self.server, "bridge_source", "html") or "html")
            validated = validate_bridge_request(raw_payload, source=source)
        except (ValueError, TypeError, RecursionError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "訊息格式無效，請重新確認。"
            self._send_json({"status": "invalid_request", "message_for_user": message}, 400)
            return

        limiter = getattr(self.server, "bridge_rate_limiter", None)
        if limiter is not None and not limiter.allow():
            self._send_json(
                {
                    "status": "rate_limited",
                    "message_for_user": "傳送太快了，請稍等幾秒再送給愛管家喔。",
                },
                429,
            )
            return

        envelope = {
            "source": source,
            "kind": validated["kind"],
            "text": validated["text"],
            "payload": validated["payload"],
            "content_id": getattr(self.server, "content_id", None),
        }
        try:
            result = handler(envelope)
        except Exception:
            self._send_json(
                {
                    "status": "unavailable",
                    "message_for_user": "愛管家暫時無法接收訊息，請稍後再試。",
                },
                503,
            )
            return

        if not isinstance(result, dict):
            self._send_json(
                {
                    "status": "unavailable",
                    "message_for_user": "愛管家暫時無法接收訊息，請稍後再試。",
                },
                503,
            )
            return

        status_code = result.get("http_status")
        if not isinstance(status_code, int):
            if result.get("accepted"):
                status_code = 200
            else:
                status_map = {
                    "queue_full": 429,
                    "rate_limited": 429,
                    "renderer_unavailable": 403,
                    "invalid_request": 400,
                }
                status_code = status_map.get(str(result.get("status") or ""), 503)
        body = {
            "status": str(result.get("status") or ("queued" if result.get("accepted") else "error")),
            "message_for_user": str(
                result.get("message_for_user")
                or ("已送給愛管家處理。" if result.get("accepted") else "目前無法傳送訊息給愛管家。")
            ),
        }
        self._send_json(body, status_code)

    def do_GET(self):
        if not self._valid_host():
            self.send_error(403)
            return
        parsed_url = urlsplit(self.path)
        request_path = unquote(parsed_url.path)
        if request_path == "/__ai_governess/audio":
            body = json.dumps({"volume": self.server.volume_getter()}).encode("utf-8")
            self._send_headers(200, "application/json; charset=utf-8", len(body))
            self.wfile.write(body)
            return
        if request_path == "/__ai_governess/input" and self.keyboard_fallback:
            query = parse_qs(parsed_url.query)
            try:
                since = max(0, int((query.get("since") or [0])[0]))
            except (TypeError, ValueError):
                since = 0
            body = json.dumps(self.server.input_getter(since)).encode("utf-8")
            self._send_headers(200, "application/json; charset=utf-8", len(body))
            self.wfile.write(body)
            return

        # Windows treats backslashes, drive prefixes, and UNC paths as filesystem
        # separators even though they are not valid URL path syntax. Reject them
        # before constructing a Path so a request can never trigger a network or
        # drive-path lookup outside the app directory.
        if "\\" in request_path or ":" in request_path or "\0" in request_path:
            self.send_error(403)
            return

        if request_path in {"", "/"}:
            candidate = self.server.entry_path
        else:
            candidate = (self.server.source_root / request_path.lstrip("/")).resolve()
        try:
            candidate.relative_to(self.server.source_root)
        except ValueError:
            self.send_error(403)
            return
        if not candidate.is_file():
            self.send_error(404)
            return

        try:
            if candidate.suffix.lower() in {".html", ".htm"}:
                source = candidate.read_text(encoding="utf-8-sig")
                body = inject_audio_bridge(
                    source,
                    keyboard_fallback=self.keyboard_fallback,
                    message_token=getattr(self.server, "bridge_token", None),
                ).encode("utf-8")
                content_type = "text/html; charset=utf-8"
            else:
                body = candidate.read_bytes()
                content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        except (OSError, UnicodeError):
            self.send_error(500)
            return
        self._send_headers(200, content_type, len(body))
        self.wfile.write(body)

    def do_POST(self):
        request_path = unquote(urlsplit(self.path).path)
        if request_path == "/__ai_governess/message":
            self._handle_bridge_message_post()
            return
        if not self.keyboard_fallback or request_path != "/__ai_governess/focus":
            self.send_error(404)
            return
        self.server.keyboard_capture_notifier(True)
        self._send_headers(204, "text/plain; charset=utf-8", 0)


class HtmlWhiteboardRenderer:
    """Owns a restricted local web server and an Edge child window."""

    _ATTACH_TIMEOUT_SECONDS = 8.0
    _FORWARDED_KEY_HOLD_SECONDS = 0.08
    _MAX_INPUT_EVENTS = 512

    def __init__(
        self,
        state_dir: str | os.PathLike[str],
        *,
        duck_volume: float = 0.2,
        message_handler=None,
        bridge_source: str = "html",
        bridge_active_checker=None,
        bridge_min_interval_seconds: float = 2.0,
        bridge_max_per_minute: int = 10,
    ):
        self.state_dir = Path(state_dir).resolve()
        self.profile_root = self.state_dir / "html_profile"
        self.profile_root.mkdir(parents=True, exist_ok=True)
        self.duck_volume = self._clamp_volume(duck_volume)
        self._ducked = False
        self._user_muted = False
        self._keyboard_capture_requested = False
        self._forwarded_keys = set()
        self._forwarded_key_tokens = {}
        self._input_events = []
        self._input_sequence = 0
        self._server = None
        self._server_thread = None
        self._process = None
        self._hwnd = None
        self._source_path = None
        self._parent_hwnd = None
        self._size = (1, 1)
        self._lock = threading.RLock()
        self._generation = 0
        self.last_error = None
        self.content_id = None
        self._message_handler = message_handler
        self._bridge_source = str(bridge_source or "html")
        self._bridge_active_checker = bridge_active_checker
        self._bridge_rate_limiter = BridgeRateLimiter(
            min_interval_seconds=bridge_min_interval_seconds,
            max_per_window=bridge_max_per_minute,
        )

    def set_content_id(self, content_id: str | None) -> None:
        with self._lock:
            self.content_id = content_id
            if self._server is not None:
                self._server.content_id = content_id

    def _configure_message_bridge(self, server, *, content_id: str | None = None) -> None:
        server.content_id = content_id if content_id is not None else self.content_id
        server.bridge_source = self._bridge_source
        server.bridge_active_checker = self._bridge_active_checker
        server.bridge_rate_limiter = self._bridge_rate_limiter
        server.message_handler = self._message_handler
        server.bridge_token = secrets.token_urlsafe(32) if callable(self._message_handler) else None

    @staticmethod
    def _clamp_volume(value) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = 0.2
        return max(0.0, min(1.0, number))

    @property
    def is_active(self) -> bool:
        process = self._process
        return bool(process is not None and process.poll() is None)

    @property
    def is_attached(self) -> bool:
        return bool(self._hwnd)

    @property
    def is_muted(self) -> bool:
        return self._user_muted

    def _effective_volume(self) -> float:
        if self._user_muted:
            return 0.0
        return self.duck_volume if self._ducked else 1.0

    def set_ducked(self, ducked: bool) -> None:
        self._ducked = bool(ducked)

    def set_muted(self, muted: bool) -> None:
        self._user_muted = bool(muted)

    def toggle_muted(self) -> bool:
        self.set_muted(not self._user_muted)
        return self._user_muted

    @property
    def keyboard_capture_requested(self) -> bool:
        with self._lock:
            return self._keyboard_capture_requested

    def set_keyboard_capture(self, enabled: bool) -> None:
        with self._lock:
            self._keyboard_capture_requested = bool(enabled)
            if not self._keyboard_capture_requested:
                self._forwarded_keys.clear()
                self._forwarded_key_tokens.clear()

    def input_state(self, since: int = 0) -> dict[str, object]:
        with self._lock:
            try:
                after_sequence = max(0, int(since))
            except (TypeError, ValueError):
                after_sequence = 0
            return {
                "pressed": sorted(self._forwarded_keys),
                "events": [
                    dict(input_event)
                    for input_event in self._input_events
                    if input_event["sequence"] > after_sequence
                ],
                "sequence": self._input_sequence,
            }

    def _record_forwarded_key_event_locked(
        self,
        vk_code: int,
        *,
        is_keydown: bool,
        repeat: bool = False,
        alt_down: bool = False,
        ctrl_down: bool = False,
        shift_down: bool = False,
    ) -> None:
        vk_code = int(vk_code)
        if is_keydown:
            self._forwarded_keys.add(vk_code)
        else:
            self._forwarded_keys.discard(vk_code)
        self._input_sequence += 1
        self._input_events.append(
            {
                "sequence": self._input_sequence,
                "type": "keydown" if is_keydown else "keyup",
                "vkCode": vk_code,
                "repeat": bool(repeat),
                "altKey": bool(alt_down),
                "ctrlKey": bool(ctrl_down),
                "shiftKey": bool(shift_down),
                "metaKey": False,
            }
        )
        if len(self._input_events) > self._MAX_INPUT_EVENTS:
            del self._input_events[: -self._MAX_INPUT_EVENTS]

    def set_forwarded_key_state(self, vk_code: int, is_keydown: bool) -> bool:
        with self._lock:
            if not self._keyboard_capture_requested or self._server is None:
                return False
            vk_code = int(vk_code)
            was_down = vk_code in self._forwarded_keys
            if not is_keydown:
                self._forwarded_key_tokens.pop(vk_code, None)
            if was_down != bool(is_keydown):
                self._record_forwarded_key_event_locked(vk_code, is_keydown=bool(is_keydown))
            return True

    @staticmethod
    def _find_edge_executable() -> Path | None:
        candidates = [
            Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Edge/Application/msedge.exe",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        return None

    @staticmethod
    def _preferred_port(source_path: Path) -> int:
        digest = hashlib.sha256(str(source_path).casefold().encode("utf-8")).digest()
        return 18000 + int.from_bytes(digest[:2], "big") % 1000

    def _start_server(self, source_path: Path) -> None:
        preferred_port = self._preferred_port(source_path)
        try:
            server = _WhiteboardHTTPServer(
                ("127.0.0.1", preferred_port),
                source_path.parent,
                source_path,
                self._effective_volume,
                self.input_state,
                self.set_keyboard_capture,
            )
        except OSError:
            server = _WhiteboardHTTPServer(
                ("127.0.0.1", 0),
                source_path.parent,
                source_path,
                self._effective_volume,
                self.input_state,
                self.set_keyboard_capture,
            )
        self._configure_message_bridge(server, content_id=self.content_id)
        thread = threading.Thread(target=server.serve_forever, name="html-whiteboard-server", daemon=True)
        thread.start()
        self._server = server
        self._server_thread = thread

    def show(self, parent_hwnd: int, source_path: str | os.PathLike[str], width: int, height: int) -> None:
        source = Path(source_path).resolve()
        with self._lock:
            same_source = source == self._source_path and self._server is not None
            self._stop_browser_locked()
            if not same_source:
                self._stop_server_locked()
                self._start_server(source)
                self._source_path = source
            self._parent_hwnd = int(parent_hwnd)
            self._size = (max(1, int(width)), max(1, int(height)))
            self.last_error = None
            self._generation += 1
            generation = self._generation
            self._launch_browser_locked(generation)

    def reload(self) -> None:
        with self._lock:
            if self._source_path is None or self._server is None or self._parent_hwnd is None:
                return
            self._stop_browser_locked()
            self._generation += 1
            self._launch_browser_locked(self._generation)

    def _launch_browser_locked(self, generation: int) -> None:
        edge_path = self._find_edge_executable()
        if edge_path is None:
            self.last_error = "找不到 Microsoft Edge，無法顯示 HTML 白板。"
            return
        port = int(self._server.server_address[1])
        command = [
            str(edge_path),
            f"--user-data-dir={self.profile_root}",
            f"--app=http://127.0.0.1:{port}/",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-sync",
            "--disable-translate",
            "--disable-session-crashed-bubble",
            "--autoplay-policy=no-user-gesture-required",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
        ]
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
            subprocess, "CREATE_NO_WINDOW", 0
        )
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
        except OSError as exc:
            self.last_error = f"啟動 Microsoft Edge 失敗：{exc}"
            self._process = None
            return
        threading.Thread(
            target=self._attach_browser_window,
            args=(self._process.pid, generation),
            name="html-whiteboard-attach",
            daemon=True,
        ).start()

    @staticmethod
    def _windows_api():
        user32 = ctypes.windll.user32
        enum_callback_type = _window_enum_callback_type()
        user32.EnumWindows.argtypes = [enum_callback_type, ctypes.c_void_p]
        user32.EnumWindows.restype = ctypes.c_bool
        user32.EnumChildWindows.argtypes = [ctypes.c_void_p, enum_callback_type, ctypes.c_void_p]
        user32.EnumChildWindows.restype = ctypes.c_bool
        user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
        user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        user32.IsWindowVisible.restype = ctypes.c_bool
        user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        user32.SetParent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.SetParent.restype = ctypes.c_void_p
        user32.SetFocus.argtypes = [ctypes.c_void_p]
        user32.SetFocus.restype = ctypes.c_void_p
        user32.GetFocus.argtypes = []
        user32.GetFocus.restype = ctypes.c_void_p
        user32.IsChild.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.IsChild.restype = ctypes.c_bool
        user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        user32.SendMessageW.restype = ctypes.c_ssize_t
        user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowPos.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = ctypes.c_bool
        user32.AttachThreadInput.argtypes = [ctypes.c_ulong, ctypes.c_ulong, ctypes.c_bool]
        user32.AttachThreadInput.restype = ctypes.c_bool
        user32.MapVirtualKeyW.argtypes = [ctypes.c_uint, ctypes.c_uint]
        user32.MapVirtualKeyW.restype = ctypes.c_uint
        user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        user32.PostMessageW.restype = ctypes.c_bool
        return user32

    def _find_window_for_pid(self, process_id: int) -> int | None:
        if os.name != "nt":
            return None
        user32 = self._windows_api()
        found = []
        callback_type = _window_enum_callback_type()

        @callback_type
        def enum_callback(hwnd, _lparam):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == process_id and user32.IsWindowVisible(hwnd):
                found.append(int(hwnd))
                return False
            return True

        user32.EnumWindows(enum_callback, 0)
        return found[0] if found else None

    def _find_input_window(self, parent_hwnd: int) -> int | None:
        if os.name != "nt":
            return None
        user32 = self._windows_api()
        found = []
        callback_type = _window_enum_callback_type()

        @callback_type
        def enum_callback(hwnd, _lparam):
            class_name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_name, len(class_name))
            if class_name.value == "Chrome_RenderWidgetHostHWND" and user32.IsWindowVisible(hwnd):
                found.append(int(hwnd))
                return False
            return True

        user32.EnumChildWindows(parent_hwnd, enum_callback, 0)
        return found[0] if found else None

    def _attach_browser_window(self, process_id: int, generation: int) -> None:
        deadline = time.monotonic() + self._ATTACH_TIMEOUT_SECONDS
        hwnd = None
        while time.monotonic() < deadline:
            with self._lock:
                if generation != self._generation or self._process is None:
                    return
                if self._process.poll() is not None:
                    break
            hwnd = self._find_window_for_pid(process_id)
            if hwnd:
                break
            time.sleep(0.05)
        if not hwnd:
            with self._lock:
                if generation == self._generation:
                    self.last_error = "Microsoft Edge 視窗啟動逾時。"
            return

        with self._lock:
            if generation != self._generation or self._parent_hwnd is None:
                return
            try:
                self._embed_window_locked(hwnd)
                self._hwnd = hwnd
            except Exception as exc:
                self.last_error = f"嵌入 HTML 白板失敗：{exc}"

    def _embed_window_locked(self, hwnd: int) -> None:
        user32 = self._windows_api()
        gwl_style = -16
        ws_child = 0x40000000
        ws_visible = 0x10000000
        ws_caption = 0x00C00000
        ws_thickframe = 0x00040000
        ws_minimizebox = 0x00020000
        ws_maximizebox = 0x00010000
        ws_sysmenu = 0x00080000
        ws_popup = 0x80000000
        ws_tabstop = 0x00010000
        swp_framechanged = 0x0020
        swp_showwindow = 0x0040
        style = user32.GetWindowLongPtrW(hwnd, gwl_style)
        style &= ~(ws_caption | ws_thickframe | ws_minimizebox | ws_maximizebox | ws_sysmenu | ws_popup)
        style |= ws_child | ws_visible | ws_tabstop
        user32.SetWindowLongPtrW(hwnd, gwl_style, style)
        user32.SetParent(hwnd, self._parent_hwnd)
        width, height = self._size
        if not user32.SetWindowPos(hwnd, 0, 0, 0, width, height, swp_framechanged | swp_showwindow):
            raise ctypes.WinError()

    def resize(self, parent_hwnd: int, width: int, height: int) -> None:
        with self._lock:
            self._parent_hwnd = int(parent_hwnd)
            self._size = (max(1, int(width)), max(1, int(height)))
            if not self._hwnd or os.name != "nt":
                return
            user32 = self._windows_api()
            user32.SetParent(self._hwnd, self._parent_hwnd)
            user32.SetWindowPos(self._hwnd, 0, 0, 0, self._size[0], self._size[1], 0x0040)

    def focus(self) -> bool:
        with self._lock:
            if not self._hwnd or os.name != "nt":
                return False
            try:
                user32 = self._windows_api()
                kernel32 = getattr(ctypes.windll, "kernel32", None)
                input_hwnd = self._find_input_window(self._hwnd)
                target_hwnd = input_hwnd or self._hwnd

                cur_tid = kernel32.GetCurrentThreadId() if kernel32 else 0
                pid = ctypes.c_ulong()
                target_tid = user32.GetWindowThreadProcessId(target_hwnd, ctypes.byref(pid))

                attached = False
                if cur_tid and target_tid and cur_tid != target_tid:
                    attached = bool(user32.AttachThreadInput(cur_tid, target_tid, True))

                try:
                    user32.SetFocus(self._hwnd)
                    if input_hwnd:
                        user32.SetFocus(input_hwnd)
                    user32.SendMessageW(self._hwnd, 0x0006, 1, 0)
                    activation_point = (1 << 16) | 1
                    user32.SendMessageW(target_hwnd, 0x0201, 0x0001, activation_point)
                    user32.SendMessageW(target_hwnd, 0x0202, 0, activation_point)
                    if input_hwnd:
                        user32.SetFocus(input_hwnd)

                    focused_hwnd = user32.GetFocus()
                    focused = bool(
                        input_hwnd
                        and focused_hwnd
                        and (
                            int(focused_hwnd) == int(input_hwnd)
                            or user32.IsChild(input_hwnd, focused_hwnd)
                        )
                    )
                    if focused:
                        self._keyboard_capture_requested = True
                    return focused
                finally:
                    if attached:
                        user32.AttachThreadInput(cur_tid, target_tid, False)
            except Exception:
                return False

    def forward_key(self, vk_code: int) -> bool:
        vk_code = int(vk_code)
        with self._lock:
            if not self._keyboard_capture_requested or self._server is None:
                return False
            token = int(self._forwarded_key_tokens.get(vk_code, 0)) + 1
            self._forwarded_key_tokens[vk_code] = token
            self._record_forwarded_key_event_locked(
                vk_code,
                is_keydown=True,
                repeat=vk_code in self._forwarded_keys,
            )
        timer = threading.Timer(
            self._FORWARDED_KEY_HOLD_SECONDS,
            self._release_forwarded_key,
            args=(vk_code, token),
        )
        timer.daemon = True
        timer.start()
        return True

    def _release_forwarded_key(self, vk_code: int, token: int) -> None:
        with self._lock:
            if self._forwarded_key_tokens.get(vk_code) != token:
                return
            self._forwarded_key_tokens.pop(vk_code, None)
            if not self._keyboard_capture_requested or self._server is None:
                return
            self._record_forwarded_key_event_locked(vk_code, is_keydown=False)

    def forward_key_event(
        self,
        vk_code: int,
        *,
        is_keydown: bool,
        was_down: bool = False,
        alt_down: bool = False,
        ctrl_down: bool = False,
        shift_down: bool = False,
    ) -> bool:
        with self._lock:
            if not self._keyboard_capture_requested or self._server is None:
                return False
            vk_code = int(vk_code)
            if not is_keydown:
                # A native keyup can follow a Tk fallback keydown after focus
                # moves into Edge. Invalidate the fallback timer so it cannot
                # emit a duplicate keyup later.
                self._forwarded_key_tokens.pop(vk_code, None)
            self._record_forwarded_key_event_locked(
                vk_code,
                is_keydown=bool(is_keydown),
                repeat=bool(is_keydown and was_down),
                alt_down=alt_down,
                ctrl_down=ctrl_down,
                shift_down=shift_down,
            )
            return True

    def _stop_browser_locked(self) -> None:
        self._generation += 1
        hwnd = self._hwnd
        process = self._process
        self._hwnd = None
        self._process = None
        self._keyboard_capture_requested = False
        self._forwarded_keys.clear()
        self._forwarded_key_tokens.clear()
        self._input_events.clear()
        self._input_sequence = 0
        if hwnd and os.name == "nt":
            try:
                ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
            except Exception:
                pass
        if process is not None and process.poll() is None:
            try:
                process.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    process.kill()

    def _stop_server_locked(self) -> None:
        server = self._server
        thread = self._server_thread
        self._server = None
        self._server_thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)

    def stop(self) -> None:
        with self._lock:
            self._stop_browser_locked()
            self._stop_server_locked()
        self._source_path = None
        self._parent_hwnd = None
        self._keyboard_capture_requested = False
        self._forwarded_keys.clear()
