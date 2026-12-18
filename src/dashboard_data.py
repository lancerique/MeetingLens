"""Read-only data access and analysis helpers for the MeetingLens dashboard."""
from collections import Counter
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path

CATEGORIES = ("topic", "opportunity", "question", "risk", "action", "commitment",
              "recommendation", "decision")
CATEGORY_NAMES = {
    "topic": "Topics", "opportunity": "Opportunities", "question": "Questions",
    "risk": "Risks", "action": "Actions", "commitment": "Commitments",
    "recommendation": "Recommendations", "decision": "Decisions",
}
STATUSES = ("reported", "proposed", "agreed", "inferred")
MAX_FILE_BYTES = 128 * 1024 * 1024


class DashboardDataError(ValueError):
    """An output file is absent, unreadable or incompatible."""


@dataclass(frozen=True)
class MeetingRun:
    path: Path
    updated: float


@dataclass(frozen=True)
class AnalysisRun:
    path: Path
    updated: float
    label: str


def output_root(project_root: Path) -> Path:
    configured = os.environ.get("MEETINGLENS_OUTPUT_DIR")
    return (Path(configured).expanduser() if configured else
            project_root / "data" / "output").resolve()


def local_file(path: Path, root: Path) -> bool:
    """Only follow files that resolve inside the configured output root."""
    try:
        return path.is_file() and path.resolve().is_relative_to(root.resolve())
    except (OSError, RuntimeError):
        return False


def local_bytes(path: Path, root: Path) -> bytes:
    if not local_file(path, root):
        raise DashboardDataError(f"{path.name} is missing or outside the output folder.")
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise DashboardDataError(f"{path.name} exceeds the 128 MB dashboard limit.")
        return path.read_bytes()
    except OSError as exc:
        raise DashboardDataError(f"Unable to read {path.name}.") from exc


def read_json(path: Path, root: Path):
    try:
        return json.loads(local_bytes(path, root).decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise DashboardDataError(f"{path.name} is not valid UTF-8 JSON.") from exc


def discover_runs(root: Path) -> list[MeetingRun]:
    """Find completed transcription or intelligence outputs, including standalone reports."""
    if not root.is_dir():
        return []
    found: dict[Path, float] = {}
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        # Checkpoints are not finished reports. Avoid expensive traversal.
        dirs[:] = [d for d in dirs if d != "checkpoints" and not (base / d).is_symlink()]
        candidates = []
        if "transcript.json" in names:
            candidates.append((base, base / "transcript.json"))
        if "meeting_intelligence.json" in names and base.parent.name == "intelligence":
            candidates.append((base.parent.parent, base / "meeting_intelligence.json"))
        for run, artifact in candidates:
            if not local_file(artifact, root):
                continue
            try:
                updated = artifact.stat().st_mtime
            except OSError:
                continue
            found[run] = max(updated, found.get(run, 0.0))
    return sorted((MeetingRun(p, t) for p, t in found.items()),
                  key=lambda row: (-row.updated, str(row.path)))


def discover_analyses(run: Path, root: Path) -> list[AnalysisRun]:
    items = []
    for path in (run / "intelligence").glob("*/meeting_intelligence.json"):
        if not local_file(path, root):
            continue
        try:
            report = read_json(path, root)
            meta = report.get("metadata", {}) if isinstance(report, dict) else {}
            if not isinstance(meta, dict):
                meta = {}
            provider = meta.get("provider", {})
            if not isinstance(provider, dict):
                provider = {}
            scope = "Preview" if meta.get("preview") else "Full analysis"
            label = (f"{meta.get('profile', 'Unknown profile')} · "
                     f"{provider.get('model', 'Unknown model')} · {scope}")
        except DashboardDataError:
            label = "Unreadable analysis"
        # The suffix distinguishes repeat runs using different configurations.
        try:
            items.append(AnalysisRun(path.parent, path.stat().st_mtime,
                                     f"{label} · {path.parent.name[-16:]}"))
        except OSError:
            continue
    return sorted(items, key=lambda row: (-row.updated, str(row.path)))


def _number(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _valid_interval(start, end) -> bool:
    return _number(start) and _number(end) and 0 <= start <= end


def load_report(path: Path, root: Path) -> dict:
    data = read_json(path, root)
    if not isinstance(data, dict) or not isinstance(data.get("metadata"), dict):
        raise DashboardDataError("Intelligence report lacks metadata.")
    findings = data.get("findings")
    summary = data.get("executive_summary_ids")
    if not isinstance(findings, list) or not isinstance(summary, list):
        raise DashboardDataError("Intelligence report lacks findings or summary IDs.")
    seen = set()
    for f in findings:
        if not isinstance(f, dict) or any(
            not isinstance(f.get(k), str) for k in
            ("id", "category", "status", "statement", "owner", "due")
        ):
            raise DashboardDataError("Intelligence report contains an incompatible finding.")
        if not f["id"] or f["id"] in seen:
            raise DashboardDataError("Intelligence report contains duplicate or empty finding IDs.")
        seen.add(f["id"])
        evidence = f.get("evidence")
        if not isinstance(evidence, list) or any(
            not isinstance(e, dict) or type(e.get("segment_id")) is not int
            or not isinstance(e.get("quote"), str)
            or not isinstance(e.get("speaker"), str)
            or not _valid_interval(e.get("start"), e.get("end"))
            for e in evidence
        ):
            raise DashboardDataError("Intelligence report contains incompatible evidence.")
    if any(not isinstance(s, str) or s not in seen for s in summary):
        raise DashboardDataError("Executive summary refers to a missing finding.")
    return data


def _speaker(row: dict) -> str:
    # Phase 3 marks ambiguous/unassigned speaker segments explicitly.
    if "speaker_status" in row and row["speaker_status"] != "assigned":
        return "UNKNOWN"
    speaker = row.get("speaker_name") or row.get("speaker") or "UNKNOWN"
    return speaker if isinstance(speaker, str) else "UNKNOWN"


def load_transcript(path: Path, root: Path, *, corrected: bool = False) -> list[dict]:
    """Normalize raw, speaker-aligned or analysis-corrected transcript JSON."""
    data = read_json(path, root)
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        raise DashboardDataError(f"{path.name} has no segment list.")
    result = []
    seen = set()
    for row in data["segments"]:
        if not isinstance(row, dict):
            raise DashboardDataError(f"{path.name} contains an invalid segment.")
        sid = row.get("segment_id") if corrected else row.get("id")
        text = row.get("text")
        raw_text = row.get("raw_text") if corrected else text
        start, end = row.get("start"), row.get("end")
        if (type(sid) is not int or sid in seen or
                not isinstance(text, str) or not isinstance(raw_text, str)
                or not _valid_interval(start, end)):
            raise DashboardDataError(f"{path.name} contains an invalid or duplicate segment.")
        seen.add(sid)
        result.append({"segment_id": sid, "start": float(start), "end": float(end),
                       "text": text, "raw_text": raw_text, "speaker": _speaker(row)})
    return result


def aligned_to_source(raw: list[dict], enriched: list[dict]) -> bool:
    """Check identity, raw text and timestamps; does not prove speaker identity."""
    return len(raw) == len(enriched) and all(
        all(a[key] == b[key] for key in ("segment_id", "start", "end", "raw_text"))
        for a, b in zip(raw, enriched)
    )


def evidence_state(evidence: dict, raw_index: dict | None) -> str:
    if raw_index is None:
        return "Source unavailable"
    segment = raw_index.get(evidence["segment_id"])
    if segment is None:
        return "Segment not found"
    if not evidence["quote"].strip() or evidence["quote"] not in segment["raw_text"]:
        return "Quote mismatch"
    if (not math.isclose(evidence["start"], segment["start"], abs_tol=0.001)
            or not math.isclose(evidence["end"], segment["end"], abs_tol=0.001)):
        return "Timestamp mismatch"
    return "Exact text match"


def load_corrections(path: Path, root: Path) -> list[dict]:
    data = read_json(path, root)
    if not isinstance(data, list) or any(
        not isinstance(c, dict) or type(c.get("segment_id")) is not int
        or not isinstance(c.get("original"), str)
        or not isinstance(c.get("replacement"), str)
        for c in data
    ):
        raise DashboardDataError("Correction suggestions have an incompatible format.")
    return data


def filter_findings(findings: list[dict], *, query: str = "",
                    categories=(), statuses=(), speakers=()) -> list[dict]:
    terms = query.casefold().split()
    result = []
    for f in findings:
        ev = f["evidence"]
        if categories and f["category"] not in categories:
            continue
        if statuses and f["status"] not in statuses:
            continue
        if speakers and not any(e["speaker"] in speakers for e in ev):
            continue
        text = " ".join([f["id"], f["category"], f["status"], f["statement"],
                         f["owner"], f["due"]] +
                        [f"{e['speaker']} {e['segment_id']} {e['quote']}" for e in ev]).casefold()
        if all(term in text for term in terms):
            result.append(f)
    return result


def filter_segments(segments: list[dict], query: str = "", speakers=()) -> list[dict]:
    terms = query.casefold().split()
    return [s for s in segments if
            (not speakers or s["speaker"] in speakers) and
            all(term in f"{s['segment_id']} {s['speaker']} {s['text']}".casefold() for term in terms)]


def timecode(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def count_categories(findings: list[dict]) -> dict[str, int]:
    counts = Counter(f["category"] for f in findings)
    return {c: counts[c] for c in list(CATEGORIES) + sorted(set(counts) - set(CATEGORIES))}


def _nonnegative_int(value) -> int:
    return value if type(value) is int and value >= 0 else 0


def recorded_tokens(meta: dict) -> dict:
    """Current execution only; includes extraction and summary ranking."""
    extraction = meta.get("extraction_tokens_current_execution")
    ranking = meta.get("ranking_tokens_current_execution")
    if not isinstance(extraction, dict) or not isinstance(ranking, dict):
        return {"input_tokens": None, "output_tokens": None}
    return {key: _nonnegative_int(extraction.get(key)) + _nonnegative_int(ranking.get(key))
            for key in ("input_tokens", "output_tokens")}


def estimated_cost(meta: dict, input_per_million: float, output_per_million: float) -> float | None:
    tokens = recorded_tokens(meta)
    if tokens["input_tokens"] is None or tokens["output_tokens"] is None:
        return None
    return (tokens["input_tokens"] * input_per_million +
            tokens["output_tokens"] * output_per_million) / 1_000_000


def warnings_count(meta: dict) -> int:
    warnings = meta.get("validation_warnings")
    return (sum(_nonnegative_int(n) for n in warnings.values())
            if isinstance(warnings, dict) else 0)
