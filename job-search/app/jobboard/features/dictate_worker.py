# /// script
# requires-python = "==3.12.*"
# dependencies = [
#   "faster-whisper",
#   "numpy",
#   "nvidia-cublas-cu12==12.9.2.10; sys_platform == 'win32'",  # as interview-practice/analyze.py: the GPU libraries
#   "nvidia-cudnn-cu12==9.9.0.52; sys_platform == 'win32'",
# ]
# ///
"""The dictation worker (started by dictate.py, never by hand). Loads the Whisper model once, then reads one
JSON line per dictation, {"path": audio file}, and answers {"text": ...} or {"error": ...}. The first line it
writes says the model is ready ({"ready": device}) or why it isn't ({"error": ...}).
   python dictate_worker.py <models folder>
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

MODEL = "large-v3-turbo"  # the model interview-practice/analyze.py uses and downloads
VOCABULARY = ("Playwright, TypeScript, Pytest, Selenium, Cypress, Robot Framework, GitLab CI/CD, Jenkins, Docker, "
              "k6, Postman, REST API, SDET, QA automation, regression, flaky tests")


def say(**msg):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def add_cuda_dlls():
    """ctranslate2 needs the CUDA DLLs that the nvidia-* wheels install."""
    for entry in sys.path:
        for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin"):
            folder = Path(entry) / sub
            if folder.is_dir():
                os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"
                os.add_dll_directory(str(folder))


def load(models, device, compute):
    from faster_whisper import WhisperModel
    return WhisperModel(MODEL, device=device, compute_type=compute, download_root=models, local_files_only=True)


def load_audio(path):
    """16 kHz mono samples, decoded by ffmpeg as interview-practice/analyze.py does (faster-whisper's own decoder
    breaks with newer PyAV releases)."""
    import numpy as np
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg isn't on PATH")
    out = subprocess.run([exe, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         capture_output=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return np.frombuffer(out.stdout, dtype=np.float32).copy()


def run(model, path):
    audio = load_audio(path)
    if not len(audio):
        return ""
    segments, _ = model.transcribe(audio, language="en", vad_filter=True, beam_size=5, initial_prompt=VOCABULARY)
    return " ".join(s.text.strip() for s in segments).strip()


def main():
    models = sys.argv[1]
    if sys.platform == "win32":
        add_cuda_dlls()
    choices = [("cuda", "int8_float16"), ("cpu", "int8")]
    model = device = None
    for device, compute in choices:
        try:
            model = load(models, device, compute)
            break
        except Exception as e:  # no GPU, or its libraries are missing: try the CPU
            error = str(e)
    if model is None:
        say(error=f"couldn't load the speech model: {error}")
        return
    say(ready=device)
    for line in sys.stdin:
        try:
            path = json.loads(line)["path"]
            try:
                say(text=run(model, path), device=device)
            except Exception:
                if device != "cuda":
                    raise
                model, device = load(models, "cpu", "int8"), "cpu"  # a GPU that loads but can't run: use the CPU
                say(text=run(model, path), device=device)
        except Exception as e:
            say(error=str(e))


if __name__ == "__main__":
    main()
