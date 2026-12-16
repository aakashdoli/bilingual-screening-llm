"""Push the saved PEFT LoRA adapter and model card to Hugging Face Hub (public).

Usage:
  1. Authenticate once:
       .venv/bin/python -c "from huggingface_hub import login; login()"
     (or set HF_TOKEN=<your_write_token>)
  2. Push:
       .venv/bin/python train/push_adapter.py --repo-id aakashbobby/qwen2.5-1.5b-phq9-lora
"""

from __future__ import annotations

import argparse
import os
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _force_ipv4() -> None:
    """Restrict DNS resolution to IPv4 so uploads don't hang on broken IPv6 routes."""
    orig_getaddrinfo = socket.getaddrinfo

    def ipv4_only(host, port, family=0, type=0, proto=0, flags=0):
        return orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)

    socket.getaddrinfo = ipv4_only


def main() -> None:
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    _force_ipv4()

    parser = argparse.ArgumentParser(description="Upload saved LoRA adapter to Hugging Face Hub.")
    parser.add_argument(
        "--adapter-dir",
        type=Path,
        default=ROOT / "adapters" / "qwen2.5-1.5b-phq9-lora",
    )
    parser.add_argument(
        "--repo-id",
        type=str,
        default=None,
        help="Target HF repo ID (e.g. aakashbobby/qwen2.5-1.5b-phq9-lora). Defaults to <hf_user>/qwen2.5-1.5b-phq9-lora.",
    )
    args = parser.parse_args()

    from huggingface_hub import HfApi

    api = HfApi()
    repo_id = args.repo_id
    if not repo_id:
        user = api.whoami()["name"]
        repo_id = f"{user}/{args.adapter_dir.name}"

    api.create_repo(repo_id=repo_id, repo_type="model", exist_ok=True, private=False)
    api.upload_folder(
        folder_path=str(args.adapter_dir),
        repo_id=repo_id,
        repo_type="model",
        commit_message="Upload bilingual PHQ-9 4-bit QLoRA PEFT adapter and model card",
    )
    print(f"Uploaded adapter to https://huggingface.co/{repo_id}")


if __name__ == "__main__":
    main()
