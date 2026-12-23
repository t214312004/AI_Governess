import pytest
import numpy as np
import threading
from unittest.mock import patch, MagicMock

@patch("core.transcriber._create_whisper_model")
def test_transcriber_config_params(mock_whisper_model_class):
    """BUG-5 fix: Transcriber should accept and use compute_type/language/initial_prompt constructor args."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance

    from core.transcriber import Transcriber

    t = Transcriber(
        model_size="tiny",
        device="cpu",
        compute_type="float16",
        language="ja",
        initial_prompt="Japanese transcription.",
    )


    assert t.language == "ja"
    assert t.initial_prompt == "Japanese transcription."


    mock_whisper_model_class.assert_called_once_with("tiny", device="cpu", compute_type="float16")

@patch("core.transcriber._create_whisper_model")
def test_transcriber_default_params(mock_whisper_model_class):
    """Default compute_type is int8, language zh, with sensible initial_prompt."""
    mock_whisper_model_class.return_value = MagicMock()
    from core.transcriber import Transcriber
    t = Transcriber()
    assert t.language == "zh"
    assert "繁體中文" in t.initial_prompt or "逐字稿" in t.initial_prompt

@patch("core.transcriber._create_whisper_model")
def test_transcriber_empty_audio(mock_whisper_model_class):
    """Empty audio returns empty string without calling WhisperModel.transcribe."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber
    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.array([], dtype=np.float32))
    assert result == ""
    mock_model_instance.transcribe.assert_not_called()

@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_entire_whisper_turn_when_promo_phrase_detected(mock_whisper_model_class):
    """Promo keywords mean the whole Whisper result should be discarded."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = "請大家點讚、訂閱、轉發、打賞支持一下"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER

@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_entire_whisper_turn_when_subtitle_credit_detected(mock_whisper_model_class):
    """Subtitle credit patterns should also invalidate the whole Whisper turn."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = "字幕由 Amara.org 提供"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER

@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_entire_whisper_turn_when_song_credit_detected(mock_whisper_model_class):
    """Song credit markers should also invalidate the whole Whisper turn."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = "詞曲 李宗盛"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER

@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_entire_whisper_turn_when_outro_phrase_detected(mock_whisper_model_class):
    """Outro thank-you phrases should also invalidate the whole Whisper turn."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = "感謝您的觀看"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER

@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_entire_whisper_turn_when_magic_savi_channel_detected(mock_whisper_model_class):
    """Known hallucinated promo lines should be filtered even with spaces and Latin letters."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = "請搜尋 魔人SAVI的頻道 才能收到最新消息!"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER

@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_entire_whisper_turn_when_video_credit_detected(mock_whisper_model_class):
    """Video credit hallucinations should also invalidate the whole Whisper turn."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = "本視頻由 Amara.org 社群提供"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER


@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_entire_whisper_turn_when_youtube_outro_detected(mock_whisper_model_class):
    """YouTube-style outro hallucinations should be filtered."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = "請別忘了分享給你的朋友 並且記得訂閱我們的頻道 才能收到最新消息喔!"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER


@pytest.mark.parametrize(
    "transcript",
    [
        "謝謝觀看,下次見!",
        "謝謝你看下次的節目。",
        "謝謝您收看,下次見!",
        "請觀看。",
        "請您收集。",
        "在這裡,謝謝你,謝謝你。我剛剛在那裡,我在基礎。哦,謝謝。請留意下方的字幕,並且記得訂閱、按讚、分享及分享唷!",
        "請留意,這段影片是由小胤和小胤的主持人, 並且希望大家可以多多支持我們。",
        "謝謝收看,下次見!",
        "請留意下方的詳細資訊。",
        "謝謝收看。",
        "請留意中文字幕的功能。",
        "請不吝點贊 訂閱 打賞 打賞 打賞",
        "請留意,這段影片是由我自己創作的,並且是由我自己創作的。",
        "請看下方的影片。",
        "請留意中文字幕的關鍵字幕。",
        "請點喜歡,並且訂閱,並且按讚!",
        "請訂閱,按讚,分享,並且按下小鈴鐺。",
        "謝謝您的收看。",
        "請看片段。",
        "謝謝觀看,下次見。",
        "請留意,這段影片是由我自己創作的。",
        "請多多支持我們,我們會努力!",
        "請留意,這段影片的主題曲是《雜誌》的主題曲。",
        "請留意,這段影片的主題曲是《天使》的主題曲。",
        "謝謝觀看,再見。",
        "請留意,我們下期的影片會有更多更新。",
        "請留意,這段影片是為了提醒大家,請留意,這段影片是為了提醒大家,",
        "請訂閱、按讚、分享及分享。",
        "請訂閱,按讚,分享,和留言。",
        "多多支持,讓我們可以更多的支持您的朋友。",
        "在這裡,請留意下,這段影片是在上一段影片中的最新的一段。",
        "請觀看下方的影片。",
    ],
)
@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_confirmed_h_series_hallucinations(mock_whisper_model_class, transcript):
    """Confirmed H-series Whisper hallucinations from June 2026 logs should be filtered."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = transcript
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER


@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_entire_whisper_turn_when_exact_episode_done_detected(mock_whisper_model_class):
    """The short '本集完' hallucination should be filtered as an exact match."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = "本集完"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER


@pytest.mark.parametrize("transcript", ["謝謝觀看", "請看", "請留意下方的內容。"])
@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_july_8_short_whisper_hallucinations(mock_whisper_model_class, transcript):
    """Confirmed short hallucinations should be exact-match filtered."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = transcript
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER


@pytest.mark.parametrize(
    "transcript",
    [
        "請按讚、訂閱、分享及分享。",
        "歡迎觀看,下次再見!",
        "在這裏的字幕中,我會把字幕放在其他字幕中。",
        "感謝觀賞 感謝觀賞謝謝так varieties",
        "請留意下方的影片。",
        "請看下方的內容。",
        "請點讚、訂閱、分享!",
    ],
)
@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_july_22_to_23_confirmed_whisper_hallucinations(
    mock_whisper_model_class,
    transcript,
):
    """Confirmed hallucinations from the July 22-23 I/O logs should be filtered."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = transcript
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER


@patch("core.transcriber._create_whisper_model")
def test_transcriber_replaces_entire_whisper_turn_when_exact_do_not_imitate_detected(mock_whisper_model_class):
    """The short '請勿模仿' hallucination should be filtered as an exact match."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber, NOISY_TRANSCRIPT_PLACEHOLDER

    mock_segment = MagicMock()
    mock_segment.text = "請勿模仿"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER


@patch("core.transcriber._create_whisper_model")
def test_transcriber_keeps_longer_phrase_containing_short_please_look(mock_whisper_model_class):
    """Only the exact short '請看' hallucination is filtered; longer user requests can pass through."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    mock_segment = MagicMock()
    mock_segment.text = "請看這張圖片"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == "請看這張圖片"


@patch("core.transcriber._create_whisper_model")
def test_transcriber_keeps_longer_phrase_containing_do_not_imitate(mock_whisper_model_class):
    """Only the exact short hallucination is filtered; longer user directives can pass through."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    mock_segment = MagicMock()
    mock_segment.text = "請勿模仿剛剛那種語氣"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == "請勿模仿剛剛那種語氣"


@patch("core.transcriber._create_whisper_model")
def test_transcriber_keeps_longer_phrase_containing_exact_content_notice(mock_whisper_model_class):
    """Only the exact content-notice hallucination is filtered."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    mock_segment = MagicMock()
    mock_segment.text = "請留意下方的內容是否正確"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == "請留意下方的內容是否正確"


@pytest.mark.parametrize(
    "transcript",
    [
        "請看下方的內容是否正確",
        "請留意下方的影片是否有異常",
        "請點讚、訂閱、分享這張照片給家人",
        "歡迎觀看下次再見的活動安排",
        "在這裡的字幕中，我會把字幕放在其他字幕中間的位置",
    ],
)
@patch("core.transcriber._create_whisper_model")
def test_transcriber_keeps_longer_phrases_containing_july_22_to_23_markers(
    mock_whisper_model_class,
    transcript,
):
    """The newly confirmed phrases are exact matches, not broad substring filters."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    mock_segment = MagicMock()
    mock_segment.text = transcript
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == transcript


@patch("core.transcriber._create_whisper_model")
def test_transcriber_drops_exact_initial_prompt_echo(mock_whisper_model_class):
    """Whisper sometimes returns the prompt itself for unclear audio; do not treat it as speech."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    mock_segment = MagicMock()
    mock_segment.text = "以下是繁體中文語音內容的逐字稿。"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == ""

@patch("core.transcriber._create_whisper_model")
def test_transcriber_drops_partial_initial_prompt_echo(mock_whisper_model_class):
    """Partial prompt echoes from Whisper should also be discarded."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    mock_segment = MagicMock()
    mock_segment.text = "中文語音內容的逐字稿。"
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == ""

@patch("core.transcriber._create_whisper_model")
def test_transcriber_retries_without_prompt_when_initial_prompt_echo_detected(mock_whisper_model_class):
    """Prompt echo should get one no-prompt retry before giving up."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    prompt_echo = MagicMock()
    prompt_echo.text = "以下是繁體中文語音內容的逐字稿。"
    recovered = MagicMock()
    recovered.text = "等一下會下雨嗎?"
    mock_model_instance.transcribe.side_effect = [
        ([prompt_echo], None),
        ([recovered], None),
    ]

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == "等一下會下雨嗎?"
    assert mock_model_instance.transcribe.call_count == 2
    assert mock_model_instance.transcribe.call_args_list[0].kwargs["initial_prompt"] == t.initial_prompt
    assert mock_model_instance.transcribe.call_args_list[1].kwargs["initial_prompt"] is None

@patch("core.transcriber._create_whisper_model")
def test_transcriber_successful_transcription(mock_whisper_model_class):
    """Successful transcription returns stripped text."""
    mock_model_instance = MagicMock()
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    mock_segment = MagicMock()
    mock_segment.text = "  Hello World  "
    mock_model_instance.transcribe.return_value = ([mock_segment], None)

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == "Hello World"

@patch("core.transcriber._create_whisper_model")
def test_transcriber_uses_instance_language(mock_whisper_model_class):
    """transcribe() uses instance.language and instance.initial_prompt, not hardcoded."""
    mock_model_instance = MagicMock()
    mock_model_instance.transcribe.return_value = ([], None)
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    t = Transcriber(device="cpu", language="en", initial_prompt="English speech.")
    t.transcribe(np.zeros(1000, dtype=np.float32))

    call_kwargs = mock_model_instance.transcribe.call_args[1]
    assert call_kwargs["language"] == "en"
    assert call_kwargs["initial_prompt"] == "English speech."

@patch("core.transcriber._create_whisper_model")
def test_transcriber_exception_returns_empty(mock_whisper_model_class):
    """Exception in WhisperModel.transcribe → safe empty string return."""
    mock_model_instance = MagicMock()
    mock_model_instance.transcribe.side_effect = RuntimeError("CUDA OOM")
    mock_whisper_model_class.return_value = mock_model_instance
    from core.transcriber import Transcriber

    t = Transcriber(model_size="tiny", device="cpu")
    result = t.transcribe(np.zeros(16000, dtype=np.float32))
    assert result == ""


@patch("core.transcriber.Transcriber")
def test_background_transcriber_loads_model_without_blocking_constructor(mock_transcriber_class):
    from core.transcriber import BackgroundTranscriber

    ready_to_finish = threading.Event()

    def build_transcriber(**kwargs):
        ready_to_finish.wait(timeout=2)
        instance = MagicMock()
        instance.transcribe.return_value = "ready"
        return instance

    mock_transcriber_class.side_effect = build_transcriber

    t = BackgroundTranscriber(model_size="tiny", device="cpu")

    assert t.is_ready is False
    ready_to_finish.set()
    assert t.wait_until_ready(timeout=2) is True
    assert t.transcribe(np.zeros(16000, dtype=np.float32)) == "ready"
    mock_transcriber_class.assert_called_once_with(
        model_size="tiny",
        device="cpu",
        compute_type="int8",
        language="zh",
        initial_prompt="以下是繁體中文語音內容的逐字稿。",
    )


@patch("core.transcriber.Transcriber")
def test_background_transcriber_returns_empty_when_model_load_fails(mock_transcriber_class):
    from core.transcriber import BackgroundTranscriber

    mock_transcriber_class.side_effect = RuntimeError("load failed")

    t = BackgroundTranscriber(model_size="tiny", device="cpu")

    assert t.wait_until_ready(timeout=2) is False
    assert isinstance(t.load_error, RuntimeError)
    assert t.transcribe(np.zeros(16000, dtype=np.float32)) == ""


@patch("core.transcriber.httpx.Client")
def test_groq_transcriber_sends_prompt_and_returns_text(mock_httpx_client):
    from core.transcriber import GroqWhisperTranscriber

    client = mock_httpx_client.return_value.__enter__.return_value
    response = MagicMock()
    response.json.return_value = {"text": "  Hello Groq  "}
    client.post.return_value = response

    transcriber = GroqWhisperTranscriber(
        api_key="test-key",
        model="whisper-large-v3",
        language="zh",
        initial_prompt="以下是繁體中文語音內容的逐字稿。",
    )

    result = transcriber.transcribe(_speech_like_audio())

    assert result == "Hello Groq"
    response.raise_for_status.assert_called_once()
    call_kwargs = client.post.call_args.kwargs
    assert call_kwargs["headers"]["Authorization"] == "Bearer test-key"
    assert call_kwargs["data"]["model"] == "whisper-large-v3"
    assert call_kwargs["data"]["language"] == "zh"
    assert call_kwargs["data"]["prompt"] == "以下是繁體中文語音內容的逐字稿。"
    assert call_kwargs["data"]["response_format"] == "verbose_json"
    file_name, wav_bytes, content_type = call_kwargs["files"]["file"]
    assert file_name == "audio.wav"
    assert wav_bytes.startswith(b"RIFF")
    assert content_type == "audio/wav"


def _mock_groq_response(payload):
    response = MagicMock()
    response.json.return_value = payload
    return response


def _groq_verbose_payload(
    text,
    *,
    temperature=0.0,
    avg_logprob=-0.2,
    no_speech_prob=0.01,
):
    return {
        "text": text,
        "segments": [
            {
                "temperature": temperature,
                "avg_logprob": avg_logprob,
                "no_speech_prob": no_speech_prob,
            }
        ],
    }


def _speech_like_audio(seconds=2.0, sample_rate=16000):
    audio = np.zeros(int(seconds * sample_rate), dtype=np.float32)
    start = int(0.25 * sample_rate)
    end = int(0.75 * sample_rate)
    timeline = np.arange(end - start, dtype=np.float32) / sample_rate
    audio[start:end] = 0.01 * np.sin(2 * np.pi * 220 * timeline)
    return audio


@patch("core.transcriber.httpx.Client")
def test_groq_confidence_gate_accepts_clean_metadata_without_retry(mock_httpx_client):
    from core.transcriber import GroqWhisperTranscriber

    client = mock_httpx_client.return_value.__enter__.return_value
    client.post.return_value = _mock_groq_response(
        _groq_verbose_payload("請幫我關燈")
    )
    transcriber = GroqWhisperTranscriber(
        api_key="test-key",
        language="zh",
        initial_prompt="以下是繁體中文語音內容的逐字稿。",
    )

    result = transcriber.transcribe(_speech_like_audio())

    assert result == "請幫我關燈"
    assert client.post.call_count == 1


@pytest.mark.parametrize(
    ("risky_metric", "risky_value"),
    [
        ("temperature", 0.2),
        ("avg_logprob", -1.2),
        ("no_speech_prob", 0.95),
    ],
)
@patch("core.transcriber.httpx.Client")
def test_groq_confidence_gate_retries_each_risk_signal(
    mock_httpx_client,
    risky_metric,
    risky_value,
):
    from core.transcriber import GroqWhisperTranscriber

    client = mock_httpx_client.return_value.__enter__.return_value
    first_payload = _groq_verbose_payload("請幫我關燈")
    first_payload["segments"][0][risky_metric] = risky_value
    client.post.side_effect = [
        _mock_groq_response(first_payload),
        _mock_groq_response(_groq_verbose_payload("請幫我關燈")),
    ]
    transcriber = GroqWhisperTranscriber(api_key="test-key", language="zh")

    result = transcriber.transcribe(_speech_like_audio())

    assert result == "請幫我關燈"
    assert client.post.call_count == 2


@patch("core.transcriber.httpx.Client")
def test_groq_confidence_gate_rejects_large_retry_difference(mock_httpx_client):
    from core.transcriber import GroqWhisperTranscriber

    client = mock_httpx_client.return_value.__enter__.return_value
    client.post.side_effect = [
        _mock_groq_response(
            _groq_verbose_payload("今天天氣很好", avg_logprob=-1.2)
        ),
        _mock_groq_response(_groq_verbose_payload("我們下次再見")),
    ]
    transcriber = GroqWhisperTranscriber(api_key="test-key", language="zh")

    result = transcriber.transcribe(_speech_like_audio())

    assert result == ""
    assert client.post.call_count == 2


@patch("core.transcriber.httpx.Client")
def test_groq_confidence_gate_rejects_persistent_high_no_speech_prob(
    mock_httpx_client,
):
    from core.transcriber import GroqWhisperTranscriber

    client = mock_httpx_client.return_value.__enter__.return_value
    client.post.side_effect = [
        _mock_groq_response(
            _groq_verbose_payload(
                "這個一定有",
                avg_logprob=-1.2,
                no_speech_prob=0.98,
            )
        ),
        _mock_groq_response(
            _groq_verbose_payload(
                "這個一定有",
                avg_logprob=-1.1,
                no_speech_prob=0.96,
            )
        ),
    ]
    transcriber = GroqWhisperTranscriber(api_key="test-key", language="zh")

    result = transcriber.transcribe(_speech_like_audio())

    assert result == ""
    assert client.post.call_count == 2


@patch("core.transcriber.httpx.Client")
def test_groq_confidence_gate_recovers_short_speech_with_clean_no_prompt_retry(
    mock_httpx_client,
):
    """A prompt-dominated first result must yield to a clean speech retry."""
    from core.transcriber import GroqWhisperTranscriber

    client = mock_httpx_client.return_value.__enter__.return_value
    client.post.side_effect = [
        _mock_groq_response(
            _groq_verbose_payload(
                "歡迎收看",
                avg_logprob=-0.799,
                no_speech_prob=0.948,
            )
        ),
        _mock_groq_response(
            _groq_verbose_payload(
                "晚安",
                avg_logprob=-0.478,
                no_speech_prob=0.09,
            )
        ),
    ]
    transcriber = GroqWhisperTranscriber(
        api_key="test-key",
        language="zh",
        initial_prompt="以下是繁體中文語音內容的逐字稿。",
    )

    result = transcriber.transcribe(_speech_like_audio())

    assert result == "晚安"
    assert client.post.call_count == 2
    first_data = client.post.call_args_list[0].kwargs["data"]
    second_data = client.post.call_args_list[1].kwargs["data"]
    assert "prompt" in first_data
    assert "prompt" not in second_data


@patch("core.transcriber.httpx.Client")
def test_groq_confidence_gate_rejects_clean_hallucination_without_speech_contrast(
    mock_httpx_client,
):
    from core.transcriber import GroqWhisperTranscriber

    client = mock_httpx_client.return_value.__enter__.return_value
    client.post.side_effect = [
        _mock_groq_response(
            _groq_verbose_payload(
                "請勿模仿",
                avg_logprob=-1.1,
                no_speech_prob=0.7,
            )
        ),
        _mock_groq_response(
            _groq_verbose_payload(
                "謝謝大家",
                avg_logprob=-0.2,
                no_speech_prob=0.7,
            )
        ),
    ]
    transcriber = GroqWhisperTranscriber(api_key="test-key", language="zh")

    result = transcriber.transcribe(np.zeros(32000, dtype=np.float32))

    assert result == ""
    assert client.post.call_count == 2


def test_groq_retry_speech_contrast_rejects_silence_and_steady_noise():
    from core.transcriber import GroqWhisperTranscriber

    silence = np.zeros(32000, dtype=np.float32)
    steady_noise = np.random.default_rng(7).normal(
        0,
        0.0005,
        32000,
    ).astype(np.float32)

    assert GroqWhisperTranscriber._has_speech_contrast(silence) is False
    assert GroqWhisperTranscriber._has_speech_contrast(steady_noise) is False
    assert GroqWhisperTranscriber._has_speech_contrast(_speech_like_audio()) is True


@patch("core.transcriber.httpx.Client")
def test_groq_confidence_gate_keeps_speech_when_only_one_segment_is_high_no_speech(
    mock_httpx_client,
):
    from core.transcriber import GroqWhisperTranscriber

    client = mock_httpx_client.return_value.__enter__.return_value
    first_payload = _groq_verbose_payload("請幫我關燈")
    first_payload["segments"].append(
        {
            "temperature": 0.0,
            "avg_logprob": -0.2,
            "no_speech_prob": 0.98,
        }
    )
    second_payload = _groq_verbose_payload("請幫我關燈")
    second_payload["segments"].append(
        {
            "temperature": 0.0,
            "avg_logprob": -0.2,
            "no_speech_prob": 0.96,
        }
    )
    client.post.side_effect = [
        _mock_groq_response(first_payload),
        _mock_groq_response(second_payload),
    ]
    transcriber = GroqWhisperTranscriber(api_key="test-key", language="zh")

    result = transcriber.transcribe(_speech_like_audio())

    assert result == "請幫我關燈"
    assert client.post.call_count == 2


@patch("core.transcriber.httpx.Client")
def test_groq_confidence_gate_can_be_disabled(mock_httpx_client):
    from core.transcriber import GroqWhisperTranscriber

    client = mock_httpx_client.return_value.__enter__.return_value
    client.post.return_value = _mock_groq_response({"text": "直接通過"})
    transcriber = GroqWhisperTranscriber(
        api_key="test-key",
        language="zh",
        confidence_gate_enabled=False,
    )

    result = transcriber.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == "直接通過"
    assert client.post.call_count == 1
    assert client.post.call_args.kwargs["data"]["response_format"] == "json"


@pytest.mark.parametrize(
    "transcript",
    [
        "請訂閱,按讚,分享,和留言。",
        "請按讚、訂閱、分享及分享。",
        "歡迎觀看,下次再見!",
        "在這裏的字幕中,我會把字幕放在其他字幕中。",
        "感謝觀賞 感謝觀賞謝謝так varieties",
        "請留意下方的影片。",
        "請看下方的內容。",
        "請點讚、訂閱、分享!",
    ],
)
@patch("core.transcriber.httpx.Client")
def test_groq_transcriber_filters_confirmed_video_hallucination(
    mock_httpx_client,
    transcript,
):
    from core.transcriber import GroqWhisperTranscriber, NOISY_TRANSCRIPT_PLACEHOLDER

    client = mock_httpx_client.return_value.__enter__.return_value
    response = MagicMock()
    response.json.return_value = {"text": transcript}
    client.post.return_value = response

    transcriber = GroqWhisperTranscriber(api_key="test-key", language="zh")

    result = transcriber.transcribe(np.zeros(16000, dtype=np.float32))

    assert result == NOISY_TRANSCRIPT_PLACEHOLDER


def test_groq_transcriber_requires_api_key(monkeypatch):
    from core.transcriber import GroqWhisperTranscriber

    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="Groq API key missing"):
        GroqWhisperTranscriber(api_key="")


@patch("core.transcriber.GroqWhisperTranscriber")
def test_background_transcriber_can_load_groq_backend(mock_groq_transcriber_class):
    from core.transcriber import BackgroundTranscriber

    instance = MagicMock()
    instance.transcribe.return_value = "groq ready"
    mock_groq_transcriber_class.return_value = instance

    transcriber = BackgroundTranscriber(
        backend="groq",
        groq_api_key="test-key",
        groq_model="whisper-large-v3",
        language="zh",
        initial_prompt="prompt",
        groq_confidence_gate_enabled=False,
        groq_confidence_gate_avg_logprob_threshold=-1.1,
        groq_confidence_gate_no_speech_prob_threshold=0.95,
        groq_confidence_gate_temperature_threshold=0.3,
        groq_confidence_gate_min_transcript_similarity=0.6,
    )

    assert transcriber.wait_until_ready(timeout=2) is True
    assert transcriber.transcribe(np.zeros(16000, dtype=np.float32)) == "groq ready"
    mock_groq_transcriber_class.assert_called_once()
    call_kwargs = mock_groq_transcriber_class.call_args.kwargs
    assert call_kwargs["api_key"] == "test-key"
    assert call_kwargs["model"] == "whisper-large-v3"
    assert call_kwargs["language"] == "zh"
    assert call_kwargs["initial_prompt"] == "prompt"
    assert call_kwargs["confidence_gate_enabled"] is False
    assert call_kwargs["confidence_gate_avg_logprob_threshold"] == -1.1
    assert call_kwargs["confidence_gate_no_speech_prob_threshold"] == 0.95
    assert call_kwargs["confidence_gate_temperature_threshold"] == 0.3
    assert call_kwargs["confidence_gate_min_transcript_similarity"] == 0.6

