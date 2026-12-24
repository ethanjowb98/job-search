# /// script
# requires-python = "==3.12.*"
# dependencies = [
#   "faster-whisper",
#   "mediapipe",
#   "numpy",
#   "pillow",
#   "nvidia-cublas-cu12==12.9.2.10; sys_platform == 'win32'",  # newer builds lack Windows wheels
#   "nvidia-cudnn-cu12==9.9.0.52; sys_platform == 'win32'",
# ]
# ///
"""Turns a practice recording into a transcript, speech and video measurements, and contact sheets.

Run:  uv run job-search/interview-practice/analyze.py [session-folder]
      (no folder = latest session with a recording; --cpu, --no-video, --no-transcript)

Writes into <session>/analysis/: transcript.md, metrics.json, sheets/*.jpg.
Everything runs on this machine. Models are downloaded once into ./models/.

Heavy packages are imported inside functions so the pure logic can be tested without them.
"""
import argparse
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
SESSIONS = HERE / "sessions"
MODELS = HERE / "models"
FPS = 5
RATE = 16000
FRAME_WIDTH = 960
LONG_PAUSE = 2.0
LOOK_AWAY_MIN = 2.0
WHISPER_MODEL = "large-v3-turbo"
# Passages below this confidence are dropped: on noise or silence the model invents words (measured
# at -1.0 to -4.0, against about -0.2 for clear speech). Filter whole passages only, since real
# fillers can score near zero on their own.
MIN_LOGPROB = -1.0
MEDIAPIPE_URL = "https://storage.googleapis.com/mediapipe-models/{0}/{1}/float16/1/{1}.task"
MEDIAPIPE_FILES = {"face": ("face_landmarker", "face_landmarker"),
                   "pose": ("pose_landmarker", "pose_landmarker_lite"),
                   "hand": ("hand_landmarker", "hand_landmarker")}

HESITATIONS = {"um", "umm", "uhm", "uh", "uhh", "er", "erm", "ah", "hmm", "mm", "mmm"}
CRUTCHES = ["you know", "i mean", "kind of", "sort of", "basically", "actually", "literally"]
BASE_VOCABULARY = ["Playwright", "TypeScript", "Pytest", "Selenium", "GitLab CI/CD", "Docker", "k6", "Locust",
                   "Grafana", "MCP", "Claude Code", "SDET", "regression", "flaky tests"]

# Video thresholds, relative to the calibration baseline.
YAW_LIMIT, PITCH_LIMIT = 18.0, 14.0   # degrees of head turn
EYE_LIMIT = 0.30                      # eye-direction blendshape units
SMILE_LIMIT = 0.40                    # absolute, so a smile held through calibration still counts
SLOUCH_DROP = 0.15                    # share of head-to-shoulder height lost
TILT_LIMIT = 5.0                      # degrees of shoulder tilt
SWAY_LIMIT = 0.08                     # sideways movement, in shoulder widths


# ---------------------------------------------------------------- pure logic

def segments_from_events(events, duration):
    """Answer segments [{q, part, text, shown, start, end}] from the page's event log. Tolerates a
    session cut off mid-answer. With no usable events, the whole recording is one segment."""
    shown, out, open_seg = {}, [], None
    for e in sorted(events or [], key=lambda e: e.get("t", 0)):
        kind, t = e.get("type"), float(e.get("t", 0))
        key = (e.get("q"), e.get("part", 0))
        if kind == "question_shown":
            shown[key] = (t, e.get("text", ""))
        elif kind == "answer_start":
            if open_seg:
                open_seg["end"] = t
                out.append(open_seg)
            at, text = shown.get(key, (t, ""))
            open_seg = {"q": key[0], "part": key[1], "text": text, "shown": at, "start": t, "end": None}
        elif kind in ("answer_end", "session_end") and open_seg:
            open_seg["end"] = t
            out.append(open_seg)
            open_seg = None
    if open_seg:
        open_seg["end"] = duration
        out.append(open_seg)
    for s in out:
        s["end"] = min(s["end"], duration) if duration else s["end"]
    out = [s for s in out if s["end"] > s["start"]]
    return out or [{"q": None, "part": 0, "text": "(whole recording)", "shown": 0.0, "start": 0.0,
                    "end": duration}]


def calibration_window(events):
    times = {e.get("type"): float(e.get("t", 0)) for e in events or []}
    a, b = times.get("calibration_start"), times.get("calibration_end")
    return (a, b) if a is not None and b is not None and b > a else None


def clean(word):
    return re.sub(r"[^a-z0-9' ]", "", word.lower()).strip()


def speech_metrics(words, start, end):
    """words: [{"w", "s", "e"}] with absolute times, inside one answer."""
    duration = end - start
    words = [w for w in words if clean(w["w"])]  # stray punctuation is not a word
    base = {"duration_s": round(duration, 1), "words": len(words)}
    if not words:
        return {**base, "spoke": False}
    tokens = [clean(w["w"]) for w in words]
    text = " " + " ".join(t for t in tokens if t) + " "
    hesitations = [{"t": round(w["s"], 1), "word": t} for w, t in zip(words, tokens) if t in HESITATIONS]
    crutches = {}
    for phrase in CRUTCHES:
        n = len(re.findall(rf"(?<= ){re.escape(phrase)}(?= )", text))
        if n:
            crutches[phrase] = n
    pauses = [{"t": round(a["e"], 1), "seconds": round(b["s"] - a["e"], 1)}
              for a, b in zip(words, words[1:]) if b["s"] - a["e"] > LONG_PAUSE]
    # Speaking time: long pauses are reported on their own, so they don't also lower the pace.
    span = max(words[-1]["e"] - words[0]["s"] - sum(p["seconds"] for p in pauses), 1.0)
    minutes = span / 60
    return {**base, "spoke": True,
            "delay_before_speaking_s": round(max(0.0, words[0]["s"] - start), 1),
            "words_per_minute": round(len(words) / minutes),
            "hesitations": len(hesitations),
            "hesitations_per_minute": round(len(hesitations) / minutes, 1),
            "hesitation_times": hesitations,
            "crutch_phrases": crutches,
            "crutch_per_minute": round(sum(crutches.values()) / minutes, 1),
            "like_count": tokens.count("like"),
            "long_pauses": pauses}


def stretches(samples, min_seconds, gap=1):
    """samples: [(t, flag)] at a steady rate. Returns [(start, length_s)] where flag holds for at least
    min_seconds, bridging up to `gap` samples that don't."""
    step = 1 / FPS
    out, start, last, misses = [], None, None, 0
    for t, flag in list(samples) + [(None, None)]:
        end_of_run = t is None or (last is not None and t - last > step * (gap + 1.5))
        if start is not None and (end_of_run or (not flag and misses >= gap)):
            length = last - start + step
            if length >= min_seconds - 1e-6:
                out.append((round(start, 1), round(length, 1)))
            start, misses = None, 0
        if t is None:
            break
        if flag:
            if start is None:
                start = t
            last, misses = t, 0
        elif start is not None:
            misses += 1
    return out


def smooth(values, radius=2):
    """Median over a sliding window, ignoring None. Removes blink and detection flicker."""
    out = []
    for i, v in enumerate(values):
        near = [x for x in values[max(0, i - radius):i + radius + 1] if x is not None]
        out.append(None if v is None else median(near))
    return out


def baseline_from(frames, window):
    """Median of each measure during calibration; falls back to all frames, and says which."""
    keys = ("yaw", "pitch", "eye_x", "eye_y", "torso", "tilt", "shoulder_w", "face_h", "face_cy")

    def med(rows):
        result = {}
        for k in keys:
            vals = [r[k] for r in rows if r.get(k) is not None]
            result[k] = median(vals) if vals else None
        return result

    cal = [f for f in frames if window and window[0] <= f["t"] <= window[1]]
    if sum(1 for f in cal if f.get("yaw") is not None) >= FPS:
        return med(cal), "calibration"
    return med(frames), "fallback (no usable calibration: figures compare against your own typical position)"


def video_metrics(frames, base):
    """Measurements for one answer from per-frame values. Frame keys are absent when not detected."""
    n = len(frames)
    if not n:
        return {"measurable": False, "reason": "no frames"}
    face = [f for f in frames if f.get("yaw") is not None]
    out = {"frames": n, "face_in_frame_pct": pct(len(face), n)}
    lum = [f["face_lum"] for f in face if f.get("face_lum") is not None]
    if lum:
        out["face_brightness_0_255"] = round(median(lum))
        out["whole_frame_brightness_0_255"] = round(median(f["frame_lum"] for f in frames))

    if len(face) < 0.6 * n or base.get("yaw") is None:
        out["gaze"] = "not measurable (face detected in too few frames)"
    else:
        cols = {k: smooth([f.get(k) for f in frames]) for k in ("yaw", "pitch", "eye_x", "eye_y")}
        away = []
        for i, f in enumerate(frames):
            if cols["yaw"][i] is None:
                away.append((f["t"], True))  # no face at all counts as looking away
                continue
            off = (abs(cols["yaw"][i] - base["yaw"]) > YAW_LIMIT
                   or abs(cols["pitch"][i] - base["pitch"]) > PITCH_LIMIT
                   or abs(cols["eye_x"][i] - base["eye_x"]) > EYE_LIMIT
                   or abs(cols["eye_y"][i] - base["eye_y"]) > EYE_LIMIT)
            away.append((f["t"], off))
        out["looking_at_camera_pct"] = pct(sum(1 for _, off in away if not off), n)
        out["look_aways"] = [{"t": t, "seconds": s} for t, s in stretches(away, LOOK_AWAY_MIN)]
        moves = [abs(b["yaw"] - a["yaw"]) + abs(b["pitch"] - a["pitch"])
                 for a, b in zip(frames, frames[1:])
                 if a.get("yaw") is not None and b.get("yaw") is not None]
        if moves:
            out["head_movement_deg_per_s"] = round(sum(moves) / len(moves) * FPS, 1)
        out["smiling_pct"] = pct(sum(1 for f in face if f["smile"] > SMILE_LIMIT), len(face))

    body = [f for f in frames if f.get("torso") is not None]
    if len(body) < 0.5 * n or not base.get("torso") or not base.get("shoulder_w"):
        out["posture"] = "not measurable (shoulders visible in too few frames)"
    else:
        slouch = [(f["t"], f.get("torso") is not None and f["torso"] < base["torso"] * (1 - SLOUCH_DROP))
                  for f in frames]
        xs = [f["shoulder_x"] for f in body]
        mean_x = sum(xs) / len(xs)
        sway = math.sqrt(sum((x - mean_x) ** 2 for x in xs) / len(xs)) / base["shoulder_w"]
        width = median(f["shoulder_w"] for f in body)
        out["posture"] = {
            "slouch_pct": pct(sum(1 for _, s in slouch if s), len(body)),
            "slouch_stretches": [{"t": t, "seconds": s} for t, s in stretches(slouch, 3.0)],
            "shoulder_tilt_vs_baseline_deg": round(median(f["tilt"] for f in body) - base["tilt"], 1),
            "tilted_pct": pct(sum(1 for f in body if abs(f["tilt"] - base["tilt"]) > TILT_LIMIT), len(body)),
            "sway": round(sway, 3), "sway_level": "frequent" if sway > 2 * SWAY_LIMIT
            else "some" if sway > SWAY_LIMIT else "steady",
            "lean_vs_baseline_pct": round((width / base["shoulder_w"] - 1) * 100)}

    touch = [(f["t"], bool(f.get("hand_at_face"))) for f in frames]
    out["hand_near_face"] = [{"t": t, "seconds": s} for t, s in stretches(touch, 0.4)]
    out["hands_visible_pct"] = pct(sum(1 for f in frames if f.get("hands")), n)
    return out


def pct(part, whole):
    return round(100 * part / whole) if whole else 0


def stamp(t):
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


def transcript_markdown(segments):
    lines = ["# Transcript", "",
             "Times are positions in the recording. Transcription can mishear words and drop fillers.", ""]
    for s in segments:
        label = f"Q{s['q']}" if s["q"] is not None else "Recording"
        if s["part"]:
            label += f" follow-up {s['part']}"
        lines += [f"## {label}: {s['text']}", "",
                  f"Answer {stamp(s['start'])} to {stamp(s['end'])}", ""]
        sentence, begin, prev_end = [], None, None
        for w in s.get("word_list", []):
            if prev_end is not None and w["s"] - prev_end > LONG_PAUSE:
                if sentence:
                    lines.append(f"[{stamp(begin)}] {' '.join(sentence)}")
                    sentence = []
                lines.append(f"*(pause {w['s'] - prev_end:.1f}s)*")
            if not sentence:
                begin = w["s"]
            sentence.append(w["w"].strip())
            prev_end = w["e"]
            if w["w"].strip().endswith((".", "?", "!")) or len(sentence) >= 30:
                lines.append(f"[{stamp(begin)}] {' '.join(sentence)}")
                sentence = []
        if sentence:
            lines.append(f"[{stamp(begin)}] {' '.join(sentence)}")
        if not s.get("word_list"):
            lines.append("*(no speech detected)*")
        lines.append("")
    return "\n".join(lines)


def spread(segments, count):
    """`count` timestamps spread evenly over the answer time of these segments."""
    total = sum(s["end"] - s["start"] for s in segments)
    out = []
    for i in range(count):
        target = total * (i + 0.5) / count
        for s in segments:
            length = s["end"] - s["start"]
            if target <= length:
                out.append(s["start"] + target)
                break
            target -= length
    return out


def latest_session(root):
    found = [d for d in root.glob("*") if (d / "recording.mp4").exists() or (d / "recording.webm").exists()]
    return max(found, key=lambda d: d.name) if found else None


# ---------------------------------------------------------------- media

def tool(name):
    exe = shutil.which(name)
    if not exe:
        sys.exit(f"{name} not found on PATH.")
    return exe


def probe(path):
    run = subprocess.run([tool("ffprobe"), "-v", "error", "-show_entries",
                          "format=duration:stream=codec_type,width,height", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True)
    info = json.loads(run.stdout)
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    try:
        duration = float(info["format"]["duration"])
    except (KeyError, ValueError):
        duration = 0.0  # an interrupted webm has no duration header
    return duration, video, any(s["codec_type"] == "audio" for s in info["streams"])


def load_audio(path):
    import numpy as np
    run = subprocess.run([tool("ffmpeg"), "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE),
                          "-f", "f32le", "-"], capture_output=True, check=True)
    return np.frombuffer(run.stdout, dtype=np.float32).copy()


def loudness_db(audio, words):
    """Average level of the audio while words were being spoken (relative, dBFS)."""
    import numpy as np
    parts = [audio[int(w["s"] * RATE):int(w["e"] * RATE)] for w in words]
    parts = [p for p in parts if len(p)]
    if not parts:
        return None
    joined = np.concatenate(parts)
    return round(float(20 * np.log10(np.sqrt(np.mean(joined ** 2)) + 1e-9)), 1)


# ---------------------------------------------------------------- transcription

def add_cuda_dlls():
    """ctranslate2 needs the CUDA DLLs that the nvidia-* wheels install."""
    for entry in sys.path:
        for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin"):
            folder = Path(entry) / sub
            if folder.is_dir():
                os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"
                os.add_dll_directory(str(folder))


def load_whisper(device, compute):
    from faster_whisper import WhisperModel
    kwargs = {"device": device, "compute_type": compute, "download_root": str(MODELS / "whisper")}
    try:  # offline first: no network check once the model is here
        return WhisperModel(WHISPER_MODEL, local_files_only=True, **kwargs)
    except Exception:
        print(f"Downloading the {WHISPER_MODEL} speech model (first run only)…", flush=True)
        return WhisperModel(WHISPER_MODEL, **kwargs)


def transcribe(audio, segments, vocabulary, cpu):
    """Adds word_list to each segment. Returns the device used."""
    if sys.platform == "win32":
        add_cuda_dlls()
    options = [("cpu", "int8")] if cpu else [("cuda", "int8_float16"), ("cpu", "int8")]
    words_hint = ", ".join(dict.fromkeys(vocabulary + BASE_VOCABULARY))
    for device, compute in options:
        try:
            model = load_whisper(device, compute)
            for i, seg in enumerate(segments):
                print(f"Transcribing answer {i + 1}/{len(segments)} on {device}…", flush=True)
                offset = max(0.0, seg["start"] - 0.2)
                clip = audio[int(offset * RATE):int((seg["end"] + 0.3) * RATE)]
                if len(clip) < RATE // 2:
                    seg["word_list"] = []
                    continue
                found, _ = model.transcribe(
                    clip, language="en", word_timestamps=True, condition_on_previous_text=False,
                    vad_filter=True, vad_parameters={"min_silence_duration_ms": 1000},
                    initial_prompt=f"Um, so, uh, like, you know, I mean... {words_hint}.",
                    hotwords=f"um uh {words_hint}")
                seg["word_list"] = [{"w": w.word.strip(), "s": w.start + offset, "e": w.end + offset}
                                    for part in found if part.avg_logprob >= MIN_LOGPROB
                                    for w in (part.words or [])]
            return f"{device} ({compute})"
        except Exception as e:
            if device == "cpu":
                raise
            print(f"GPU transcription failed ({e}). Falling back to CPU.", flush=True)


# ---------------------------------------------------------------- video

def mediapipe_model(kind):
    family, name = MEDIAPIPE_FILES[kind]
    path = MODELS / f"{name}.task"
    if not path.exists():
        print(f"Downloading {name} (first run only)…", flush=True)
        MODELS.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(MEDIAPIPE_URL.format(family, name), tmp)
        tmp.replace(path)
    # Pass bytes, not a path: MediaPipe on Windows can fail on some absolute paths.
    return path.read_bytes()


def make_detectors():
    from mediapipe.tasks.python import BaseOptions, vision
    base = lambda kind: BaseOptions(model_asset_buffer=mediapipe_model(kind))  # noqa: E731
    mode = vision.RunningMode.VIDEO
    face = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=base("face"), running_mode=mode, num_faces=1,
        output_face_blendshapes=True, output_facial_transformation_matrixes=True))
    pose = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
        base_options=base("pose"), running_mode=mode, num_poses=1))
    hand = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=base("hand"), running_mode=mode, num_hands=2))
    return face, pose, hand


def measure_frame(rgb, ms, detectors):
    """Per-frame values; keys stay absent when something isn't detected."""
    import mediapipe as mp
    face_d, pose_d, hand_d = detectors
    height, width = rgb.shape[:2]
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    row = {"frame_lum": float(rgb[::4, ::4].mean())}
    box = None
    face = face_d.detect_for_video(image, ms)
    if face.face_landmarks and face.face_blendshapes and face.facial_transformation_matrixes:
        pts = face.face_landmarks[0]
        x0, x1 = min(p.x for p in pts), max(p.x for p in pts)
        y0, y1 = min(p.y for p in pts), max(p.y for p in pts)
        box = (x0, y0, x1, y1)
        m = face.facial_transformation_matrixes[0]
        s = {c.category_name: c.score for c in face.face_blendshapes[0]}
        row["yaw"] = math.degrees(math.atan2(-m[2][0], math.hypot(m[0][0], m[1][0])))
        row["pitch"] = math.degrees(math.atan2(m[2][1], m[2][2]))
        row["eye_x"] = (s["eyeLookOutLeft"] - s["eyeLookInLeft"] + s["eyeLookInRight"] - s["eyeLookOutRight"]) / 2
        row["eye_y"] = (s["eyeLookDownLeft"] + s["eyeLookDownRight"] - s["eyeLookUpLeft"] - s["eyeLookUpRight"]) / 2
        row["smile"] = (s["mouthSmileLeft"] + s["mouthSmileRight"]) / 2
        row["face_h"], row["face_cy"] = y1 - y0, (y0 + y1) / 2
        crop = rgb[max(0, int(y0 * height)):int(y1 * height) + 1, max(0, int(x0 * width)):int(x1 * width) + 1]
        if crop.size:
            row["face_lum"] = float(crop.mean())

    pose = pose_d.detect_for_video(image, ms)
    if pose.pose_landmarks:
        p = pose.pose_landmarks[0]
        nose, left, right = p[0], p[11], p[12]
        if min(left.visibility, right.visibility) > 0.5 and nose.visibility > 0.5:
            dx, dy = (left.x - right.x) * width, (left.y - right.y) * height
            shoulder_w = math.hypot(dx, dy)
            if shoulder_w > 20:
                mid_y = (left.y + right.y) / 2
                row["shoulder_w"] = shoulder_w
                row["shoulder_x"] = (left.x + right.x) / 2 * width
                row["tilt"] = math.degrees(math.atan2(dy, abs(dx)))
                row["torso"] = (mid_y - nose.y) * height / shoulder_w

    hands = hand_d.detect_for_video(image, ms)
    row["hands"] = len(hands.hand_landmarks)
    if box:
        mx, my = (box[2] - box[0]) * 0.1, (box[3] - box[1]) * 0.1
        row["hand_at_face"] = any(box[0] - mx <= p.x <= box[2] + mx and box[1] - my <= p.y <= box[3] + my
                                  for h in hands.hand_landmarks for p in h)
    return row


def analyze_video(path, video, windows):
    """Per-frame rows and JPEG thumbnails for the frames inside the given time windows."""
    import numpy as np
    from PIL import Image
    width = min(FRAME_WIDTH, video["width"])
    width -= width % 2
    height = int(round(video["height"] * width / video["width"] / 2)) * 2
    size = width * height * 3
    detectors = make_detectors()
    proc = subprocess.Popen([tool("ffmpeg"), "-v", "error", "-i", str(path), "-an",
                             "-vf", f"fps={FPS},scale={width}:{height}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                            stdout=subprocess.PIPE)
    rows, thumbs, index = [], {}, 0
    while True:
        raw = proc.stdout.read(size)
        if len(raw) < size:
            break
        t = index / FPS
        index += 1
        if not any(a <= t <= b for a, b in windows):
            continue
        rgb = np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3).copy()
        rows.append({"t": t, **measure_frame(rgb, int(t * 1000), detectors)})
        small = Image.fromarray(rgb)
        small.thumbnail((480, 480))
        buf = io.BytesIO()
        small.save(buf, "JPEG", quality=80)
        thumbs[t] = buf.getvalue()
        if len(rows) % 500 == 0:
            print(f"Video: {stamp(t)} processed…", flush=True)
    proc.wait()
    for d in detectors:
        d.close()
    return rows, thumbs


def contact_sheet(items, thumbs, path, columns=4):
    """items: [(t, label)]. Saves a labelled grid of the nearest analysed frames."""
    from PIL import Image, ImageDraw, ImageFont
    if not items or not thumbs:
        return None
    times = sorted(thumbs)
    cells = []
    for t, label in items:
        near = min(times, key=lambda x: abs(x - t))
        cells.append((Image.open(io.BytesIO(thumbs[near])), f"{stamp(near)} {label}".strip()))
    w, h = cells[0][0].size
    rows = math.ceil(len(cells) / columns)
    sheet = Image.new("RGB", (w * columns, h * rows), "black")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=22)
    for i, (img, text) in enumerate(cells):
        x, y = (i % columns) * w, (i // columns) * h
        sheet.paste(img, (x, y))
        box = draw.textbbox((x + 6, y + 4), text, font=font)
        draw.rectangle((box[0] - 4, box[1] - 3, box[2] + 4, box[3] + 3), fill="black")
        draw.text((x + 6, y + 4), text, fill="white", font=font)
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, "JPEG", quality=82)
    return path.name


def flagged_moments(per_answer, limit=12):
    """The longest look-aways, slouches and hand-to-face moments, for a closer look."""
    found = []
    for a in per_answer:
        v = a.get("video", {})
        found += [(x["seconds"], x["t"], "look away") for x in v.get("look_aways", [])]
        found += [(x["seconds"], x["t"], "hand") for x in v.get("hand_near_face", [])]
        if isinstance(v.get("posture"), dict):
            found += [(x["seconds"], x["t"], "slouch") for x in v["posture"]["slouch_stretches"]]
    picked = []
    for kind in ("hand", "look away", "slouch"):  # some of each before filling by length
        picked += sorted((f for f in found if f[2] == kind), reverse=True)[:limit // 3]
    picked += [f for f in sorted(found, reverse=True) if f not in picked]
    return sorted((t + s / 2, label) for s, t, label in picked[:limit])


# ---------------------------------------------------------------- main

def main():
    p = argparse.ArgumentParser(description="Analyze an interview practice recording")
    p.add_argument("session", nargs="?", help="session folder (default: latest with a recording)")
    p.add_argument("--cpu", action="store_true", help="don't use the GPU for transcription")
    p.add_argument("--no-video", action="store_true")
    p.add_argument("--no-transcript", action="store_true")
    a = p.parse_args()
    folder = Path(a.session).resolve() if a.session else latest_session(SESSIONS)
    if not folder:
        sys.exit("No session with a recording found.")
    recording = next((f for f in (folder / "recording.mp4", folder / "recording.webm") if f.exists()), None)
    if not recording:
        sys.exit(f"No recording in {folder}")
    out = folder / "analysis"
    out.mkdir(exist_ok=True)
    print(f"Session: {folder}", flush=True)

    read = lambda f: json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}  # noqa: E731
    log = read(folder / "events.json")
    asked = read(folder / "questions.json")
    events = log.get("events", [])
    duration, video, has_audio = probe(recording)
    audio = load_audio(recording) if has_audio else None
    if audio is not None:
        duration = max(duration, len(audio) / RATE)
    segments = segments_from_events(events, duration)

    result = {"session": folder.name, "recording": recording.name, "duration_s": round(duration, 1),
              "settings": log.get("settings", {}), "warnings": []}
    if not events:
        result["warnings"].append("No event log: answers are not split by question.")
    if audio is None:
        result["warnings"].append("The recording has no audio.")

    questions = {q.get("id", i + 1): q for i, q in enumerate(asked.get("questions", []))}
    answers = []
    for s in segments:
        q = questions.get(s["q"], {})
        answers.append({"q": s["q"], "part": s["part"], "question": s["text"], "type": q.get("type"),
                        "start": round(s["start"], 1), "end": round(s["end"], 1),
                        "target_s": (q.get("target_seconds") if not s["part"] else 60),
                        "repeats_requested": sum(1 for e in events if e.get("type") == "repeat"
                                                 and (e.get("q"), e.get("part")) == (s["q"], s["part"]))})

    if audio is not None and not a.no_transcript:
        result["transcribed_on"] = transcribe(audio, segments, asked.get("vocabulary", []), a.cpu)
        for s, answer in zip(segments, answers):
            answer["speech"] = speech_metrics(s["word_list"], s["start"], s["end"])
            answer["speech"]["loudness_db"] = loudness_db(audio, s["word_list"])
        (out / "transcript.md").write_text(transcript_markdown(segments), encoding="utf-8")

    if video and not a.no_video:
        window = calibration_window(events)
        windows = [(s["start"], s["end"]) for s in segments] + ([window] if window else [])
        rows, thumbs = analyze_video(recording, video, windows)
        base, source = baseline_from(rows, window)
        result["baseline"] = {"source": source,
                              "face_height_share_of_frame": base["face_h"] and round(base["face_h"], 2),
                              "face_centre_from_top": base["face_cy"] and round(base["face_cy"], 2)}
        shutil.rmtree(out / "sheets", ignore_errors=True)
        result["sheets"] = []
        for s, answer in zip(segments, answers):
            answer["video"] = video_metrics([r for r in rows if s["start"] <= r["t"] <= s["end"]], base)
        for q in dict.fromkeys(s["q"] for s in segments):
            parts = [s for s in segments if s["q"] == q]
            name = f"q{int(q):02d}.jpg" if q is not None else "recording.jpg"
            if contact_sheet([(t, "") for t in spread(parts, 12)], thumbs, out / "sheets" / name):
                result["sheets"].append(f"sheets/{name}")
        if contact_sheet(flagged_moments(answers), thumbs, out / "sheets" / "flagged.jpg"):
            result["sheets"].append("sheets/flagged.jpg")

    result["answers"] = answers
    (out / "metrics.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"Done. Results in {out}")


if __name__ == "__main__":
    main()
