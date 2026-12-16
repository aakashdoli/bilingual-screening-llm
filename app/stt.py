"""Open-source Hindi/English/Hinglish voice transcription using `openai/whisper-small`.

Supports Chrome (`audio/webm`), Safari (`audio/mp4`), and standard audio formats via `ffmpeg`.
Loads lazily by default (or eagerly at startup via `preload()` / `PHQ9_PRELOAD_MODELS=1`)
so CI and text-only tests never need audio weights or a GPU.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from typing import Any, Optional, Tuple

_WORD_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)
_CHAR_REPEAT_RE = re.compile(r"(.)\1{7,}", flags=re.DOTALL)
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def detect_script(text: str) -> str:
    """Classify the writing script of a transcript: `devanagari`, `latin`, `mixed`, or `other`."""
    if not text or not text.strip():
        return "other"
    dev_count = len(_DEVANAGARI_RE.findall(text))
    lat_count = len(_LATIN_RE.findall(text))
    if dev_count > 0 and lat_count > 0:
        return "mixed"
    if dev_count > 0:
        return "devanagari"
    if lat_count > 0:
        return "latin"
    return "other"


def is_empty_or_repeated_transcript(text: str) -> bool:
    """Detect empty transcripts or Whisper hallucination repetition loops.

    Carefully avoids rejecting short legitimate PHQ-9 answers like
    'Not at all', 'Bilkul nahi', 'कभी नहीं', 'Roz', or 'Haan'.
    """
    if not isinstance(text, str):
        return True
    cleaned = text.strip()
    if not cleaned:
        return True

    # Character / combining-mark repetition hallucination (observed in real Whisper Hindi output, e.g. "हूँँँँँँँँ...")
    if _CHAR_REPEAT_RE.search(cleaned):
        return True

    tokens = [t.lower() for t in _WORD_RE.findall(cleaned)]
    if not tokens:
        return True

    n = len(tokens)

    # Single-word repeated 4+ times consecutively (e.g., "you you you you" or "हाँ हाँ हाँ हाँ")
    if n >= 4:
        run = 1
        max_run = 1
        for i in range(1, n):
            if tokens[i] == tokens[i - 1]:
                run += 1
                max_run = max(max_run, run)
            else:
                run = 1
        if max_run >= 4 and (max_run / n) >= 0.6:
            return True

    # Short n-gram (1 to 4 words) repeated 3+ times consecutively covering >= 70% of tokens
    # e.g., "thank you thank you thank you" or "subtitles by amara subtitles by amara subtitles by amara"
    for gram_len in range(1, 5):
        if n < gram_len * 3:
            continue
        for start in range(0, n - gram_len * 3 + 1):
            gram = tokens[start : start + gram_len]
            repeats = 1
            pos = start + gram_len
            while pos + gram_len <= n and tokens[pos : pos + gram_len] == gram:
                repeats += 1
                pos += gram_len
            covered = repeats * gram_len
            if repeats >= 3 and (covered / n) >= 0.7:
                return True

    # Long utterance (>= 8 words) with extremely low vocabulary diversity (<= 2 unique words)
    if n >= 8 and len(set(tokens)) <= 2:
        return True

    return False


def decode_audio_with_ffmpeg(audio_path: str, sample_rate: int = 16000) -> Any:
    """Decode any browser audio format (Chrome webm/opus, Safari mp4/aac, wav, m4a) via ffmpeg."""
    import numpy as np

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError(
            "ffmpeg is required to decode browser voice recordings (audio/webm, audio/mp4). "
            "Install it with `brew install ffmpeg` (macOS) or `sudo apt install ffmpeg` (Linux)."
        )

    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        audio_path,
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg failed to decode audio file: {err or 'unknown error'}")
    if not proc.stdout:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


class WhisperSTT:
    """Lazy (or preloaded) wrapper around Hugging Face `openai/whisper-small`."""

    def __init__(
        self,
        model_id: str = "openai/whisper-small",
        device: Optional[str] = None,
    ) -> None:
        self.model_id = model_id
        self.device = device or os.environ.get("PHQ9_WHISPER_DEVICE")
        self._pipe = None
        self._resolved_device: Optional[str] = None
        self._load_lock = threading.Lock()

    def _ensure_loaded(self) -> None:
        if self._pipe is not None:
            return
        with self._load_lock:
            if self._pipe is not None:
                return
            import torch
            from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor, pipeline

            if self.device:
                dev = self.device
            elif torch.cuda.is_available():
                dev = "cuda:0"
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                dev = "mps"
            else:
                dev = "cpu"

            dtype = torch.float16 if dev.startswith("cuda") else torch.float32

            try:
                processor = AutoProcessor.from_pretrained(self.model_id, local_files_only=True)
                model = AutoModelForSpeechSeq2Seq.from_pretrained(
                    self.model_id, dtype=dtype, local_files_only=True
                )
            except Exception:
                processor = AutoProcessor.from_pretrained(self.model_id)
                model = AutoModelForSpeechSeq2Seq.from_pretrained(self.model_id, dtype=dtype)

            model.to(dev)
            model.eval()

            self._pipe = pipeline(
                "automatic-speech-recognition",
                model=model,
                tokenizer=processor.tokenizer,
                feature_extractor=processor.feature_extractor,
                device=dev,
                dtype=dtype,
            )
            self._resolved_device = dev

    def preload(self) -> None:
        """Eagerly load Whisper model and processor (used once at server startup)."""
        self._ensure_loaded()

    @staticmethod
    def _build_generate_kwargs(language: Optional[str]) -> dict:
        generate_kwargs = {"task": "transcribe"}
        if language in ("english", "en"):
            generate_kwargs["language"] = "english"
        elif language in ("hindi", "hi"):
            generate_kwargs["language"] = "hindi"
        # For "hinglish" or None, leave language unset so Whisper auto-detects mixed speech
        return generate_kwargs

    def transcribe_file(self, audio_path: str, language: Optional[str] = None) -> str:
        """Transcribe an audio file path (webm/mp4/m4a/wav/mp3) using Whisper."""
        self._ensure_loaded()
        assert self._pipe is not None
        generate_kwargs = self._build_generate_kwargs(language)

        if shutil.which("ffmpeg"):
            waveform = decode_audio_with_ffmpeg(audio_path, sample_rate=16000)
            if waveform.size == 0:
                return ""
            result = self._pipe(
                {"sampling_rate": 16000, "raw": waveform},
                generate_kwargs=generate_kwargs,
            )
        else:
            result = self._pipe(audio_path, generate_kwargs=generate_kwargs)
        return str(result.get("text", "")).strip()

    def transcribe_numpy(
        self, audio: Tuple[int, Any], language: Optional[str] = None
    ) -> str:
        """Transcribe a Gradio `(sample_rate, waveform)` tuple."""
        import numpy as np

        self._ensure_loaded()
        assert self._pipe is not None
        sample_rate, data = audio
        arr = np.asarray(data, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        max_abs = float(np.max(np.abs(arr))) if arr.size else 1.0
        if max_abs > 1.0:
            arr = arr / max_abs

        generate_kwargs = self._build_generate_kwargs(language)
        result = self._pipe(
            {"sampling_rate": int(sample_rate), "raw": arr},
            generate_kwargs=generate_kwargs,
        )
        return str(result.get("text", "")).strip()
