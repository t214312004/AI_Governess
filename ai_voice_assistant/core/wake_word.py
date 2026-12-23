import os
import threading
from importlib import import_module

import numpy as np

from utils.logger import get_logger
from utils.startup_diagnostics import is_windows_app_control_block

logger = get_logger(__name__)

# Keep the native extension out of module import time.  Apart from making the
# assistant start more defensively, this lets diagnostics and tests load the
# rest of the application on machines where Windows App Control rejects the
# optional Sherpa-ONNX binary.
sherpa_onnx = None


def _load_sherpa_onnx():
    global sherpa_onnx
    if sherpa_onnx is None:
        sherpa_onnx = import_module("sherpa_onnx")
    return sherpa_onnx


class WakeWordDetector:
    def __init__(self, keywords_file: str, model_dir: str):
        """
        Initialize the Sherpa-ONNX keyword spotter.

        `keywords_file` and `model_dir` must already be resolved paths.
        """
        self.keywords_file = keywords_file
        self.model_dir = model_dir
        self.keyword_spotter = None
        self.stream = None
        self.unavailable_reason: str | None = None
        self._stream_lock = threading.Lock()
        self._init_model()

    def _init_model(self):
        if not self.model_dir:
            self.unavailable_reason = "尚未設定喚醒詞模型目錄。"
            logger.error("Wake-word model directory is not configured.")
            return

        if not os.path.exists(self.model_dir):
            self.unavailable_reason = "找不到喚醒詞模型目錄。"
            logger.error(f"找不著喚醒詞模型目錄: {self.model_dir}，請先下載模型！")
            return

        if not os.path.exists(self.keywords_file):
            self.unavailable_reason = "找不到喚醒詞設定檔。"
            logger.error(f"找不著喚醒詞設定檔: {self.keywords_file}！")
            return

        logger.info(f"正在載入 Sherpa-ONNX 喚醒詞模型：{self.model_dir}")

        encoder_path = os.path.join(self.model_dir, "encoder-epoch-12-avg-2-chunk-16-left-64.onnx")
        decoder_path = os.path.join(self.model_dir, "decoder-epoch-12-avg-2-chunk-16-left-64.onnx")
        joiner_path = os.path.join(self.model_dir, "joiner-epoch-12-avg-2-chunk-16-left-64.onnx")
        tokens_path = os.path.join(self.model_dir, "tokens.txt")

        try:
            sherpa = _load_sherpa_onnx()
            spotter = sherpa.keyword_spotter.KeywordSpotter(
                tokens=tokens_path,
                encoder=encoder_path,
                decoder=decoder_path,
                joiner=joiner_path,
                keywords_file=self.keywords_file,
                num_threads=2,
                sample_rate=16000,
                feature_dim=80,
                provider="cpu",
            )
            self.stream = spotter.create_stream()
            self.keyword_spotter = spotter
            logger.info("喚醒詞模型已載入。")
        except Exception as e:
            if is_windows_app_control_block(e):
                self.unavailable_reason = "Windows 應用程式控制原則封鎖了 Sherpa-ONNX，喚醒詞無法使用。"
            else:
                self.unavailable_reason = "喚醒詞模型初始化失敗，請檢查模型路徑與 Sherpa-ONNX 安裝。"
            logger.error(f"初始化喚醒詞模型失敗: {e}")

    def detect(self, audio_chunk_int16: np.ndarray, sample_rate: int = 16000) -> str | None:
        """
        Run wake-word detection on one audio chunk.

        Return the detected keyword string, or `None`.
        """
        with self._stream_lock:
            if not self.keyword_spotter or not self.stream:
                return None

            samples_float32 = audio_chunk_int16.astype(np.float32) / 32768.0
            if samples_float32.ndim > 1:
                samples_float32 = np.squeeze(samples_float32)
            self.stream.accept_waveform(sample_rate, samples_float32)

            while self.keyword_spotter.is_ready(self.stream):
                self.keyword_spotter.decode_stream(self.stream)

            result = self.keyword_spotter.get_result(self.stream)
            if result:
                # Replace the stream immediately to avoid duplicate hits.
                self.stream = self.keyword_spotter.create_stream()
                return result

            return None

    def reset_stream(self) -> bool:
        """Discard decoder history at an assistant audio-pipeline boundary."""
        with self._stream_lock:
            if not self.keyword_spotter:
                return False
            try:
                self.stream = self.keyword_spotter.create_stream()
            except Exception:
                logger.exception("重設喚醒詞串流失敗。")
                return False
            return True
