"""Docked Edge windows with owned processes, cropped chrome and static assets."""
import ctypes
from ctypes import wintypes as w
import threading
import time
from http.server import ThreadingHTTPServer
from ui.html_whiteboard import HtmlWhiteboardRenderer, _WhiteboardRequestHandler, _window_enum_callback_type
from ui.windows_job import WindowsJob
from ui.fullscreen_host import Bounds

GA_ROOT = 2
GA_ROOTOWNER = 3
GW_OWNER = 4
GWL_STYLE, GWL_EXSTYLE, GWLP_HWNDPARENT = -16, -20, -8
WS_CHILD, WS_POPUP = 0x40000000, 0x80000000
WS_FRAME = 0x00CF0000  # Caption, thick frame, system menu, minimize/maximize boxes.
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x00000080, 0x00040000
SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x0004, 0x0010, 0x0020


class AssetHandler(_WhiteboardRequestHandler):
    keyboard_fallback = False


class NativeHtmlRenderer(HtmlWhiteboardRenderer):
    _composition_args = ('--disable-direct-composition',)

    def __init__(self, *args, ui_post=None, park_focus=None, restore_focus=None, overlay_hwnd=None, **kwargs):
        self._job = None
        self._ui_post = ui_post
        self._park_focus = park_focus
        self._restore_focus = restore_focus
        self._overlay_hwnd = overlay_hwnd
        self._content_ready = False
        self._content_deadline = 0
        self._clip_region = None
        super().__init__(*args, **kwargs)

    def _start_server(self, source_path):
        # No dynamic port fallback: an origin change would silently lose the
        # game's localStorage when restoring a hidden board.
        server = ThreadingHTTPServer(('127.0.0.1', self._preferred_port(source_path)), AssetHandler)
        server.daemon_threads = True
        server.source_root = source_path.parent.resolve()
        server.entry_path = source_path.resolve()
        server.volume_getter = self._effective_volume
        server.handle_error = lambda *_: None
        self._configure_message_bridge(server, content_id=self.content_id)
        self._server = server
        self._server_thread = threading.Thread(target=server.serve_forever, daemon=True, name='whiteboard-html-server')
        self._server_thread.start()

    def _launch_browser_locked(self, generation):
        if self._ui_post is None:
            raise RuntimeError('HTML host requires a UI-thread dispatcher')
        edge = self._find_edge_executable()
        if edge is None:
            self.last_error = '找不到 Microsoft Edge'
            return
        port = self._server.server_address[1]
        # Disable DirectComposition so Edge does not create an unclipped
        # WS_EX_NOREDIRECTIONBITMAP / Intermediate D3D Window overlay that
        # bypasses SetWindowRgn and visually covers the whiteboard toolbar.
        command = [str(edge), f'--user-data-dir={self.profile_root}',
                   f'--app=http://127.0.0.1:{port}/', '--no-first-run', '--no-default-browser-check',
                   '--disable-extensions', '--disable-sync', '--disable-translate',
                   '--disable-session-crashed-bubble', '--autoplay-policy=no-user-gesture-required',
                   *self._composition_args,
                   '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']
        self._job = WindowsJob()
        try:
            self._process = self._job.launch(command)
        except Exception:
            self._job.close()
            self._job = None
            raise
        threading.Thread(target=self._attach_browser_window, args=(self._process.pid, generation),
                         daemon=True, name='whiteboard-html-attach').start()

    def _find_window_for_pid(self, process_id):
        api = self._windows_api()
        found = []
        callback_type = _window_enum_callback_type()
        @callback_type
        def visit(hwnd, _):
            pid = ctypes.c_ulong()
            api.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            name = ctypes.create_unicode_buffer(256)
            api.GetClassNameW(hwnd, name, len(name))
            if (pid.value == process_id and api.IsWindowVisible(hwnd)
                    and name.value == 'Chrome_WidgetWin_1' and self._find_input_window(hwnd)):
                # A Chrome shell may appear before its web render window.
                # Reparenting that incomplete shell can prevent child creation.
                found.append(int(hwnd))
                return False
            return True
        api.EnumWindows(visit, 0)
        return found[0] if found else None

    def _attach_browser_window(self, process_id, generation):
        try:
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                with self._lock:
                    if generation != self._generation or self._job is None:
                        return
                    # CTk can keep its root withdrawn until mainloop starts.
                    # Embedding into that hidden parent hides Chromium's render
                    # child; wait for the actual host to be mapped first.
                    if self._windows_api().IsWindowVisible(self._parent_hwnd):
                        for pid in self._job.pids():
                            hwnd = self._find_window_for_pid(pid)
                            if hwnd and self._job.owns(pid):
                                # SetParent/SetWindowPos send messages to Tk's
                                # owning thread. Do not hold this worker's lock
                                # while waiting for those messages to be handled.
                                self._ui_post(self._finish_attach,hwnd,pid,generation)
                                return
                time.sleep(.08)
            with self._lock:
                if generation == self._generation:
                    self.last_error = 'Microsoft Edge 視窗啟動逾時'
        except Exception as exc:
            with self._lock:
                if generation == self._generation:
                    self.last_error = f'HTML 嵌入失敗：{type(exc).__name__}'

    def _finish_attach(self,hwnd,pid,generation):
        with self._lock:
            if generation!=self._generation or self._job is None: return
            try:
                current_pid=w.DWORD()
                self._windows_api().GetWindowThreadProcessId(hwnd,ctypes.byref(current_pid))
                if current_pid.value!=pid or not self._job.owns(pid):
                    raise RuntimeError('Edge ownership changed before attach')
                self._embed_window_locked(hwnd)
                self._hwnd=hwnd
                # Edge can activate its first window despite SW_SHOWNOACTIVATE.
                # Preserve the user's current Tk input when docking that window.
                if self._restore_focus and self._viewport_api().GetForegroundWindow() == hwnd:
                    self._restore_focus()
            except Exception as exc:
                self.last_error=f'HTML 嵌入失敗：{type(exc).__name__}'

    def focus(self):
        hwnd = self._hwnd
        if not hwnd:
            return False
        api = self._viewport_api()
        foreground = api.GetForegroundWindow()
        if foreground == hwnd:
            return True
        root = api.GetAncestor(self._parent_hwnd, GA_ROOT)
        return bool(root and foreground and api.GetAncestor(foreground, GA_ROOTOWNER) == root
                    and api.SetForegroundWindow(hwnd))

    def _embed_window_locked(self, hwnd):
        api = self._viewport_api()
        owner = self._check_native(api.GetAncestor(self._parent_hwnd, GA_ROOT))
        # Keep Edge a top-level window. Chromium's IME uses the active window,
        # and reparenting Edge as a child makes Win32 report Tk as active.
        api.SetWindowLongPtrW(hwnd, GWLP_HWNDPARENT, owner)
        if api.GetWindow(hwnd, GW_OWNER) != owner:
            raise RuntimeError('Edge owner mismatch')
        style = api.GetWindowLongPtrW(hwnd, GWL_STYLE)
        api.SetWindowLongPtrW(hwnd, GWL_STYLE, (style & ~(WS_CHILD | WS_FRAME)) | WS_POPUP)
        extended = api.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        api.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, (extended & ~WS_EX_APPWINDOW) | WS_EX_TOOLWINDOW)
        self._disable_dwm_rounding(hwnd)
        self._content_ready = self._fit_content_locked(hwnd, SWP_FRAMECHANGED)
        self._content_deadline = time.monotonic() + 4

    @staticmethod
    def _disable_dwm_rounding(hwnd):
        try:
            dwm = ctypes.WinDLL('dwmapi', use_last_error=True)
            dwm.DwmSetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]
            dwm.DwmSetWindowAttribute.restype = ctypes.c_long
            preference = ctypes.c_int(1)  # DWMWCP_DONOTROUND
            dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(preference), ctypes.sizeof(preference))
        except Exception:
            return

    @staticmethod
    def _viewport_api():
        api=ctypes.WinDLL('user32',use_last_error=True)
        signatures={
            'GetAncestor': ([w.HWND, w.UINT], w.HWND),
            'GetWindow': ([w.HWND, w.UINT], w.HWND),
            'GetForegroundWindow': ([], w.HWND),
            'SetForegroundWindow': ([w.HWND], w.BOOL),
            'GetWindowLongPtrW': ([w.HWND, ctypes.c_int], ctypes.c_ssize_t),
            'SetWindowLongPtrW': ([w.HWND, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t),
            'SetWindowRgn': ([w.HWND, w.HANDLE, w.BOOL], ctypes.c_int),
            'GetWindowRgn': ([w.HWND, w.HANDLE], ctypes.c_int),
            'GetWindowRgnBox': ([w.HWND, ctypes.POINTER(w.RECT)], ctypes.c_int),
            'GetWindowRect': ([w.HWND,ctypes.POINTER(w.RECT)],w.BOOL),
            'GetClientRect': ([w.HWND,ctypes.POINTER(w.RECT)],w.BOOL),
            'ClientToScreen': ([w.HWND,ctypes.POINTER(w.POINT)],w.BOOL),
            'SetWindowPos': ([w.HWND,w.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,w.UINT],w.BOOL),
        }
        for name,(args,result) in signatures.items():
            function=getattr(api,name);function.argtypes,function.restype=args,result
        return api

    @staticmethod
    def _check_native(value):
        if not value: raise ctypes.WinError(ctypes.get_last_error())
        return value

    def _rect(self,api,hwnd,client=False):
        rect=w.RECT()
        self._check_native((api.GetClientRect if client else api.GetWindowRect)(hwnd,ctypes.byref(rect)))
        return Bounds.from_rect(rect)

    def _client_screen_rect(self,api,hwnd):
        client=self._rect(api,hwnd,client=True)
        origin=w.POINT();self._check_native(api.ClientToScreen(hwnd,ctypes.byref(origin)))
        return Bounds(origin.x,origin.y,origin.x+client.width,origin.y+client.height)

    @staticmethod
    def _fills_host(viewport,target):
        # Chromium rounds its web client to device pixels. At fractional DPI,
        # requesting an exact height can alternate between one pixel too short
        # and one too tall. A tiny overscan is clipped by the parent; never
        # accept a gap or a shifted origin that could expose browser chrome.
        return (viewport.left==target.left and viewport.top==target.top
                and 0<=viewport.right-target.right<=2
                and 0<=viewport.bottom-target.bottom<=2)

    def _fit_content_locked(self, hwnd, flags=0):
        content=self._find_input_window(hwnd)
        if not content: return False
        api=self._viewport_api()
        outer=self._rect(api,hwnd)
        viewport=self._client_screen_rect(api,content)
        # Chromium paints its own app titlebar inside the client area. Crop
        # that chrome using the real render HWND, without guessed DPI offsets.
        left=viewport.left-outer.left;top=viewport.top-outer.top
        right=outer.right-viewport.right;bottom=outer.bottom-viewport.bottom
        if min(left,top,right,bottom)<0 or viewport.width<=0 or viewport.height<=0:
            return False  # Browser layout has not settled yet.
        target=self._client_screen_rect(api,self._parent_hwnd)
        if target.width<=0 or target.height<=0: return False
        if flags or not self._fills_host(viewport, target):
            self._check_native(api.SetWindowPos(hwnd, None, target.left-left, target.top-top,
                target.width+left+right, target.height+top+bottom, SWP_NOZORDER | SWP_NOACTIVATE | flags))
            # Re-measure after SWP_FRAMECHANGED or resize so SetWindowRgn never
            # uses stale pre-frame-change insets.
            outer=self._rect(api,hwnd)
            viewport=self._client_screen_rect(api,content)
            new_left=viewport.left-outer.left;new_top=viewport.top-outer.top
            if new_left>=0 and new_top>=0 and viewport.width>0 and viewport.height>0:
                left,top=new_left,new_top
        cropped = Bounds(left, top, left + target.width, top + target.height)
        covered = None
        overlay_hwnd = self._overlay_hwnd() if self._overlay_hwnd else None
        if overlay_hwnd:
            overlay = self._rect(api, overlay_hwnd)
            overlap = Bounds(max(target.left, overlay.left), max(target.top, overlay.top),
                             min(target.right, overlay.right), min(target.bottom, overlay.bottom))
            if overlap.width > 0 and overlap.height > 0:
                covered = Bounds(overlap.left - target.left + left, overlap.top - target.top + top,
                                 overlap.right - target.left + left, overlap.bottom - target.top + top)
        clip = cropped, covered
        if clip != self._clip_region or not self._region_matches_locked(api, hwnd, *clip):
            self._clip_window(api, hwnd, *clip)
            self._clip_region = clip
        return self._fills_host(self._client_screen_rect(api, content), target)

    def _region_matches_locked(self, api, hwnd, bounds, covered):
        if covered is None:
            box = w.RECT()
            region_type = api.GetWindowRgnBox(hwnd, ctypes.byref(box))
            return region_type == 2 and Bounds.from_rect(box) == bounds
        gdi = ctypes.WinDLL('gdi32', use_last_error=True)
        gdi.CreateRectRgn.argtypes, gdi.CreateRectRgn.restype = [ctypes.c_int] * 4, w.HANDLE
        gdi.DeleteObject.argtypes, gdi.DeleteObject.restype = [w.HANDLE], w.BOOL
        gdi.CombineRgn.argtypes, gdi.CombineRgn.restype = [w.HANDLE] * 3 + [ctypes.c_int], ctypes.c_int
        gdi.EqualRgn.argtypes, gdi.EqualRgn.restype = [w.HANDLE, w.HANDLE], w.BOOL
        current = expected = mask = None
        try:
            current = self._check_native(gdi.CreateRectRgn(0, 0, 0, 0))
            if api.GetWindowRgn(hwnd, current) == 0:
                return False
            expected = self._check_native(gdi.CreateRectRgn(bounds.left, bounds.top, bounds.right, bounds.bottom))
            mask = self._check_native(gdi.CreateRectRgn(covered.left, covered.top, covered.right, covered.bottom))
            self._check_native(gdi.CombineRgn(expected, expected, mask, 4))  # RGN_DIFF
            return bool(gdi.EqualRgn(current, expected))
        except Exception:
            return False
        finally:
            for handle in (mask, expected, current):
                if handle:
                    gdi.DeleteObject(handle)

    def _clip_window(self, api, hwnd, bounds, covered):
        gdi = ctypes.WinDLL('gdi32', use_last_error=True)
        gdi.CreateRectRgn.argtypes, gdi.CreateRectRgn.restype = [ctypes.c_int] * 4, w.HANDLE
        gdi.DeleteObject.argtypes, gdi.DeleteObject.restype = [w.HANDLE], w.BOOL
        gdi.CombineRgn.argtypes, gdi.CombineRgn.restype = [w.HANDLE] * 3 + [ctypes.c_int], ctypes.c_int
        region = self._check_native(gdi.CreateRectRgn(bounds.left, bounds.top, bounds.right, bounds.bottom))
        try:
            if covered is not None:
                mask = self._check_native(gdi.CreateRectRgn(covered.left, covered.top, covered.right, covered.bottom))
                try:
                    self._check_native(gdi.CombineRgn(region, region, mask, 4))  # RGN_DIFF
                finally:
                    gdi.DeleteObject(mask)
            self._check_native(api.SetWindowRgn(hwnd, region, True))
        except Exception:
            gdi.DeleteObject(region)
            raise

    def ensure_layout(self):
        with self._lock:
            if not self._hwnd: return
            try:
                api=self._windows_api()
                api.IsWindow.argtypes=[w.HWND];api.IsWindow.restype=w.BOOL
                if not api.IsWindow(self._hwnd):
                    raise OSError('HTML window closed')
                self._update_content_layout_locked()
                if not self._content_ready and time.monotonic()>self._content_deadline:
                    self.last_error='HTML 內容尺寸校正逾時'
            except OSError as exc:
                self._content_ready=False
                self.last_error=f'HTML 視窗失效：{type(exc).__name__}'

    def _update_content_layout_locked(self):
        was_ready=self._content_ready
        self._content_ready=self._fit_content_locked(self._hwnd)
        if was_ready and not self._content_ready:
            # A later resize starts its own bounded settling period; it must
            # not inherit an already expired initial-attach deadline.
            self._content_deadline=time.monotonic()+4

    def resize(self,parent_hwnd,width,height):
        with self._lock:
            if self._parent_hwnd and int(parent_hwnd)!=self._parent_hwnd:
                raise ValueError('Cannot move HTML into another host')
            self._parent_hwnd=int(parent_hwnd)
            self._size=(max(1,int(width)),max(1,int(height)))
            if self._hwnd:
                self._update_content_layout_locked()

    @property
    def is_attached(self):
        api = self._windows_api()
        api.IsWindow.argtypes = [ctypes.c_void_p]
        api.IsWindow.restype = ctypes.c_bool
        return bool(self._hwnd and api.IsWindow(self._hwnd) and self._content_ready)

    @property
    def is_active(self):
        return self.is_attached or super().is_active

    def _stop_browser_locked(self):
        self._content_ready=False
        self._clip_region = None
        process, job = self._process, self._job
        try:
            try:
                if self._hwnd and self._park_focus and self._viewport_api().GetForegroundWindow() == self._hwnd:
                    self._park_focus()
            finally:
                super()._stop_browser_locked()
            deadline = time.monotonic() + 1.5
            while job and job.pids() and time.monotonic() < deadline:
                time.sleep(.05)
        finally:
            try:
                if job:
                    job.close()
            finally:
                self._job = None
                if process:
                    process.close()

    def stop(self):
        with self._lock:
            try:
                self._stop_browser_locked()
            finally:
                self._stop_server_locked()
                self._source_path = self._parent_hwnd = None
