
import argparse

from pathlib import Path
from datetime import datetime
from time import perf_counter

from config import (
    INPUT_DIR,
    OUTPUT_DIR,
    MODEL_SIZE,
    DEVICE,
    COMPUTE_TYPE,
    LANGUAGE,
    BEAM_SIZE,
    VAD_FILTER,
    CPU_THREADS,
    NUM_WORKERS
)

from transcriber import Transcriber
from exporter import export_transcript
from context_manager import ContextManager

from checkpoint_manager import (
    CheckpointManager,
    file_fingerprint
)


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

    parser.add_argument(
        "--context",
        default=None,
        help="Path to meeting context JSON file"
    )

    parser.add_argument(
        "--resume",
        default=None,
        help="Path to an existing checkpoint directory"
    )

    args = parser.parse_args()

    start_time = perf_counter()

    # Locate the audio recording.
    audio_path = Path(args.file)

    if not audio_path.is_file():
        audio_path = INPUT_DIR / args.file

    if not audio_path.is_file():
        parser.error(f"File not found: {audio_path}")

    # Load meeting context.
    context_manager = ContextManager(args.context)

    context = context_manager.get_context()

    # Identify this recording and configuration.
    signature = {
        "checkpoint_version": 1,
        "file_name": audio_path.name,
        "file_hash": file_fingerprint(audio_path),
        "model": args.model,
        "device": DEVICE,
        "compute_type": COMPUTE_TYPE,
        "language": LANGUAGE,
        "beam_size": BEAM_SIZE,
        "vad_filter": VAD_FILTER,
        "cpu_threads": CPU_THREADS,
        "num_workers": NUM_WORKERS,
        "meeting_context": context
    }

    # Select a new or existing run directory.
    if args.resume:

        meeting_output_dir = Path(args.resume)

    else:

        run_id = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        meeting_output_dir = (
            OUTPUT_DIR / audio_path.stem / run_id
        )

    checkpoint = CheckpointManager(
        output_dir=meeting_output_dir,
        signature=signature,
        resume=bool(args.resume)
    )

    print(f"\nCheckpoint directory: {meeting_output_dir}")

    try:

        if checkpoint.is_complete():

            print("Transcription already completed.")
            print("Regenerating export files.")

            result = checkpoint.get_completed_result()

        else:

            transcriber = Transcriber(
                model_size=args.model,
                context_manager=context_manager
            )

            result = transcriber.transcribe(
                audio_path,
                checkpoint
            )

            elapsed = perf_counter() - start_time

            result["metadata"]["processing_seconds"] = (
                round(elapsed, 2)
            )

            result["metadata"]["timing_scope"] = (
                "current execution only"
            )

            result["metadata"]["processed_at"] = (
                datetime.now().astimezone().isoformat()
            )

            result["metadata"]["context_enabled"] = (
                bool(context)
            )

            result["metadata"]["meeting_context"] = (
                context
            )

            checkpoint.mark_complete(result["metadata"])

        # Generate our original output formats.
        export_transcript(
            result,
            meeting_output_dir
        )

        print("\nTranscription completed successfully.")

    except KeyboardInterrupt:

        print("\nTranscription interrupted.")

        print(
            f"Saved segments: "
            f"{len(checkpoint.get_segments())}"
        )

        print(
            f"Checkpoint position: "
            f"{checkpoint.get_resume_position():.2f}s"
        )

        print(
            f"Resume directory: {meeting_output_dir}"
        )

        raise SystemExit(130)


if __name__ == "__main__":
    main()
