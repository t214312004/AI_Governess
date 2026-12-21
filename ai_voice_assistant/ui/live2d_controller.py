"""Switch the session stage only after the embedded model draws a frame."""
import os
import time
import tkinter as tk

from core.audio_player import AudioPlayer
from core.state_machine import State
from ui.live2d_renderer import Live2DRenderer, PACKAGE
from ui.theme import SURFACE
from utils.logger import get_logger

logger = get_logger(__name__)


def session_animator(window, state_dir):
    fallback = window.animator
    player = getattr(window.assistant, 'audio_player', None)
    if (os.name != 'nt' or not window.settings['ui'].get('live2d_enabled', True)
            or not isinstance(player, AudioPlayer)):
        return fallback
    if not (PACKAGE / 'manifest.json').is_file():
        logger.info('Live2D 未安裝，使用原動圖。請參考 live2d/README.md 及 live2d/install.cmd。')
        return fallback
    return Live2DController(window, state_dir, player, fallback)


class Live2DController:
    def __init__(self, window, state_dir, player, fallback):
        self.window, self.state_dir, self.player = window, state_dir, player
        # The session constructs the stage before VoiceAssistant.start opens
        # PortAudio. Reduce audio left in the hardware queue after interruption.
        self.player.prefer_low_latency = True
        self.fallback = fallback
        self.state = State.IDLE_LISTEN
        self.size = fallback.image_size
        self.frame = self.renderer = None
        self.active = False
        self.retry_available = True
        self.job = window.after(200, self._tick)

    def set_state(self, state):
        self.state = state
        if self.renderer:
            self.renderer.state = state.name
        if not self.active:
            self.fallback.set_state(state)

    def set_image_size(self, width, height):
        self.size = width, height
        if not self.active:
            self.fallback.set_image_size(width, height)
        elif self.frame.winfo_viewable():
            self.renderer.ensure_layout()

    def _start(self):
        self.renderer = Live2DRenderer(self.state_dir, self.player, self.fallback.foreground_y_offset_px,
                                       self.window._post_to_ui)
        self.renderer.state = self.state.name
        self.frame = tk.Frame(self.window.scene, bg=SURFACE, takefocus=False)
        self.frame.place(relwidth=1, relheight=1)
        self.frame.lower(self.window.scene_label)
        self.frame.update_idletasks()
        self.renderer.show(self.frame.winfo_id(), PACKAGE / 'manifest.json',
                           self.frame.winfo_width(), self.frame.winfo_height())
        self.deadline = time.monotonic() + 18

    def _tick(self):
        self.job = None
        if self.window._is_closing():
            return
        try:
            visible = not self.window.board_visible and self.window.scene.winfo_viewable()
            if visible and not self.renderer:
                self._start()
            stage = self.renderer
            if stage:
                if stage.last_error:
                    raise RuntimeError(stage.last_error)
                if visible:
                    if stage.paused:
                        self.deadline = time.monotonic() + 8
                    stage.ensure_layout()
                    if stage.heartbeat and stage.is_attached and not self.active:
                        self.fallback.destroy()
                        self.frame.lift()
                        self.window.restore_button.lift()
                        self.player.prefer_low_latency = True
                        self.player.enable_output_levels(True)
                        self.active = True
                        logger.info('Live2D v2-r25 stage ready.')
                    limit = max(self.deadline, stage.heartbeat + 6) if self.active else self.deadline
                    if time.monotonic() > limit:
                        raise TimeoutError('Live2D frame timeout')
                stage.paused = not visible
        except Exception:
            logger.warning('Live2D unavailable, returning to state images.', exc_info=True)
            retry = self.active and self.retry_available
            self._stop()
            self.fallback.set_image_size(*self.size)
            self.fallback.set_state(self.state)
            self.fallback.start()
            # One recovery per session, only after a previously healthy stage.
            # Keep the image animator visible until the replacement draws.
            if retry and not self.window._is_closing():
                self.retry_available = False
                self.job = self.window.after(3000, self._tick)
            return
        self.job = self.window.after(150, self._tick)

    def _stop(self):
        self.player.prefer_low_latency = False
        if self.active:
            self.player.enable_output_levels(False)
            self.active = False
        if self.renderer:
            try:
                self.renderer.stop()
            except Exception:
                logger.exception('Live2D cleanup failed.')
            self.renderer = None
        if self.frame:
            self.frame.destroy()
            self.frame = None

    def destroy(self):
        if self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None
        self._stop()
        self.fallback.destroy()
