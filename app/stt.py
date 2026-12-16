"""Optional open-source Hindi/English voice transcription using `openai/whisper-small`.

Designed for optional voice input in the Gradio chatbot and `/transcribe` endpoint.
Loads lazily so environments without audio dependencies or GPU still run text-only API/CI cleanly.
"""

from __future__ import annotations

from typing import Optional, Tuple
import numpy as np


class WhisperSTT:
    """Lazy wrapper around Hugging Face `openai/whisper-small`."""

    def __init__(
        self,
        model_id: str = "openai/whisper-small",
        device: Optional[str] = None,
    ) -> None:
        self.model_id = model_id
        self.device = device
        self._pipe = None

    def _ensure_loaded(self) -> None:
        if self._pipe is not None:
            return
        import torch
        from transformers import pipeline

        if self.device:
            dev = self.device
        elif torch.cuda.is_available():
            dev = "cuda:0"
        elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            dev = "mps"
        else:
            dev = "cpu"

        dtype = torch.float16 if dev.startswith("cuda") else torch.float32
        self._pipe = pipeline(
            "automatic-speech-recognition",
            model=self.model_id,
            device=dev,
            dtype=dtype,
        )

    def transcribe_file(self, audio_path: str, language: Optional[str] = None) -> str:
        """Transcribe an audio file path (wav/mp3/m4a) using Whisper."""
        self._ensure_loaded()
        assert self._pipe is not None
        generate_kwargs = {"task": "transcribe"}
        if language in ("english", "en"):
            generate_kwargs["language"] = "english"
        elif language in ("hindi", "hi"):
            generate_kwargs["language"] = "hindi"
        result = self._pipe(audio_path, generate_kwargs=generate_kwargs)
        return str(result.get("text", "")).strip()

    def transcribe_numpy(
        self, audio: Tuple[int, np.ndarray], language: Optional[str] = None
    ) -> str:
        """Transcribe a Gradio `(sample_rate, waveform)` tuple."""
        self._ensure_loaded()
        assert self._pipe is not None
        sample_rate, data = audio
        arr = np.asarray(data, dtype=np.float32)
        if arr.ndim > 1:
            arr = arr.mean(axis=1)
        max_abs = float(np.max(np.abs(arr))) if arr.size else 1.0
        if max_abs > 1.0:
            arr = arr / max_abs

        generate_kwargs = {"task": "transcribe"}
        if language in ("english", "en"):
            generate_kwargs["language"] = "english"
        elif language in ("hindi", "hi"):
            generate_kwargs["language"] = "hindi"
        result = self._pipe(
            {"sampling_rate": int(sample_rate), "raw": arr},
            generate_kwargs=generate_kwargs,
        )
        return str(result.get("text", "")).strip()
