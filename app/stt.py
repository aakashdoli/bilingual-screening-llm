"""Open-source bilingual voice transcription:
  - English (`en` / `english`): `openai/whisper-small` (Apache-2.0)
  - Hindi & Hinglish (`hi` / `hindi` / `hinglish`): `collabora/whisper-small-hindi` (CC-BY-4.0)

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
from typing import Any, Dict, Optional, Tuple

DEFAULT_EN_WHISPER_MODEL = "openai/whisper-small"
DEFAULT_HI_WHISPER_MODEL = "collabora/whisper-small-hindi"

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
    """Lazy (or preloaded) bilingual Whisper STT wrapper.

    By default routes:
      - English -> `openai/whisper-small` (Apache-2.0)
      - Hindi & Hinglish -> `collabora/whisper-small-hindi` (CC-BY-4.0)

    If an explicit `model_id` is passed, uses that single model for all languages.
    """

    def __init__(
        self,
        model_id: Optional[str] = None,
        en_model_id: Optional[str] = None,
        hi_model_id: Optional[str] = None,
        device: Optional[str] = None,
    ) -> None:
        self._fixed_model_id = model_id
        self.en_model_id = en_model_id or os.environ.get("PHQ9_WHISPER_EN_MODEL", DEFAULT_EN_WHISPER_MODEL)
        self.hi_model_id = hi_model_id or os.environ.get("PHQ9_WHISPER_HI_MODEL", DEFAULT_HI_WHISPER_MODEL)
        self.model_id = model_id or self.en_model_id
        self.device = device or os.environ.get("PHQ9_WHISPER_DEVICE")
        self._pipes: Dict[str, Any] = {}
        self._resolved_device: Optional[str] = None
        self._load_lock = threading.Lock()

    def model_id_for_language(self, language: Optional[str]) -> str:
        """Select the ASR model ID for the requested screening language."""
        if self._fixed_model_id:
            return self._fixed_model_id
        lang = (language or "").strip().lower()
        if lang in ("hindi", "hi", "hinglish"):
            return self.hi_model_id
        return self.en_model_id

    def _ensure_loaded_model(self, target_model_id: str) -> Any:
        if target_model_id in self._pipes:
            return self._pipes[target_model_id]
        with self._load_lock:
            if target_model_id in self._pipes:
                return self._pipes[target_model_id]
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
                processor = AutoProcessor.from_pretrained(target_model_id, local_files_only=True)
                model = AutoModelForSpeechSeq2Seq.from_pretrained(
                    target_model_id, dtype=dtype, local_files_only=True
                )
            except Exception:
                processor = AutoProcessor.from_pretrained(target_model_id)
                model = AutoModelForSpeechSeq2Seq.from_pretrained(target_model_id, dtype=dtype)

            model.to(dev)
            model.eval()

            pipe = pipeline(
                "automatic-speech-recognition",
                model=model,
                tokenizer=processor.tokenizer,
                feature_extractor=processor.feature_extractor,
                device=dev,
                dtype=dtype,
            )
            self._pipes[target_model_id] = pipe
            self._resolved_device = dev
            return pipe

    def preload(self) -> None:
        """Eagerly load configured Whisper model(s) once at server startup."""
        if self._fixed_model_id:
            self._ensure_loaded_model(self._fixed_model_id)
        else:
            self._ensure_loaded_model(self.en_model_id)
            if self.hi_model_id != self.en_model_id:
                self._ensure_loaded_model(self.hi_model_id)

    def _build_generate_kwargs(self, target_model_id: str, language: Optional[str]) -> dict:
        generate_kwargs = {"task": "transcribe"}
        lang = (language or "").strip().lower()
        if lang in ("english", "en"):
            generate_kwargs["language"] = "english"
        elif lang in ("hindi", "hi"):
            generate_kwargs["language"] = "hindi"
        elif lang == "hinglish" and target_model_id == self.hi_model_id:
            # collabora/whisper-small-hindi is fine-tuned for Hindi/Hinglish Devanagari transcription
            generate_kwargs["language"] = "hindi"
        return generate_kwargs

    def transcribe_file(self, audio_path: str, language: Optional[str] = None) -> str:
        """Transcribe an audio file path (webm/mp4/m4a/wav/mp3) using the appropriate Whisper model."""
        target_model = self.model_id_for_language(language)
        pipe = self._ensure_loaded_model(target_model)
        generate_kwargs = self._build_generate_kwargs(target_model, language)

        if shutil.which("ffmpeg"):
            waveform = decode_audio_with_ffmpeg(audio_path, sample_rate=16000)
            if waveform.size == 0:
                return ""
            result = pipe(
                {"sampling_rate": 16000, "raw": waveform},
                generate_kwargs=generate_kwargs,
            )
        else:
            result = pipe(audio_path, generate_kwargs=generate_kwargs)
        return str(result.get("text", "")).strip()

    def transcribe_numpy(
        self, audio: Tuple[int, Any], language: Optional[str] = None
    ) -> str:
        """Transcribe a Gradio `(sample_rate, waveform)` tuple."""
        import numpy as np

        target_model = self.model_id_for_language(language)
        pipe = self._ensure_loaded_model(target_model)
        sample_rate, data = audio
        arr = np.asarray(data, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        max_abs = float(np.max(np.abs(arr))) if arr.size else 1.0
        if max_abs > 1.0:
            arr = arr / max_abs

        generate_kwargs = self._build_generate_kwargs(target_model, language)
        result = pipe(
            {"sampling_rate": int(sample_rate), "raw": arr},
            generate_kwargs=generate_kwargs,
        )
        return str(result.get("text", "")).strip()
