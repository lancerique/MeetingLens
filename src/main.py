
import argparse

from pathlib import Path
from datetime import datetime
from time import perf_counter
from dataclasses import asdict

from config import INPUT_DIR, OUTPUT_DIR

from transcriber import Transcriber
from exporter import export_transcript
from context_manager import ContextManager

from execution_profiles import (
    PROFILES,
    SUPPORTED_MODELS,
    resolve_profile
)

from checkpoint_manager import (
    CheckpointManager,
    file_fingerprint
)


def main():

    # --------------------------------------------------
    # 1. Configure command-line arguments
    # --------------------------------------------------

    parser = argparse.ArgumentParser(
        description="MeetingLens Transcription Engine"
    )

    parser.add_argument(
        "--file",
        required=True,
        help="Audio file name or path"
    )

    parser.add_argument(
        "--profile",
        default="balanced",
        choices=list(PROFILES.keys()),
        help="Transcription execution profile"
    )

    parser.add_argument(
        "--model",
        default=None,
        choices=SUPPORTED_MODELS,
        help="Override the selected profile's Whisper model"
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

    # --------------------------------------------------
    # 2. Resolve execution profile
    # --------------------------------------------------

    profile = resolve_profile(
        profile_name=args.profile,
        model_override=args.model
    )

    print("\n" + "=" * 60)
    print("MeetingLens - AI Meeting Intelligence Engine")
    print("=" * 60)

    print(f"Execution profile: {args.profile}")
    print(f"Model: {profile.model}")
    print(f"Device: {profile.device}")
    print(f"Compute type: {profile.compute_type}")
    print(f"CPU threads: {profile.cpu_threads}")
    print(f"Beam size: {profile.beam_size}")

    if args.model:
        print(f"Model override: {args.model}")

    # --------------------------------------------------
    # 3. Locate the audio recording
    # --------------------------------------------------

    audio_path = Path(args.file)

    if not audio_path.is_file():
        audio_path = INPUT_DIR / args.file

    if not audio_path.is_file():
        parser.error(f"File not found: {audio_path}")

    print(f"\nInput file: {audio_path.name}")

    # --------------------------------------------------
    # 4. Load meeting context
    # --------------------------------------------------

    context_manager = ContextManager(args.context)

    context = context_manager.get_context()

    if context:
        print("Meeting context: Enabled")
    else:
        print("Meeting context: Disabled")

    # --------------------------------------------------
    # 5. Generate checkpoint signature
    # --------------------------------------------------

    signature = {
        "checkpoint_version": 1,
        "file_name": audio_path.name,
        "file_hash": file_fingerprint(audio_path),

        # Effective execution configuration
        **asdict(profile),

        "meeting_context": context
    }

    # --------------------------------------------------
    # 6. Select output or recovery directory
    # --------------------------------------------------

    if args.resume:

        meeting_output_dir = Path(args.resume)

        print("Execution mode: Resume")

    else:

        run_id = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        meeting_output_dir = (
            OUTPUT_DIR / audio_path.stem / run_id
        )

        print("Execution mode: New transcription")

    # --------------------------------------------------
    # 7. Initialise checkpoint manager
    # --------------------------------------------------

    checkpoint = CheckpointManager(
        output_dir=meeting_output_dir,
        signature=signature,
        resume=bool(args.resume)
    )

    print(f"\nCheckpoint directory: {meeting_output_dir}")

    # --------------------------------------------------
    # 8. Execute or resume transcription
    # --------------------------------------------------

    try:

        if checkpoint.is_complete():

            print("\nTranscription already completed.")
            print("Regenerating export files.")

            result = checkpoint.get_completed_result()

        else:

            # Initialise Whisper using resolved profile
            transcriber = Transcriber(
                profile=profile,
                context_manager=context_manager
            )

            # Execute transcription with checkpointing
            # and real-time progress monitoring
            result = transcriber.transcribe(
                audio_path,
                checkpoint
            )

            # Calculate processing time
            elapsed = perf_counter() - start_time

            # ------------------------------------------
            # 9. Enrich execution metadata
            # ------------------------------------------

            result["metadata"]["execution_profile"] = (
                args.profile
            )

            result["metadata"]["model_override"] = (
                args.model
            )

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

            # Mark inference as successfully completed
            checkpoint.mark_complete(
                result["metadata"]
            )

        # ----------------------------------------------
        # 10. Generate final output files
        # ----------------------------------------------

        export_transcript(
            result,
            meeting_output_dir
        )

        # ----------------------------------------------
        # 11. Display execution summary
        # ----------------------------------------------

        metadata = result["metadata"]

        print("\n" + "=" * 60)
        print("TRANSCRIPTION COMPLETED SUCCESSFULLY")
        print("=" * 60)

        print(
            f"Model: "
            f"{metadata.get('model', 'Unknown')}"
        )

        print(
            f"Execution profile: "
            f"{metadata.get('execution_profile') or 'Not recorded'}"
        )

        print(
            f"Audio duration: "
            f"{metadata.get('duration_seconds', 0) / 60:.2f}"
            f" minutes"
        )

        print(
            f"Total segments: "
            f"{metadata.get('total_segments', 0)}"
        )

        print(
            f"Processing time: "
            f"{metadata.get('processing_seconds', 0) / 60:.2f}"
            f" minutes"
        )

        if "processing_speed_x" in metadata:

            print(
                f"Processing speed: "
                f"{metadata['processing_speed_x']:.2f}x"
            )

        print(f"Output directory: {meeting_output_dir}")

        print("=" * 60)

    # --------------------------------------------------
    # 12. Handle manual interruption
    # --------------------------------------------------

    except KeyboardInterrupt:

        print("\n")
        print("=" * 60)
        print("TRANSCRIPTION INTERRUPTED")
        print("=" * 60)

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

        print("\nSaved transcript segments are preserved.")
        print("Use --resume to continue the transcription.")

        print("=" * 60)

        raise SystemExit(130)


if __name__ == "__main__":
    main()
