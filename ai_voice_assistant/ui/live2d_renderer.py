"""Local Cubism stage. Edge receives only public assets and playback levels."""
import ctypes
from ctypes import wintypes as w
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

from ui.embedded_html import NativeHtmlRenderer, SWP_NOACTIVATE, SWP_NOZORDER
from ui.html_whiteboard import HtmlWhiteboardRenderer

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
PACKAGE = ASSETS / 'live2d'
# The installed folder cannot authorize its own replacement scripts. Update
# these together with live2d/stage4.lock.json after reviewing a new build.
MANIFEST_SHA256 = '690f9626bc39d1b8c42730ef1fb4728655739ee5a2cafd7af75e62c78dc94356'
BACKGROUND_SHA256 = '5cef4a741d12271deb175a5d1b8c6fa97465909e2bb9adf6ce28eb1517cbbee4'
# Median visible onset lag was 48 ms on the r25 native sync recording.
# Budget less than a frame and leave the rest for the natural lip envelope.
DISPLAY_LATENCY = .030
TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css',
         '.json': 'application/json', '.png': 'image/png'}


def _verified(root: Path, name: str, digest: str) -> bytes:
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f'Corrupt Live2D path: {name}')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f'Corrupt Live2D asset: {name}')
    return data


def load_assets(root: Path, offset: int):
    manifest = json.loads(_verified(root, 'manifest.json', MANIFEST_SHA256))
    if manifest['revision'] != 'v2-r25':
        raise ValueError('Incompatible Live2D revision')
    assets = {}
    for name, digest in manifest['files'].items():
        data = _verified(root, name, digest)
        if name != 'NOTICES.txt':
            assets['/' + name] = data
    assets['/'] = assets.pop('/index.html')
    assets['/background.png'] = _verified(ASSETS, 'states/layers/background.png', BACKGROUND_SHA256)
    assets['/viewport.json'] = json.dumps({'offset': offset}).encode()
    return assets


class StageRequest(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _allowed(self, *, internal=False):
        host = '127.0.0.1:' + str(self.server.server_port)
        origin = self.headers.get('Origin')
        return (self.headers.get('Host') == host
                and (not origin or origin == 'http://' + host)
                and (not internal or self.headers.get('Sec-Fetch-Site') == 'same-origin'))

    def do_POST(self):
        if not self._allowed(internal=True) or self.path not in ('/ready', '/failed'):
            return self.send_error(403)
        if self.path == '/ready':
            self.server.stage.heartbeat = time.monotonic()
        else:
            self.server.stage.last_error = 'Live2D WebGL initialization or rendering failed'
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        stream = self.path == '/events'
        if not self._allowed(internal=stream):
            return self.send_error(403)
        data = self.server.assets.get(self.path)
        if not stream and data is None:
            return self.send_error(404)
        # Prefer GPU initialization after reparenting, but some Edge versions
        # only expose a render HWND once the page has started painting.
        if self.path == '/viewport.json':
            self.server.stage.mounted.wait(1)
        self.send_response(200)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; "
                         "object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        if stream:
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            return self._events()
        suffix = '.html' if self.path == '/' else Path(self.path).suffix
        self.send_header('Content-Type', TYPES.get(suffix, 'application/octet-stream'))
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _events(self):
        stage = self.server.stage
        previous, deadline = None, 0
        try:
            while not stage.closed.is_set():
                state, paused = stage.state, stage.paused
                speaking = state == 'SPEAKING' and not paused
                rms, epoch = stage.player.output_level(display_latency=DISPLAY_LATENCY) if speaking else (0.0, '')
                snapshot = state, paused, rms, epoch
                if previous != snapshot or time.monotonic() >= deadline:
                    payload = dict(state=state, paused=paused, rms=rms, epoch=epoch)
                    self.wfile.write(b'data: ' + json.dumps(payload).encode() + b'\n\n')
                    previous, deadline = snapshot, time.monotonic() + 1
                # Sample more often than the 20 ms RMS window. During a state
                # change keep the first syllable within one 30 Hz render tick.
                stage.closed.wait(.009 if speaking else .025)
        except OSError:
            pass  # Renderer shutdown or EventSource reconnect.


class Live2DRenderer(NativeHtmlRenderer):
    # The child HWND is clipped by Tk, so keep GPU composition for WebGL2.
    _composition_args = ()

    def __init__(self, state_dir, player, offset, ui_post):
        super().__init__(Path(state_dir) / 'live2d', ui_post=ui_post)
        self.player = player
        self.offset = offset
        self.state = 'IDLE_LISTEN'
        self.paused = False
        self.heartbeat = 0
        self.closed = threading.Event()
        self.mounted = threading.Event()

    def _start_server(self, source_path):
        assets = load_assets(source_path.parent, self.offset)
        server = ThreadingHTTPServer(('127.0.0.1', 0), StageRequest)
        server.assets, server.stage = assets, self
        self._server = server
        self._server_thread = threading.Thread(target=server.serve_forever, args=(.05,),
                                               daemon=True, name='live2d-stage')
        self._server_thread.start()

    def stop(self):
        self.closed.set()
        self.mounted.set()
        super().stop()

    def _embed_window_locked(self, hwnd):
        # This surface never accepts input. A genuine child HWND follows the
        # Tk stage under the board, restore button and schedule panel.
        HtmlWhiteboardRenderer._embed_window_locked(self, hwnd)
        api = self._viewport_api()
        self._bounds_api = api
        api.EnableWindow.argtypes = [w.HWND, w.BOOL]
        api.EnableWindow(hwnd, False)
        self._content_ready = self._fit_content_locked(hwnd)
        self._content_deadline = time.monotonic() + 4
        self.mounted.set()

    def _fit_content_locked(self, hwnd, flags=0):
        content = self._find_input_window(hwnd)
        if not content:
            return False
        # Reuse the configured Win32 functions across 150 ms geometry checks.
        api = self._bounds_api
        target = self._client_screen_rect(api, self._parent_hwnd)
        viewport = self._client_screen_rect(api, content)
        if self._fills_host(viewport, target):
            return True
        outer = self._rect(api, hwnd)
        # Parent clips the title bar. Coordinates are relative to the Tk frame.
        x, y = outer.left - viewport.left, outer.top - viewport.top
        width = target.width + outer.width - viewport.width
        height = target.height + outer.height - viewport.height
        self._check_native(api.SetWindowPos(hwnd, None, x, y, width, height, SWP_NOZORDER | SWP_NOACTIVATE))
        return self._fills_host(self._client_screen_rect(api, content), target)
