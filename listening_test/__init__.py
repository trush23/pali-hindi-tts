"""Blind listening test of candidate TTS voices for Pali."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = REPO_ROOT / "cache"
AUDIO_DIR = CACHE_DIR / "audio"
RESULTS_DIR = REPO_ROOT / "results"
