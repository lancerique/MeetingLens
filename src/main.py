
import argparse
from pathlib import Path
from datetime import datetime
from time import perf_counter

from config import INPUT_DIR, OUTPUT_DIR, MODEL_SIZE
from transcriber import Transcriber
from exporter import export_transcript


def main():

    parser = argparse.ArgumentParser(
        description="MeetingLens Transcription Engine"
    )

    parser.add_argument(
        "--file",
        required=True,
        help="Audio file name or path"
    )

    parser.add_argument(
        "--model",
        default=MODEL_SIZE,
        choices=[
            "tiny",
            "base",
            "small",
            "medium",
            "large-v3",
            "turbo"
        ]
    )

    args = parser.parse_args()

    audio_path = Path(args.file)

    if not audio_path.is_file():
        audio_path = INPUT_DIR / args.file

    if not audio_path.is_file():
        parser.error(f"File not found: {audio_path}")

    start_time = perf_counter()

    transcriber = Transcriber(
        model_size=args.model
    )

    result = transcriber.transcribe(audio_path)

    elapsed = perf_counter() - start_time

    result["metadata"]["processing_seconds"] = round(
        elapsed, 2
    )

    result["metadata"]["processed_at"] = (
        datetime.now().astimezone().isoformat()
    )

    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    meeting_output_dir = (
        OUTPUT_DIR / audio_path.stem / run_id
    )

    export_transcript(
        result,
        meeting_output_dir
    )

    print("\nTranscription completed.")
    print(f"Processing time: {elapsed / 60:.2f} minutes")


if __name__ == "__main__":
    main()
