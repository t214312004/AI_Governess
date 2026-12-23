"""Production session UI. The original assistant and lifecycle remain the owner.

The base constructor installs the real callbacks, polling and Windows guards.
Only layout and startup-fixed interaction policies are replaced here.
"""
from collections import deque
import ctypes
from dataclasses import replace
import math
from pathlib import Path
import threading
import time
import tkinter as tk

import customtkinter as ctk
from config import config
from core.html_usage import QUOTA_LABELS, quota_message
from core.session_settings import SessionConfig, EFFORT_KEYS
from core.state_machine import State
from core.whiteboard_bridge import format_bridge_message
from llm.base_client import SteerResult
from ui.main_window import VoiceAssistantUI as AssistantWindow
from ui.global_input_monitor import GlobalInputMonitor
from ui.components import icon_image
from ui.session_theme import (SessionIconButton as IconButton, SURFACE as PANEL,
    PRIMARY as GREEN, MUTED, GOLD, BLUE_SOFT, BLUE_LINE, WARM_SOFT,
    label, button, set_phase_style)
from ui.session_layout import build_session_layout
from ui.live2d_controller import session_animator, Live2DController
from ui.embedded_html import GA_ROOTOWNER, NativeHtmlRenderer
from ui.markdown_host import OwnedMarkdownRenderer
from ui.fullscreen_host import FullscreenHost
from ui.window_environment import desktop_available
from utils.logger import get_logger

logger = get_logger(__name__)


class SessionInputMonitor(GlobalInputMonitor):
    def _can_use_widget_bindings(self):
        return False  # Embedded Edge has its own event loop.

    def _is_own_app_foreground(self):
        return self.widget._keyboard_guard_in_scope()


class SessionChatBubble(ctk.CTkFrame):
    def __init__(self, parent, *, text, role, font_size):
        super().__init__(parent, fg_color='transparent')
        user = role == 'user'
        role_row = ctk.CTkFrame(self, fg_color='transparent', height=24)
        role_row.pack(fill='x', padx=3, pady=(5, 5))
        mark = ctk.CTkFrame(role_row, width=22, height=22, corner_radius=8,
                           fg_color=BLUE_SOFT if user else '#EEDBC2')
        mark.pack(side='right' if user else 'left', padx=(5, 0) if user else (0, 6))
        mark.pack_propagate(False)
        if user:
            label(mark, '你', 10, color=GREEN).place(relx=.5, rely=.5, anchor='center')
        else:
            ctk.CTkLabel(mark, text='', image=icon_image('chat', color='#8B6942', size=14),
                         width=14, height=14).place(relx=.5, rely=.5, anchor='center')
            label(role_row, 'Sophia · 愛管家', 11, color=MUTED, height=22).pack(side='left')
        self.bubble = ctk.CTkFrame(self, fg_color=BLUE_SOFT if user else WARM_SOFT,
            border_width=1, border_color=BLUE_LINE if user else '#E9D8C9', corner_radius=14)
        self.bubble.pack(fill='x', pady=(0, 8))
        self.label = label(self.bubble, text, font_size, justify='left', anchor='w', wraplength=300)
        self.label.pack(fill='x', padx=16, pady=14)

    def update_text(self, text):
        self.label.configure(text=text)

    def set_wraplength(self, wraplength):
        self.label.configure(wraplength=max(100, int(wraplength)))


class VoiceAssistantUI(AssistantWindow):
    _steering = None
    _deferred_steer_id = None

    def __init__(self, assistant, session=None):
        self.settings = config.snapshot()
        backend = self.settings['llm']['active_backend']
        selected = self.settings['llm'][backend]
        self.session = session or SessionConfig(backend, selected.get('model', ''),
            selected.get(EFFORT_KEYS.get(backend, 'reasoning_effort'), ''),
            self.settings['interaction']['voice_input'], self.settings['interaction']['voice_output'],
            self.settings['whiteboard']['html_daily_minutes'], self.settings['ui']['chat_font_size'],
            fast_mode=selected.get('fast_mode') is True,
            music_minutes=self.settings['whiteboard'].get('music_daily_minutes', 30))
        voice_input_unavailable_reason = getattr(assistant, 'voice_input_unavailable_reason', None)
        if voice_input_unavailable_reason:
            self.session = replace(self.session, voice_input=False)
        self.manual_mute = not self.session.voice_input
        self.speaker_muted = not self.session.voice_output
        self._wake_word_unavailable_reason = getattr(
            getattr(assistant, 'wake_word', None), 'unavailable_reason', None
        )
        self.pending = deque()
        self._pending_meta = {}
        self._pending_id = 0
        self._tick_job = self._resize_job = self._html_resize_job = self._notice_job = None
        self._html_status_job = None
        self._fullscreen_host = None
        self._fullscreen_resize_job = None
        self._native_root = None
        self.board_visible = False
        self._whiteboard_rendered_content_id = None
        self._quota_failed = set()
        self._budgets = {}
        super().__init__(assistant)
        self.title('愛管家')
        if voice_input_unavailable_reason:
            self.add_message_ui('system', f'{voice_input_unavailable_reason}本次改用文字輸入。')
        elif self.session.voice_input and self._wake_word_unavailable_reason:
            self.add_message_ui('system', f'{self._wake_word_unavailable_reason} 點麥克風即可手動收音。')
        self._tick_job = self.after(250, self.tick)

    def _setup_ui(self):
        build_session_layout(self)
        # Keep all established callbacks and history helpers on their real widgets.
        self.main_frame, self.left_panel, self.right_panel = self.shell, self.stage, self.chat
        self.stage_card, self.image_frame, self.image_label = self.stage, self.scene, self.scene_label
        self.chat_scroll, self.text_input = self.messages, self.input
        self.whiteboard_panel, self.whiteboard_body = self.board, self.board_body
        self.whiteboard_title_label = self.board_title
        self.board_sound = IconButton(self.board_toolbar, 'speaker', self._toggle_html_sound, tip='白板音效')
        self.board_reload = IconButton(self.board_toolbar, 'reload', self._reload_whiteboard_html, tip='重新載入白板')
        self.whiteboard_markdown_renderer.clear()
        self.whiteboard_markdown_renderer = OwnedMarkdownRenderer()
        self.html_whiteboard_renderer.stop()
        manager = getattr(self.assistant, 'whiteboard_manager', None)
        state_dir = manager.state_dir if manager else Path(self.assistant.app_dir) / 'whiteboard_state'
        self.animator = session_animator(self, state_dir)
        self.html_whiteboard_renderer = NativeHtmlRenderer(state_dir,
            duck_volume=self.settings['whiteboard']['html_audio_duck_volume'], ui_post=self._post_to_ui,
            park_focus=self._park_whiteboard_focus, restore_focus=self._restore_whiteboard_focus,
            overlay_hwnd=self._whiteboard_overlay_hwnd,
            message_handler=getattr(self, '_submit_whiteboard_message', None), bridge_source='html',
            bridge_active_checker=getattr(self, '_is_html_bridge_active', None))
        if manager:
            for content_type in QUOTA_LABELS:
                try:
                    self._budgets[content_type] = manager.usage_budget(content_type)
                except (OSError, ValueError, KeyError, TypeError):
                    self._quota_failed.add(content_type)
                    self.notify(quota_message(content_type, 'error'))
        self.input_monitor = SessionInputMonitor(self.assistant.on_user_activity, widget=self)
        self._voice_mode = self.session.voice_input
        self.board_body.bind('<Configure>', self.resize_html)
        if self.settings['schedule']['enabled']:
            self.schedule_button = IconButton(self.chat_header_holder, 'calendar', self._toggle_schedule_panel, tip='排程')
            self.schedule_button.pack(side='right', padx=4)
            self._build_schedule_panel(self.shell)
            for sequence in ('<Map>', '<Unmap>', '<Configure>'):
                tk.Misc.bind(self.schedule_panel, sequence, self.resize_html, add='+')
        self._setup_music()

    def _setup_music(self):
        if not self.settings.get('music',{}).get('enabled',True):
            return
        from core.music_manager import MusicManager
        from core.music_worker import MusicWorker
        from ui.music_player_renderer import MusicPlayerRenderer
        import sqlite3
        self.music_button=IconButton(self.chat_header_holder,'music',self.open_music,tip='音樂小天地')
        self.music_button.pack(side='right',padx=4)
        try:
            music_manager=MusicManager(self.assistant.app_dir,self.settings)
            board=getattr(self.assistant,'whiteboard_manager',None)
            state_dir=board.state_dir if board else Path(self.assistant.app_dir)/'whiteboard_state'
            music_renderer=MusicPlayerRenderer(state_dir,music_manager,board,config.snapshot,
                duck_volume=self.settings['whiteboard']['html_audio_duck_volume'],ui_post=self._post_to_ui,
                park_focus=self._park_whiteboard_focus,restore_focus=self._restore_whiteboard_focus,
                overlay_hwnd=self._whiteboard_overlay_hwnd,
                message_handler=getattr(self,'_submit_whiteboard_message',None),bridge_source='music')
        except (OSError,ValueError,sqlite3.Error):
            logger.warning('Music library could not be opened; conversation remains available.')
            self._music_startup_error='音樂曲庫無法開啟，請檢查初始設定的曲庫路徑與可寫入權限。'
            return
        self.music_manager=music_manager
        self.music_renderer=music_renderer
        self.assistant.music_manager=self.music_manager
        self.music_worker=MusicWorker(self.music_manager,config.snapshot)
        self.music_worker.start()

    def open_music(self):
        manager=getattr(self.assistant,'whiteboard_manager',None)
        if not manager or 'music_manager' not in self.__dict__:
            self.notify(self.__dict__.get('_music_startup_error','音樂播放器尚未就緒。'))
            return
        self._account_budget(False)
        result=manager.show_music()
        if result['status']=='shown':
            self.music_manager.player_open(result['content_id'])
            self._whiteboard_active_mtime_ns=manager.active_mtime_ns()
            self._render_whiteboard_state(manager.get_active())
        else:
            self.notify(result.get('message_for_user','無法開啟播放器。'))

    def _apply_panel_split(self):
        if not hasattr(self, 'shell'):
            return
        scale = self.shell._get_widget_scaling()
        width = self.shell.winfo_width() / scale
        chat_width = min(460, max(360, int(width * .30)))
        self.shell.grid_columnconfigure(0, weight=1)
        self.shell.grid_columnconfigure(1, weight=0, minsize=chat_width)
        self.chat.configure(width=chat_width)
        self._update_right_panel_text_layout()

    def _update_right_panel_text_layout(self):
        if hasattr(self, 'chat_scroll'):
            width = self.chat.winfo_width() / self.chat._get_widget_scaling()
            self._update_chat_bubble_wraplengths(max(100, int(width) - 44))

    def _update_context_chips(self):
        pass  # Startup selections are displayed in the main header.

    def schedule_resize(self, event=None):
        self._schedule_stage_image_layout_update()

    def _update_stage_image_layout(self):
        if hasattr(self, 'animator') and not self._is_closing():
            scale = self.scene._get_widget_scaling()
            self.animator.set_image_size(max(1, int(self.scene.winfo_width() / scale)),
                                         max(1, int(self.scene.winfo_height() / scale)))

    def _update_state_logic(self, state):
        self._current_state = state
        names = {State.IDLE_LISTEN: '待機', State.HOT_LISTEN: '聆聽',
                 State.COLLECTING: '聆聽', State.SENDING: '思考', State.SPEAKING: '回應'}
        self.phase_label.configure(text='●  ' + names.get(state, '待機'))
        set_phase_style(self.phase_label, state)
        self.animator.set_state(state)
        self._sync_whiteboard_audio_ducking(state)
        self._refresh_interaction_controls()

    def _focus_composer(self, event=None):
        # The right pane's non-editable widgets also select the composer.
        self.input.focus_force()

    def _park_whiteboard_focus(self):
        if not self._is_closing():
            self.stage.focus_force()

    def _restore_whiteboard_focus(self):
        if not self._is_closing():
            widget = self.focus_lastfor()
            if widget is not None:
                widget.focus_force()

    def _whiteboard_overlay_hwnd(self):
        panel = self.__dict__.get('schedule_panel')
        return panel.winfo_id() if panel is not None and panel.winfo_ismapped() else None

    def _visible_board_renderer(self):
        if self.board_visible:
            state = (self._whiteboard_current_state or {}).get('content_type')
            if state == 'html':
                return self.html_whiteboard_renderer
            if state == 'music':
                return self.__dict__.get('music_renderer')
        return None

    def _focus_clicked_region(self, event):
        widget = event.widget
        while widget is not None:
            if widget is self.input._textbox:
                return
            if isinstance(widget, (tk.Entry, tk.Text)):
                widget.focus_force()
                return
            if widget is self.chat:
                self._focus_composer()
                return
            if widget is self.stage:
                renderer = self._visible_board_renderer()
                if renderer is None or not renderer.focus():
                    self._park_whiteboard_focus()
                return
            widget = getattr(widget, 'master', None)

    def _reload_whiteboard_html(self):
        self._account_budget(False)
        self._cancel_html_status_check()
        content_type = (self._whiteboard_current_state or {}).get('content_type')
        if content_type in QUOTA_LABELS and self._close_board_if_quota_blocked(content_type):
            return
        if content_type == 'music' and 'music_renderer' in self.__dict__:
            self.music_renderer.reload()
            return
        super()._reload_whiteboard_html()

    @property
    def mic_muted(self):
        return not self.session.voice_input or self.manual_mute or self._speech_active()

    def _speech_active(self):
        return not self.speaker_muted and (self._current_state == State.SPEAKING or
                                          self.assistant.audio_player.is_playing)

    def _mic_starts_manual_capture(self):
        return self._wake_word_unavailable_reason and self._current_state in (State.IDLE_LISTEN, State.HOT_LISTEN)

    def _refresh_interaction_controls(self):
        if not hasattr(self, 'mic'):
            return
        self.mic.set_status(self.mic_muted, not self.session.voice_input,
            '固定文字輸入' if not self.session.voice_input else '打斷並收音' if self._speech_active()
            else '開始收音' if self._mic_starts_manual_capture()
            else '開啟麥克風' if self.mic_muted else '關閉麥克風')
        self.speaker.set_status(self.speaker_muted, not self.session.voice_output,
            '固定文字輸出' if not self.session.voice_output else '開啟播音' if self.speaker_muted else '關閉播音')
        self.input.configure(state='normal')

    def toggle_mic(self):
        if not self.session.voice_input:
            return
        if self._speech_active():
            self.manual_mute = False
            self.assistant.set_microphone_muted(False)
            if not self.assistant.interrupt(resume_collecting=True, source='ui'):
                self.assistant.begin_manual_capture()
        elif self._mic_starts_manual_capture():
            if self.manual_mute:
                self.manual_mute = False
                self.assistant.set_microphone_muted(False)
            self.assistant.begin_manual_capture()
        else:
            self.manual_mute = not self.manual_mute
            self.assistant.set_microphone_muted(self.manual_mute)
        self._refresh_interaction_controls()

    def toggle_speaker(self):
        if self.session.voice_output:
            self.speaker_muted = not self.speaker_muted
            self.assistant.set_output_muted(self.speaker_muted)
            self._refresh_interaction_controls()

    def send(self):
        text = self.input.get('1.0', 'end').strip()
        if not text:
            return 'break'
        if len(text) > 8000 or len(self.pending) >= 10:
            self.notify('每則最多 8,000 字，最多排隊 10 則')
            return 'break'
        self._pending_id += 1
        self.pending.append((self._pending_id, text))
        self.input.delete('1.0', 'end')
        self.dispatch()
        return 'break'

    def dispatch(self):
        steering = self._steering if self._steering is not None else {}
        while self.pending:
            ident, _text = self.pending[0]
            future = steering.get(ident)
            if future is None or not future.done():
                break
            steering.pop(ident)
            try:
                result = future.result()
            except Exception:
                logger.exception('Could not confirm delivery of a follow-up.')
                result = SteerResult.UNCONFIRMED
            if result in {SteerResult.ACCEPTED, SteerResult.UNCONFIRMED}:
                self._show_sent_message()
                if result is SteerResult.UNCONFIRMED:
                    self.notify('後端未確認收到補充訊息，請留意這回合的回覆。')
            else:
                if result is SteerResult.REJECTED:
                    self._deferred_steer_id = ident
                break
        if self.pending:
            pending_meta = self.__dict__.get('_pending_meta')
            pending_meta = pending_meta if isinstance(pending_meta, dict) else {}
            ident, text = self.pending[0]
            meta = pending_meta.get(ident)
            system_context = meta.get('system_context') if isinstance(meta, dict) else None
            if self.assistant.can_accept_text_message():
                if (ident not in steering and not any(not future.done() for future in steering.values())
                        and not self.assistant.audio_player.is_playing):
                    try:
                        if system_context:
                            accepted, reason = self.assistant.send_text_message(text, system_context=system_context)
                        else:
                            accepted, reason = self.assistant.send_text_message(text)
                    except Exception:
                        logger.exception('Failed to submit queued text; retaining the message.')
                        accepted, reason = False, 'unavailable'
                    if accepted:
                        self._show_sent_message()
                    elif reason != 'busy':
                        self.notify('後端尚未就緒，訊息保留在待送清單')
            else:
                for follow_up_id, follow_up in self.pending:
                    if follow_up_id in pending_meta or follow_up_id == self._deferred_steer_id:
                        break
                    if follow_up_id not in steering:
                        future = self.assistant.steer_text_message(follow_up)
                        if future is not None:
                            steering[follow_up_id] = future
                            self._steering = steering
                        break
        self._refresh_pending()

    def _show_sent_message(self):
        ident, text = self.pending.popleft()
        pending_meta = self.__dict__.get('_pending_meta')
        if isinstance(pending_meta, dict):
            pending_meta.pop(ident, None)
        self._add_bubble_logic('user', text)

    def _is_html_bridge_active(self):
        if self._is_closing():
            return False
        manager = getattr(self.assistant, 'whiteboard_manager', None)
        if manager is None:
            return False
        try:
            active = manager.get_active()
        except (OSError, ValueError, TypeError):
            return False
        renderer = self.__dict__.get('html_whiteboard_renderer')
        expected_id = getattr(renderer, 'content_id', None)
        return bool(
            active
            and active.get('content_type') == 'html'
            and not active.get('hidden')
            and (not expected_id or active.get('content_id') == expected_id)
        )

    def _submit_whiteboard_message(self, envelope):
        done = threading.Event()
        gate = threading.Lock()
        outcome = {}
        if not self._post_to_ui(self._enqueue_bridge_message_on_ui, envelope, outcome, gate, done):
            return {
                'accepted': False,
                'status': 'unavailable',
                'message_for_user': '愛管家主視窗目前無法接收訊息。',
            }
        if not done.wait(timeout=3.0):
            with gate:
                return outcome.setdefault('result', {
                    'accepted': False,
                    'status': 'unavailable',
                    'message_for_user': '愛管家目前忙碌中，請稍後再試。',
                })
        return outcome.get('result') or {
            'accepted': False,
            'status': 'unavailable',
            'message_for_user': '愛管家暫時無法接收訊息，請稍後再試。',
        }

    def _enqueue_bridge_message_on_ui(self, envelope, outcome, gate, done):
        try:
            if self._is_closing():
                outcome['result'] = {
                    'accepted': False,
                    'status': 'unavailable',
                    'message_for_user': '愛管家正在關閉，無法接收新訊息。',
                }
                return
            source = str(envelope.get('source') or 'html')
            expected_id = envelope.get('content_id')
            manager = getattr(self.assistant, 'whiteboard_manager', None)
            active = None
            if manager is not None:
                try:
                    active = manager.get_active()
                except (OSError, ValueError, TypeError):
                    active = None
                if (
                    not active
                    or active.get('hidden')
                    or active.get('content_type') != source
                    or (expected_id and active.get('content_id') != expected_id)
                ):
                    outcome['result'] = {
                        'accepted': False,
                        'status': 'renderer_unavailable',
                        'message_for_user': '目前白板未顯示，無法傳送訊息。',
                    }
                    return
            if len(self.pending) >= 10:
                outcome['result'] = {
                    'accepted': False,
                    'status': 'queue_full',
                    'message_for_user': '待送清單已滿（最多 10 則），請等愛管家回覆後再試。',
                }
                return
            board_title = (active or {}).get('title') or ''
            try:
                display_text, system_context = format_bridge_message(envelope, board_title=board_title)
            except ValueError as exc:
                outcome['result'] = {
                    'accepted': False,
                    'status': 'invalid_request',
                    'message_for_user': str(exc),
                }
                return
            music_proposal = envelope.get('kind') == 'music_request'
            queued_message = ('已加入待送清單，Sophia 回覆完就會審核並為你製作。' if music_proposal
                              else '已加入待送清單，愛管家有空就會回覆。')
            with gate:
                if 'result' in outcome:
                    return  # The HTTP caller already timed out. Leave the queue untouched.
                self._pending_id += 1
                ident = self._pending_id
                self.pending.append((ident, display_text))
                self._pending_meta[ident] = {'system_context': system_context}
                outcome['result'] = {'accepted': True, 'status': 'queued', 'message_for_user': queued_message}
            self.dispatch()
            if not any(item[0] == ident for item in self.pending):
                message = ('已送給 Sophia 審核與調整，請看右側對話區。' if music_proposal
                           else '已送給愛管家處理，請看右側對話區。')
                outcome['result'] = {'accepted': True, 'status': 'sent', 'message_for_user': message}
        except Exception:
            logger.exception('Failed to enqueue message from HTML bridge.')
            outcome.setdefault('result', {
                'accepted': False,
                'status': 'unavailable',
                'message_for_user': '愛管家暫時無法接收訊息，請稍後再試。',
            })
        finally:
            done.set()

    def _refresh_pending(self):
        steering_ids = frozenset(self._steering or ())
        signature = (steering_ids, tuple(self.pending))
        if signature == self._queue_signature:
            return
        self._queue_signature = signature
        for child in self.queue_frame.winfo_children():
            child.destroy()
        if not self.pending:
            self.queue_frame.grid_remove()
            return
        self.queue_frame.configure(height=56 + min(100, len(self.pending)*32))
        self.queue_frame.pack_propagate(False)
        self.queue_frame.grid()
        if not steering_ids:
            button(self.queue_frame, f'打斷並送出 · {len(self.pending)}', self.interrupt_send,
                   height=32).pack(fill='x', padx=10, pady=8)
        else:
            button(self.queue_frame, '停止目前回合',
                   lambda: self.assistant.interrupt(source='ui'),
                   height=32).pack(fill='x', padx=10, pady=8)
        items = ctk.CTkScrollableFrame(self.queue_frame, height=min(100, len(self.pending)*32),
            fg_color='transparent', scrollbar_button_color='#CDBBA7')
        items.pack(fill='both', expand=True, padx=6, pady=(0, 8))
        for ident, text in self.pending:
            row = ctk.CTkFrame(items, fg_color='transparent')
            row.pack(fill='x', padx=10, pady=2)
            preview = f'傳送中 · {text[:24]}' if ident in steering_ids else text[:24]
            label(row, preview, 12, wraplength=240, anchor='w').pack(side='left', fill='x', expand=True)
            if ident not in steering_ids:
                IconButton(row, 'close', lambda ident=ident: self.cancel_message(ident),
                           tip='取消待送訊息', width=28, height=28).pack(side='right')

    def cancel_message(self, ident):
        if self._steering and ident in self._steering:
            return
        self.pending = deque(item for item in self.pending if item[0] != ident)
        pending_meta = self.__dict__.get('_pending_meta')
        if isinstance(pending_meta, dict):
            pending_meta.pop(ident, None)
        self._refresh_pending()

    def interrupt_send(self):
        if self.pending and not self._steering:
            self._deferred_steer_id = self.pending[0][0]
            self.assistant.interrupt(source='ui')
            self.dispatch()  # A cancelled request must finish releasing its lock first.

    def notify(self, text):
        self.notice.configure(text=text)
        self.notice.grid()
        if self._notice_job:
            self.after_cancel(self._notice_job)
        self._notice_job = self.after(7000, self._clear_notice)

    def _clear_notice(self):
        self._notice_job = None
        self.notice.grid_remove()

    def _add_bubble_logic(self, role, text, **kwargs):
        super()._add_bubble_logic(role, text, **kwargs)
        self._update_right_panel_text_layout()

    def _create_chat_bubble(self, parent, *, text, role):
        return SessionChatBubble(parent, text=text, role=role, font_size=self.session.chat_font)

    def _schedule_chat_scroll_to_latest(self):
        if self.chat_scroll._parent_canvas.yview()[1] > .95:
            super()._schedule_chat_scroll_to_latest()

    def _render_whiteboard_state(self, state):
        self._account_budget(False)
        self._whiteboard_current_state = state
        if not state:
            self._clear_whiteboard_overlay()
            return
        if state.get('hidden', False):
            if self._whiteboard_rendered_content_id != state.get('content_id'):
                self._clear_whiteboard_body()
                self._whiteboard_rendered_content_id = None
            self._hide_board_display()
            return
        content_type = state.get('content_type')
        metered = content_type in QUOTA_LABELS
        for control in (self.board_sound, self.board_reload):
            control.pack_forget()
            if metered:
                control.pack(side='right', padx=4, before=self.board_title)
        if metered and self._close_board_if_quota_blocked(content_type, refresh=True):
            return
        self.board_visible = True
        self.restore_button.place_forget()
        self.board_title.configure(text=state.get('title') or '白板')
        self.board.grid(row=0, column=0, sticky='nsew', padx=8, pady=8)
        self.board.tkraise()
        self._set_whiteboard_input_monitor_paused(True)
        self._sync_whiteboard_keyboard_guard()
        if metered:
            self._update_quota_display(content_type)
            self.quota_row.grid()
        else:
            self.quota_row.grid_remove()
        if content_type == 'music':
            if 'music_renderer' not in self.__dict__:
                self._render_whiteboard_error('音樂功能未啟用，請重新開啟初始設定。')
                return
            self.board_sound.set_status(self.music_renderer.is_muted,False,'音樂音效')
            self._render_music(state)
        elif content_type == 'html':
            self.board_sound.set_status(self.html_whiteboard_renderer.is_muted, False, '白板音效')
            self._render_whiteboard_html(state)
        else:
            if self._whiteboard_rendered_content_id == state.get('content_id'):
                return  # Preserve the existing document and scroll position.
            if state.get('content_type') == 'markdown':
                self._render_whiteboard_markdown(state)
            elif state.get('content_type') == 'image':
                self._render_whiteboard_image(state)
            self._whiteboard_rendered_content_id = state.get('content_id')

    def _toggle_html_sound(self):
        renderer=self.music_renderer if (self._whiteboard_current_state or {}).get('content_type')=='music' and 'music_renderer' in self.__dict__ else self.html_whiteboard_renderer
        muted = renderer.toggle_muted()
        self.board_sound.set_status(muted, False, '白板音效')

    def _sync_whiteboard_audio_ducking(self,state):
        super()._sync_whiteboard_audio_ducking(state)
        if 'music_renderer' in self.__dict__:
            self.music_renderer.set_ducked(state in (State.SPEAKING,State.COLLECTING,State.HOT_LISTEN))

    def _render_music(self,state):
        if (self._whiteboard_rendered_content_id==state['content_id'] and self.music_renderer.is_active):
            if state.get('reload_token')!=self.__dict__.get('_music_reload_token'):
                self.music_renderer.reload()
                self._music_reload_token=state.get('reload_token')
            return
        self._clear_whiteboard_body()
        self._music_host=tk.Frame(self.board_body,bg=PANEL)
        self._music_host.pack(fill='both',expand=True)
        self.update_idletasks()
        self.music_renderer.set_ducked(self._current_state in (State.SPEAKING,State.COLLECTING,State.HOT_LISTEN))
        self.music_renderer.show_music(self._music_host.winfo_id(),state['content_id'],
            max(1,self._music_host.winfo_width()),max(1,self._music_host.winfo_height()))
        self._whiteboard_rendered_content_id=state['content_id']
        self._music_reload_token=state.get('reload_token')
        self.after(100,self._check_music_attach,state['content_id'],0)

    def _check_music_attach(self,content_id,attempt):
        state=self.__dict__.get('_whiteboard_current_state') or {}
        if self._is_closing() or not self.board_visible or state.get('content_type')!='music' or state.get('content_id')!=content_id:
            return
        if self.music_renderer.last_error:
            self._render_whiteboard_error(self.music_renderer.last_error)
        elif self.music_renderer.is_attached:
            return
        elif attempt<160:
            self.after(100,self._check_music_attach,content_id,attempt+1)
        else:
            self._render_whiteboard_error('音樂播放器啟動逾時，請確認 Microsoft Edge 可正常啟動。')

    def _close_board_if_quota_blocked(self, content_type, *, refresh=False):
        budget = self._budgets.get(content_type)
        if refresh and budget is not None and content_type not in self._quota_failed:
            try:
                budget.refresh()
            except (OSError, ValueError, KeyError, TypeError):
                logger.exception('Failed to read daily %s quota.', content_type)
                self._quota_failed.add(content_type)
        if budget is None or content_type in self._quota_failed:
            status = 'error'
        elif budget.remaining > 0:
            return False
        else:
            status = 'disabled' if budget.limit == 0 else 'exhausted'
        self._clear_whiteboard_overlay()
        self.close_board()
        self.notify(quota_message(content_type, status))
        return True

    def _update_quota_display(self, content_type):
        budget = self._budgets[content_type]
        remaining = math.ceil(budget.remaining)
        self.quota_label.configure(text=f'{remaining//60:02}:{remaining%60:02}')
        self.quota_bar.set(budget.remaining / max(1, budget.limit))
        self.quota_bar.configure(progress_color=GOLD if remaining <= budget.limit * .15 else GREEN)

    def _cancel_html_status_check(self):
        if self._html_status_job:
            self.after_cancel(self._html_status_job)
            self._html_status_job = None

    def _schedule_whiteboard_html_status(self, content_id, attempt):
        self._cancel_html_status_check()
        generation = self.html_whiteboard_renderer._generation
        self._html_status_job = self.after(100, self._check_whiteboard_html_status,
            content_id, attempt, generation)

    def _check_whiteboard_html_status(self, content_id, attempt, generation=None):
        self._html_status_job = None
        state = self._whiteboard_current_state or {}
        renderer = self.html_whiteboard_renderer
        if (self._is_closing() or not self.board_visible or state.get('content_type') != 'html'
                or state.get('content_id') != content_id
                or (generation is not None and renderer._generation != generation)):
            return
        if renderer.last_error:
            self._render_whiteboard_error(renderer.last_error)
        elif renderer.is_attached:
            return
        elif attempt >= 160:
            self._render_whiteboard_error('HTML 白板啟動逾時，請確認 Microsoft Edge 可以正常開啟。')
        else:
            self._schedule_whiteboard_html_status(content_id, attempt + 1)

    def _render_whiteboard_html(self, state):
        self._clear_whiteboard_body()
        self._html_host = tk.Frame(self.board_body, bg=PANEL)
        self._html_host.pack(fill='both', expand=True)
        self.html_whiteboard_renderer.set_content_id(state.get('content_id'))
        super()._render_whiteboard_html(state)

    def _clear_whiteboard_body(self, *, stop_html=True):
        self._cancel_html_status_check()
        if stop_html and 'music_renderer' in self.__dict__:
            self.music_renderer.stop()
        # The legacy HTML method clears before showing. Its new host must survive.
        if not stop_html and hasattr(self, '_html_host') and self._html_host.winfo_exists():
            self.whiteboard_markdown_renderer.clear()
            self._whiteboard_image_ref = None
            return
        super()._clear_whiteboard_body(stop_html=stop_html)

    def _whiteboard_html_geometry(self):
        self.update_idletasks()
        host = self._html_host
        return host.winfo_id(), max(1, host.winfo_width()), max(1, host.winfo_height())

    def _clear_whiteboard_overlay(self):
        self.board_visible = False
        self._whiteboard_rendered_content_id = None
        self.board.grid_remove()
        self.restore_button.place_forget()
        self._set_whiteboard_input_monitor_paused(False)
        self._clear_whiteboard_body()

    def _hide_board_display(self):
        self._account_budget(False)
        self._cancel_html_status_check()
        self.board_visible = False
        if (self._whiteboard_current_state or {}).get('content_type') == 'html':
            self.html_whiteboard_renderer.stop()
        elif (self._whiteboard_current_state or {}).get('content_type') == 'music' and 'music_renderer' in self.__dict__:
            self.music_renderer.stop()
            self._whiteboard_rendered_content_id=None
        self.board.grid_remove()
        self.restore_button.place(x=18, rely=1, y=-18, anchor='sw')
        self.restore_button.lift()
        self._set_whiteboard_input_monitor_paused(False)

    def restore_board(self):
        self._set_board_hidden(False)

    def hide_board(self):
        self._set_board_hidden(True)

    def _set_board_hidden(self, hidden):
        manager = self.assistant.whiteboard_manager
        state = self._whiteboard_current_state or {}
        self._account_budget(False)
        try:
            result = (manager.hide if hidden else manager.restore)(state.get('content_id'))
            self._whiteboard_active_mtime_ns = manager.active_mtime_ns()
            self._render_whiteboard_state(manager.get_active())
            if result.get('status') not in ('hidden', 'restored', 'empty'):
                self.notify(result.get('message_for_user') or '白板顯示狀態未變更')
        except Exception:
            logger.exception('Failed to change whiteboard visibility.')
            self.notify('白板顯示狀態未變更，請稍後再試')

    def close_board(self):
        self._account_budget(False)
        self._close_whiteboard_from_ui()

    def resize_html(self, event=None):
        if self._html_resize_job:
            self.after_cancel(self._html_resize_job)
        self._html_resize_job = self.after(80, self._resize_board_now)

    def _resize_board_now(self):
        self._html_resize_job = None
        self._update_whiteboard_layout()

    def _update_whiteboard_layout(self):
        if not self.board_visible:
            return
        state = self._whiteboard_current_state or {}
        if state.get('content_type')=='music' and hasattr(self,'_music_host') and 'music_renderer' in self.__dict__:
            self.music_renderer.resize(self._music_host.winfo_id(),max(1,self._music_host.winfo_width()),max(1,self._music_host.winfo_height()))
        elif state.get('content_type') == 'html' and hasattr(self, '_html_host'):
            self.html_whiteboard_renderer.resize(*self._whiteboard_html_geometry())
        elif state.get('content_type') == 'image':
            self._render_whiteboard_image(state)
        else:
            self.whiteboard_markdown_renderer.resize()

    def _account_budget(self, active=None):
        content_type = (self._whiteboard_current_state or {}).get('content_type')
        budget = self._budgets.get(content_type)
        if budget is None or content_type in self._quota_failed:
            return
        settle = active is not None
        if active is None:
            renderer = self._visible_board_renderer()
            active = (renderer is not None and renderer.is_attached
                      and self.state() != 'iconic' and desktop_available())
        try:
            budget.tick(active, settle=settle)
        except (OSError, ValueError, KeyError, TypeError):
            logger.exception('Failed to save daily %s quota.', content_type)
            self._quota_failed.add(content_type)

    def tick(self):
        self._tick_job = None
        if self._is_closing():
            return
        try:
            self._tick_session()
        except Exception:
            logger.exception('Session polling failed; retrying on the next tick.')
        finally:
            if not self._is_closing():
                self._tick_job = self.after(250, self.tick)

    def _tick_session(self):
        content_type = (self._whiteboard_current_state or {}).get('content_type')
        if self.board_visible and content_type in QUOTA_LABELS:
            renderer = self._visible_board_renderer()
            if renderer is not None:
                renderer.ensure_layout()
            self._account_budget()
            if not self._close_board_if_quota_blocked(content_type):
                self._update_quota_display(content_type)
        if 'music_worker' in self.__dict__:
            for job in self.music_worker.notifications():
                message=(f'新旋律「{job["title"]}」已加入音樂曲庫，可以按音樂圖示試聽。' if job['status']=='completed' else
                         f'「{job["title"]}」已取消。' if job['status']=='cancelled' else
                         f'「{job["title"]}」未能確認創作完成，沒有自動重試；可在音樂曲庫查看。')
                self.add_message_ui('system',message)
                self.music_worker.acknowledge_notification(job['job_id'])
                self.notify(message)
        self.dispatch()
        self._refresh_interaction_controls()

    def _update_schedule_pending_badge(self, pending_count=None):
        if hasattr(self, 'schedule_button'):
            manager = getattr(self.assistant, 'schedule_manager', None)
            count = pending_count if pending_count is not None else manager.count_pending_reports() if manager else 0
            self.schedule_button.tip = f'排程 · 待讀 {count}' if count else '排程'

    def _set_fullscreen(self, enabled):
        if not enabled:
            return
        self.update_idletasks()
        self.minsize(0, 0)
        self.attributes('-fullscreen', True)
        self.update_idletasks()
        self._fullscreen_host = FullscreenHost(self.winfo_id())
        self._fullscreen_host.fit()
        self._native_root = self._fullscreen_host.hwnd
        self.bind('<Configure>', self._schedule_fullscreen_fit, add='+')
        self._set_display_awake(True)
        self._set_screensaver_block(True)
        self._set_keyboard_shortcut_block(True)
        self._schedule_window_mode_layout_refresh()

    def _schedule_fullscreen_fit(self, event=None):
        if event is not None and event.widget is not self:
            return
        if not self._is_closing() and self._fullscreen_host and not self._fullscreen_resize_job:
            self._fullscreen_resize_job = self.after_idle(self._fit_fullscreen)

    def _fit_fullscreen(self):
        self._fullscreen_resize_job = None
        if self._fullscreen_host and not self._is_closing():
            self._fullscreen_host.fit()

    def _configure_fullscreen_exit_shortcuts(self):
        self._fullscreen_exit_shortcuts = self._normalize_fullscreen_shortcuts(['ALT+F4'])
        self.bind('<Alt-F4>', self._handle_fullscreen_exit_shortcut)
        self.bind('<F11>', lambda event: 'break')
        self.bind('<Escape>', lambda event: 'break')

    def _configure_fullscreen_enter_shortcuts(self):
        self._fullscreen_enter_shortcuts = ()

    def _handle_fullscreen_exit_shortcut(self, event=None):
        self._close_session()
        return 'break'

    def _on_close_requested(self):
        pass  # A session has no window close control; only the Alt+F4 binding exits.

    @staticmethod
    def _should_block_fullscreen_keyboard_shortcut(vk_code, flags=0, ctrl_down=False):
        # Plain Escape belongs to IME composition and the active web control.
        return vk_code == 0x7A or AssistantWindow._should_block_fullscreen_keyboard_shortcut(vk_code, flags, ctrl_down)

    def _keyboard_guard_in_scope(self):
        if self._is_closing():
            return False
        if GlobalInputMonitor._is_own_app_foreground():
            return True
        api = ctypes.windll.user32
        api.GetForegroundWindow.restype = ctypes.c_void_p
        api.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        api.GetAncestor.restype = ctypes.c_void_p
        hwnd = api.GetForegroundWindow()
        if hwnd and self._native_root and api.GetAncestor(hwnd, GA_ROOTOWNER) == self._native_root:
            return True
        return False

    def _configure_whiteboard_keyboard_forwarding(self):
        # Clicks inside the owned Edge window use Windows' native activation.
        self.bind('<Button-1>', self._focus_clicked_region, add='+')

    def _forward_captured_whiteboard_key(self, *args, **kwargs):
        return False

    def _close_session(self):
        if self._is_closing():
            return
        self._account_budget(False)
        self._begin_ui_shutdown()
        self.pending.clear()
        pending_meta = self.__dict__.get('_pending_meta')
        if isinstance(pending_meta, dict):
            pending_meta.clear()
        for cleanup in (self.whiteboard_markdown_renderer.clear, self.input_monitor.stop,
                self.html_whiteboard_renderer.stop, lambda: self._set_keyboard_shortcut_block(False),
                lambda: self._set_screensaver_block(False), lambda: self._set_display_awake(False),
                self.animator.destroy):
            try:
                cleanup()
            except Exception:
                logger.exception('Session resource cleanup failed.')
        # This root owns its Tcl interpreter and all scheduled widgets.
        for job in self.tk.call('after', 'info'):
            self.tk.call('after', 'cancel', job)
        self.destroy()

    def destroy(self):
        if isinstance(self.__dict__.get('animator'), Live2DController):
            self.animator.destroy()
        if 'music_renderer' in self.__dict__:
            self.music_renderer.stop()
        if 'music_worker' in self.__dict__:
            self.music_worker.stop()
        super().destroy()

    def _remove_fullscreen_screen_guard(self):
        hwnd = self.__dict__.get('_screen_guard_hwnd')
        previous = self.__dict__.get('_screen_guard_prev_wndproc')
        proc = self.__dict__.get('_screen_guard_proc')
        if hwnd and previous and proc:
            _, setter = self._get_window_long_accessors()
            if not setter(hwnd, -4, previous):
                # Never free a callback while the live HWND still refers to it.
                raise RuntimeError('無法還原 screen guard WindowProc')
        self._screen_guard_hwnd = self._screen_guard_prev_wndproc = self._screen_guard_proc = None
