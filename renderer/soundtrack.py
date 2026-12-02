"""Acoustic evidence and animation curves from mono PCM. Times are clip-relative."""
import re
import unicodedata

import numpy as np


def _mono(samples):
    values = np.asarray(samples)
    if np.issubdtype(values.dtype, np.integer):
        scale = max(abs(np.iinfo(values.dtype).min), np.iinfo(values.dtype).max)
        values = values.astype(np.float64) / scale
    values = np.asarray(values, np.float64)
    if values.ndim == 2:
        values = values.mean(axis=1)
    if values.ndim != 1:
        raise ValueError("Expected mono samples or a samples-by-channels array")
    return np.nan_to_num(values)


def _windows(samples, width):
    padding = (-len(samples)) % width
    return np.pad(samples, (0, padding)).reshape(-1, width)


def timing(x, rate, fps):
    """Measure the *fitted* audio, including silence, rather than scaling old timestamps."""
    if rate <= 0 or fps <= 0:
        raise ValueError("Sample rate and frame rate must be positive")
    samples = _mono(x)
    frames = int(np.ceil(len(samples) * fps / rate))
    empty = {"hits": [], "envelope": [0.0] * frames, "active_start": 0.0, "active_end": 0.0}
    if not len(samples):
        return empty

    width = max(1, round(rate * .010))
    hop = width / rate
    windows = _windows(samples, width)
    rms = np.sqrt(np.mean(windows ** 2, axis=1))
    peak = float(rms.max())
    if peak < .0005:
        return empty
    floor = min(float(np.percentile(rms, 12)), peak * .14)
    gate = max(.0004, peak * .035, floor * 1.7)
    active = np.flatnonzero(rms > gate)
    if not len(active):
        return empty

    # Transient strength uses the excess above the recent level. A sustained
    # note must fall and rise again before it can produce another strong onset.
    lookback = 7
    history = np.lib.stride_tricks.sliding_window_view(np.pad(rms, (lookback, 0)), lookback + 1)
    previous = np.median(history[:, :-1], axis=1)
    growth = rms - previous
    strength = np.where((rms > gate * 1.3) & (rms > previous * 1.7), growth, 0)
    # The same weak transient can be distinct in a quiet room and masked by
    # ongoing chatter in a noisier take. Raise prominence with the noise bed.
    background = float(np.median(rms))
    threshold = max(gate, peak * .055, min(peak * .22, background * 3.0))
    candidates = np.flatnonzero(strength > threshold)
    hits = []
    # Cluster the rising edge around each local attack, then retain the earliest
    # audible edge rather than the (later) ringing or resonant energy peak.
    if len(candidates):
        groups = np.split(candidates, np.flatnonzero(np.diff(candidates) > 1) + 1)
        for group in groups:
            first = int(group[0])
            attack = float(strength[group].max())
            if hits and (first - hits[-1][0]) * hop < .09:
                if attack > 2 * hits[-1][1]:
                    hits[-1] = (first, attack)
                continue
            hits.append((first, attack))

    # Integrate using exact frame boundaries even when rate/fps is fractional.
    boundaries = np.minimum(np.rint(np.arange(frames + 1) * rate / fps).astype(int), len(samples))
    sums = np.r_[0., np.cumsum(samples ** 2)]
    frame_energy = np.sqrt(np.maximum(0., np.diff(sums[boundaries])) / np.maximum(1, np.diff(boundaries)))
    ceiling = max(float(np.percentile(frame_energy, 94)), float(frame_energy.max()) * .45, gate * 1.1)
    envelope = np.clip((frame_energy - floor) / max(.0001, ceiling - floor), 0, 1)
    duration = len(samples) / rate
    return {
        "hits": [round(i * hop, 4) for i, _ in hits],
        "envelope": np.round(envelope, 3).tolist(),
        "active_start": round(float(active[0]) * hop, 4),
        "active_end": round(min(duration, (float(active[-1]) + 1) * hop), 4),
    }


def _spoken_words(text):
    """Keep plausible Hindi/English words, dropping unsupported scripts and ASR stutters."""
    text = " ".join((text or "").split())[:240]
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 2:
        return ""
    if any("LATIN" not in unicodedata.name(c, "") and "DEVANAGARI" not in unicodedata.name(c, "") for c in letters):
        return ""
    if re.search(r"\b(\w{1,3})(?:[ -]+\1){2,}\b", text, flags=re.I):
        return ""
    return text


def describe(x, rate, labels=(), transcript=""):
    """Classify broad audible gestures for direction. Model labels are hypotheses."""
    samples = _mono(x)
    labels = [label for label in (labels or ()) if isinstance(label, str)]
    tags = " ".join(labels).casefold()
    curve = timing(samples, rate, 24)
    waveform = np.asarray(curve["envelope"])
    duration = len(samples) / rate
    energy = float(np.sqrt(np.mean(samples ** 2))) if samples.size else 0.0
    words = _spoken_words(transcript)
    # Without independent lexical evidence, describe a performed vocal sound
    # as a voice. A speech classifier alone cannot supply words or emotion.
    speech_hint = any(term in tags for term in ("speech", "speaking", "conversation", "narration", "whisper", "chant", "singing"))
    if len(words.split()) < 2 and not speech_hint:
        words = ""
    tonal = 0.
    if len(samples):
        spectra = abs(np.fft.rfft(_windows(samples, 1024) * np.hanning(1024), axis=1))
        mass = (spectra ** 2).sum(axis=0)
        tonal = float(mass @ np.fft.rfftfreq(1024, d=1 / rate)) / max(1.e-12, float(mass.sum()))
    tone = "bright" if tonal > 1400 else "low"

    if not curve["active_end"]:
        kind, gesture = "texture", "near-silence"
        words = ""
    elif any(term in tags for term in ("clapping", "finger snapping", "hands", "tap", "knock")):
        kind, gesture = "impact", "percussive taps or claps"
    elif any(term in tags for term in ("percussion", "glass", "dishes", "clink", "chink", "bell")):
        kind, gesture = "impact", "ringing percussive contacts"
    elif any(term in tags for term in ("motor", "engine", "vehicle", "rumble")):
        kind, gesture = "sweep", "motor-like movement"
    elif any(term in tags for term in ("squeak", "squeal", "whistl", "chirp")):
        kind, gesture = "sweep", "a pitched squeak or call"
    elif "fart" in tags or any(term in tags for term in ("rasp", "buzz", "vibrat")):
        kind, gesture = "texture", "a short buzzing or rasping sound"
    elif speech_hint or words:
        kind = "voice"
        gesture = "a pitched vocal phrase" if "chant" in tags or "singing" in tags else "a vocal phrase"
    elif curve["hits"] and np.mean(waveform > .18) < .38:
        kind, gesture = "impact", "separated percussive attacks"
    else:
        kind, gesture = "texture", "a sustained changing sound"

    # A recognizer can emit phantom words on friction, claps, and engine noise.
    # Preserve the original take regardless; dialogue evidence is opt-in by kind.
    if kind != "voice":
        words = ""
    return {
        "kind": kind, "descriptor": gesture, "tone": tone, "duration": round(duration, 4),
        "energy": round(energy, 4), "sound_labels": labels, "words": words,
        "transcript_status": ("tentative" if words else "unresolved") if kind == "voice" else "none",
        "hits": curve["hits"], "active_start": curve["active_start"], "active_end": curve["active_end"],
    }
