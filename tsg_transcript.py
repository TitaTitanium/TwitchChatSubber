# Standard Libraries
import bisect
import html
import re
from pathlib import Path

# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def transcriptParseTime(raw):
    # Accepts HH:MM:SS.mmm, H:MM:SS,mmm, or WebVTT MM:SS.mmm
    cleaned = raw.strip().replace(",", ".")
    parts = cleaned.split(":")
    if len(parts) == 2:
        hours, minutes, seconds = 0, int(parts[0]), float(parts[1])
    elif len(parts) == 3:
        hours, minutes, seconds = int(parts[0]), int(parts[1]), float(parts[2])
    else:
        raise ValueError(f"Unrecognized timestamp: {raw}")
    return max(0, int(round((hours * 3600 + minutes * 60 + seconds) * 1000)))

def transcriptCleanText(lines):
    cleanedLines = []
    for line in lines:
        # Strip inline WebVTT/HTML tags (<00:01:02.340>, <c>, <i>) and ASS overrides ({\an8})
        text = re.sub(r"<[^>]+>", "", line)
        text = re.sub(r"\{[^}]+\}", "", text)
        text = html.unescape(text)
        text = re.sub(r"[ \t]+", " ", text).strip()
        if text:
            cleanedLines.append(text)
    return "\n".join(cleanedLines)

def transcriptNormalizeCues(rawCues):
    # Drop empty/invalid cues, sort by start time, and merge adjacent identical cues
    # (YouTube auto-generated .vtt files often insert 10ms duplicate bridge cues)
    valid = [(s, e, t) for s, e, t in rawCues if t and e > s]
    valid.sort(key=lambda c: (c[0], c[1]))

    merged = []
    for start_ms, end_ms, text in valid:
        if merged and merged[-1][2] == text and start_ms <= merged[-1][1] + 50:
            prevStart, prevEnd, prevText = merged[-1]
            merged[-1] = (prevStart, max(prevEnd, end_ms), prevText)
        else:
            merged.append((start_ms, end_ms, text))
    return merged

# --------------------------------------------------------------------------
# Format Parsers (.srt, .vtt, .sbv)
# --------------------------------------------------------------------------

def transcriptParseSRT(content):
    cues = []
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = [line.rstrip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue

        arrowIdx = next((i for i, line in enumerate(lines) if "-->" in line), -1)
        if arrowIdx == -1:
            continue

        timing = lines[arrowIdx].split("-->")
        if len(timing) < 2:
            continue

        try:
            start_ms = transcriptParseTime(timing[0])
            end_ms = transcriptParseTime(timing[1].strip().split()[0])
        except ValueError:
            continue

        text = transcriptCleanText(lines[arrowIdx + 1:])
        if text:
            cues.append((start_ms, end_ms, text))
    return cues

def transcriptParseVTT(content):
    cues = []
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = [line.rstrip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue

        firstUpper = lines[0].upper()
        if firstUpper.startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue

        arrowIdx = next((i for i, line in enumerate(lines) if "-->" in line), -1)
        if arrowIdx == -1:
            continue

        timing = lines[arrowIdx].split("-->")
        if len(timing) < 2:
            continue

        try:
            start_ms = transcriptParseTime(timing[0])
            # Ignore trailing WebVTT cue settings like "align:start position:0%"
            end_ms = transcriptParseTime(timing[1].strip().split()[0])
        except ValueError:
            continue

        text = transcriptCleanText(lines[arrowIdx + 1:])
        if text:
            cues.append((start_ms, end_ms, text))
    return cues

def transcriptParseSBV(content):
    cues = []
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = [line.rstrip() for line in block.splitlines() if line.strip()]
        if len(lines) < 2 or "," not in lines[0]:
            continue

        parts = lines[0].split(",", 1)
        try:
            start_ms = transcriptParseTime(parts[0])
            end_ms = transcriptParseTime(parts[1])
        except ValueError:
            continue

        text = transcriptCleanText(lines[1:])
        if text:
            cues.append((start_ms, end_ms, text))
    return cues

# --------------------------------------------------------------------------
# Public Loader & Lookup
# --------------------------------------------------------------------------

def transcriptLoadFile(filePath):
    ext = Path(filePath).suffix.lower()
    parsers = {
        ".srt": transcriptParseSRT,
        ".vtt": transcriptParseVTT,
        ".sbv": transcriptParseSBV,
    }
    if ext not in parsers:
        raise ValueError(f"Unsupported transcript format: {ext or 'unknown'}")

    try:
        with open(filePath, "r", encoding="utf-8-sig") as f:
            raw = f.read()
    except UnicodeDecodeError:
        with open(filePath, "r", encoding="cp1252", errors="replace") as f:
            raw = f.read()

    normalized = raw.replace("\r\n", "\n").replace("\r", "\n")
    cues = transcriptNormalizeCues(parsers[ext](normalized))
    starts = [c[0] for c in cues]
    maxDuration = max((e - s for s, e, _ in cues), default=0)

    return {
        "path": filePath,
        "name": Path(filePath).name,
        "format": ext,
        "cues": cues,
        "starts": starts,
        "maxDuration": maxDuration,
    }

def transcriptGetActiveLines(transcriptData, timelineSeconds):
    if not transcriptData or not transcriptData.get("cues"):
        return []

    t_ms = int(max(0.0, timelineSeconds) * 1000)
    cues = transcriptData["cues"]
    starts = transcriptData["starts"]
    maxDuration = transcriptData.get("maxDuration", 0)

    right = bisect.bisect_right(starts, t_ms)
    if right <= 0:
        return []

    # Scan only cues whose start_ms could still be active at t_ms
    left = bisect.bisect_left(starts, max(0, t_ms - maxDuration))
    activeLines = []
    for start_ms, end_ms, text in cues[left:right]:
        if start_ms <= t_ms < end_ms:
            activeLines.extend(text.split("\n"))
    return activeLines