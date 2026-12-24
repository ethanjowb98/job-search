# /// script
# requires-python = "==3.12.*"
# dependencies = [
#   "kokoro-onnx==0.6.1",
#   "numpy",
# ]
# ///
"""Kokoro text-to-speech running on this machine: the interviewer's British voice, and the job board's
read aloud (app/jobboard/features/speech.py).

practice.py starts this as a worker and keeps it running:  uv run --script voice.py
It reads one JSON request per line on stdin, {"text", "voice", "out"}, writes the WAV file to "out"
and answers with one JSON line on stdout, {"ok": true} or {"error": "..."}. It ends when stdin closes.

Needs models/kokoro-v1.0.onnx and models/voices-v1.0.bin
(from https://github.com/thewh1teagle/kokoro-onnx/releases).
"""
import json
import re
import sys
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = HERE / "models" / "kokoro-v1.0.onnx"
VOICES = HERE / "models" / "voices-v1.0.bin"
SPEED = 1.0
# Terms the voice reads wrongly as written.
RESPELL = {
    r"\bk6\b": "kay six",
    r"\bCI/CD\b": "C I, C D",
    r"\bSDET\b": "S det",
    r"\bpytest\b": "pie test",
}


def spoken(text):
    for pattern, replacement in RESPELL.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def write_wav(path, samples, rate):
    """16-bit mono WAV, written under a temporary name so a half-written file is never served."""
    import numpy as np
    data = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    tmp = path.with_suffix(".part")
    with wave.open(str(tmp), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(data)
    tmp.replace(path)


def reply(payload):
    print(json.dumps(payload), flush=True)


def main():
    missing = [p.name for p in (MODEL, VOICES) if not p.is_file()]
    if missing:
        reply({"error": f"Missing in {MODEL.parent}: {', '.join(missing)}"})
        sys.exit(1)
    from kokoro_onnx import Kokoro
    kokoro = Kokoro(str(MODEL), str(VOICES))
    reply({"ready": True})
    for line in sys.stdin:
        try:
            request = json.loads(line)
            samples, rate = kokoro.create(spoken(request["text"]), voice=request["voice"], speed=SPEED,
                                          lang="en-us" if request["voice"].startswith("a") else "en-gb")
            out = Path(request["out"])
            out.parent.mkdir(parents=True, exist_ok=True)
            write_wav(out, samples, rate)
            reply({"ok": True})
        except Exception as e:  # one bad request must not end the worker
            reply({"error": str(e)[:300]})


if __name__ == "__main__":
    main()
