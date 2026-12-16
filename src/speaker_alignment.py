"""Align diarization turns to existing Whisper segments without changing text."""
from collections import defaultdict
import math


def _union_length(intervals):
    """Count covered time once even if same-speaker turns overlap."""
    end = None
    total = 0.0
    for left, right in sorted(intervals):
        if end is None or left >= end:
            total += right - left
            end = right
        elif right > end:
            total += right - end
            end = right
    return total


def align_segments(segments, turns, speaker_map=None,
                   min_coverage=0.60, min_margin=0.15):
    """Return a new transcript; abstain when speaker attribution is ambiguous.

    Coverage is an overlap fraction, not calibrated model confidence.
    Mapping is manually verified and scoped to this specific diarization run.
    """
    speaker_map = speaker_map or {}
    labels = {t["speaker"] for t in turns}
    if set(speaker_map) - labels:
        raise ValueError("Speaker map contains labels absent from this diarization")
    if not all(isinstance(v, str) and v.strip() for v in speaker_map.values()):
        raise ValueError("Speaker names must be non-empty strings")
    if not 0 <= min_coverage <= 1 or not 0 <= min_margin <= 1:
        raise ValueError("Alignment thresholds must be between 0 and 1")
    ordered = sorted(turns, key=lambda t: t["start"])
    output = []
    for segment in segments:
        start, end = float(segment["start"]), float(segment["end"])
        if not math.isfinite(start) or not math.isfinite(end) or end < start:
            raise ValueError("Invalid transcript segment timestamps")
        duration = end - start
        by_speaker = defaultdict(list)
        for turn in ordered:
            if turn["start"] >= end:
                break
            left = max(start, turn["start"])
            right = min(end, turn["end"])
            if right > left:
                by_speaker[turn["speaker"]].append((left, right))
        scores = sorted(
            ((label, _union_length(intervals) / duration)
             for label, intervals in by_speaker.items()),
            key=lambda item: (-item[1], item[0]),
        ) if duration > 0 else []
        best = scores[0][1] if scores else 0.0
        second = scores[1][1] if len(scores) > 1 else 0.0
        label = "UNKNOWN"
        if not scores:
            status = "no_overlap"
        elif best < min_coverage or best - second < min_margin:
            status = "ambiguous"
        else:
            label = scores[0][0]
            status = "assigned"
        output.append({
            **segment,
            "speaker": label,
            "speaker_name": speaker_map.get(label),
            "speaker_status": status,
            "speaker_overlap_ratio": round(best, 4),
            "speaker_candidates": [
                {"speaker": name, "overlap_ratio": round(score, 4)}
                for name, score in scores
            ],
        })
    return output
