"""Standalone CLI: enrich a completed MeetingLens transcript with speakers."""
import argparse
import json
from collections import Counter
from pathlib import Path

from config import INPUT_DIR
from checkpoint_manager import atomic_write_json, file_fingerprint
from diarizer import SpeakerDiarizer
from speaker_alignment import align_segments


def read_json(path):
    with Path(path).open(encoding="utf-8-sig") as file:
        return json.load(file)


def timestamp(seconds):
    milliseconds = round(float(seconds) * 1000)
    whole, fraction = divmod(milliseconds, 1000)
    hours, remainder = divmod(whole, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{fraction:03d}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True, help="Original recording")
    parser.add_argument("--run", required=True, help="Existing transcript output directory")
    parser.add_argument("--speakers", type=int, default=None,
                        help="Known speaker count; omit for automatic estimation")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--reuse-diarization", action="store_true",
                        help="Reuse existing speaker turns without model inference")
    parser.add_argument("--speaker-map", help="JSON of manually verified speaker names")
    args = parser.parse_args()
    if args.speaker_map and not args.reuse_diarization:
        parser.error("Use --speaker-map with --reuse-diarization; labels may change on rerun")
    if args.reuse_diarization and args.speakers is not None:
        parser.error("--speakers cannot be changed while reusing diarization")
    audio_path = Path(args.file)
    if not audio_path.is_file():
        audio_path = INPUT_DIR / args.file
    if not audio_path.is_file():
        parser.error(f"Audio file not found: {audio_path}")
    run = Path(args.run)
    transcript_path = run / "transcript.json"
    if not transcript_path.is_file():
        parser.error(f"Completed transcript not found: {transcript_path}")
    transcript = read_json(transcript_path)
    metadata = transcript["metadata"]
    if metadata.get("file_name") != audio_path.name:
        parser.error("Original recording filename does not match transcript metadata")
    audio_hash = file_fingerprint(audio_path)
    manifest = run / "run.json"
    if manifest.is_file():
        if read_json(manifest).get("file_hash") != audio_hash:
            parser.error("Audio fingerprint does not match the original transcription run")
    else:
        print("Warning: legacy transcript has no run.json; checking filename and duration only.")
    output = run / "diarization"
    output.mkdir(exist_ok=True)
    raw_path = output / "diarization.json"
    if args.reuse_diarization:
        if not raw_path.is_file():
            parser.error(f"No saved diarization at {raw_path}")
        raw = read_json(raw_path)
        if raw["metadata"].get("audio_sha256") != audio_hash:
            parser.error("Saved speaker turns belong to a different recording")
    else:
        if raw_path.exists():
            parser.error("Saved diarization already exists. Reuse it or move the diarization folder before rerunning.")
        raw = SpeakerDiarizer(args.speakers, args.threads, args.threshold).diarize(audio_path)
        raw["metadata"]["audio_sha256"] = audio_hash
        raw["metadata"]["file_name"] = audio_path.name
    if abs(float(metadata["duration_seconds"]) - raw["metadata"]["duration_seconds"]) > 1.0:
        parser.error("Audio duration does not match transcript; check the original file")
    if not args.reuse_diarization:
        atomic_write_json(raw_path, raw)
    labels = sorted({turn["speaker"] for turn in raw["turns"]})
    template_path = output / "speaker_map.template.json"
    if not template_path.exists():
        atomic_write_json(template_path, {label: None for label in labels})
    mapping = {}
    if args.speaker_map:
        supplied = read_json(args.speaker_map)
        if not isinstance(supplied, dict):
            parser.error("Speaker map must be a JSON object")
        mapping = {k: v for k, v in supplied.items() if v is not None}
    aligned = align_segments(transcript["segments"], raw["turns"], mapping)
    counts = Counter(segment["speaker_status"] for segment in aligned)
    summary = {
        "total_segments": len(aligned),
        "assigned_segments": counts["assigned"],
        "ambiguous_segments": counts["ambiguous"],
        "no_overlap_segments": counts["no_overlap"],
        "assigned_percent": round(100 * counts["assigned"] / len(aligned), 2) if aligned else 0.0,
    }
    result = {
        "metadata": {
            **metadata,
            "diarization": raw["metadata"],
            "speaker_mapping": mapping,
            "speaker_alignment": summary,
        },
        "segments": aligned,
    }
    atomic_write_json(output / "transcript_speakers.json", result)
    txt_path = output / "transcript_speakers.txt"
    with txt_path.open("w", encoding="utf-8") as file:
        for segment in aligned:
            name = segment["speaker_name"] or segment["speaker"]
            file.write(f"[{timestamp(segment['start'])} - {timestamp(segment['end'])}] "
                       f"{name}: {segment['text']}\n")
    print(f"Detected speaker labels: {', '.join(labels) or 'none'}")
    print(f"Assigned: {summary['assigned_segments']}/{summary['total_segments']} "
          f"({summary['assigned_percent']}%); ambiguous: {summary['ambiguous_segments']}; "
          f"no overlap: {summary['no_overlap_segments']}")
    print(f"Output: {output.resolve()}")


if __name__ == "__main__":
    main()
