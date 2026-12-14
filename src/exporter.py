
import json
from pathlib import Path


def format_timestamp(seconds, srt=False):

    milliseconds = round(seconds * 1000)

    hours, remaining = divmod(milliseconds, 3600000)
    minutes, remaining = divmod(remaining, 60000)
    secs, millis = divmod(remaining, 1000)

    separator = "," if srt else "."

    return (
        f"{hours:02d}:{minutes:02d}:{secs:02d}"
        f"{separator}{millis:03d}"
    )


def export_transcript(result, output_dir):

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    segments = result["segments"]

    # 1. Export structured JSON
    with open(
        output_dir / "transcript.json",
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(
            result,
            file,
            indent=4,
            ensure_ascii=False
        )

    # 2. Export human-readable text
    with open(
        output_dir / "transcript.txt",
        "w",
        encoding="utf-8"
    ) as file:

        for segment in segments:

            start = format_timestamp(segment["start"])
            end = format_timestamp(segment["end"])

            file.write(
                f"[{start} - {end}] "
                f"{segment['text']}\n"
            )

    # 3. Export SRT subtitles
    with open(
        output_dir / "transcript.srt",
        "w",
        encoding="utf-8"
    ) as file:

        for index, segment in enumerate(segments, 1):

            start = format_timestamp(
                segment["start"], srt=True
            )

            end = format_timestamp(
                segment["end"], srt=True
            )

            file.write(
                f"{index}\n"
                f"{start} --> {end}\n"
                f"{segment['text']}\n\n"
            )

    # 4. Export metadata
    with open(
        output_dir / "metadata.json",
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(result["metadata"], file, indent=4)

    print(f"Files exported to: {output_dir}")
