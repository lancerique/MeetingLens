
from pathlib import Path
from dataclasses import asdict

from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

from config import MODEL_DIR
from execution_profiles import ExecutionProfile
from progress_monitor import ProgressMonitor


from config import (
    MODEL_SIZE,
    DEVICE,
    COMPUTE_TYPE,
    MODEL_DIR,
    LANGUAGE,
    BEAM_SIZE,
    VAD_FILTER,
    CPU_THREADS,
    NUM_WORKERS
)


class Transcriber:

    
    def __init__(
        self,
        profile: ExecutionProfile,
        context_manager=None
    ):

        self.profile = profile
        self.model_size = profile.model
        self.context_manager = context_manager

        print("\nInitialising Whisper model")
        print(f"Model: {profile.model}")
        print(f"Device: {profile.device}")
        print(f"Compute type: {profile.compute_type}")
        print(f"CPU threads: {profile.cpu_threads}")
        print(f"Beam size: {profile.beam_size}")

        self.model = WhisperModel(
            profile.model,
            device=profile.device,
            compute_type=profile.compute_type,
            download_root=str(MODEL_DIR),
            cpu_threads=profile.cpu_threads,
            num_workers=profile.num_workers
        )

        print("Model loaded successfully.")

    def transcribe(self, audio_path, checkpoint):

        audio_path = Path(audio_path)

        if not audio_path.is_file():
            raise FileNotFoundError(
                f"Audio file not found: {audio_path}"
            )

        # Decode the recording into a 16 kHz waveform.
        sample_rate = 16000

        print(f"Decoding audio: {audio_path.name}")

        audio = decode_audio(
            str(audio_path),
            sampling_rate=sample_rate
        )

        total_duration = len(audio) / sample_rate

        # Recover the last successfully saved position.
        resume_position = checkpoint.get_resume_position()

        start_sample = min(
            round(resume_position * sample_rate),
            len(audio)
        )

        # Convert the sample offset back to seconds.
        offset = start_sample / sample_rate

        remaining_audio = audio[start_sample:]

        if offset > 0:

            print(
                f"Resuming from {offset:.2f} seconds."
            )

            print(
                f"Recovered "
                f"{len(checkpoint.get_segments())} segments."
            )

        initial_prompt = None
        hotwords = None

        if self.context_manager:

            initial_prompt = (
                self.context_manager.build_prompt()
            )

            hotwords = (
                self.context_manager.build_hotwords()
            )

            if initial_prompt:
                print("Context-aware transcription enabled.")

        # Only process the remaining audio.
        
        # Initialise the progress monitor.
        saved_segments = len(checkpoint.get_segments())

        progress = ProgressMonitor(
            total_duration=total_duration,
            resume_position=offset,
            saved_segments=saved_segments,
            refresh_interval=1.0
        )

        try:

            print("Transcription started.")

            progress.update(
                offset,
                saved_segments,
                force=True
            )

            # Only process the remaining audio.
            if len(remaining_audio) > 0:

                segments, info = self.model.transcribe(
                    remaining_audio,
                    language=self.profile.language,
                    beam_size=self.profile.beam_size,
                    vad_filter=self.profile.vad_filter,
                    initial_prompt=initial_prompt,
                    hotwords=hotwords
                )
                
                for segment in segments:

                    record = {
                        "start": round(
                            segment.start + offset, 3
                        ),
                        "end": round(
                            segment.end + offset, 3
                        ),
                        "text": segment.text.strip(),
                        "avg_logprob": segment.avg_logprob
                    }

                    # Persist the segment first.
                    checkpoint.append_segment(record)

                    saved_segments += 1

                    # Report successfully persisted progress.
                    progress.update(
                        current_position=record["end"],
                        saved_segments=saved_segments
                    )

            progress.finish()

        finally:

            # Ensure a clean terminal after an interruption.
            progress.close()

        final_metrics = progress.get_metrics()

        transcript = checkpoint.get_segments()

        return {
            "metadata": {
                "file_name": audio_path.name,

                # Effective execution configuration
                **asdict(self.profile),

                "duration_seconds": total_duration,
                "total_segments": len(transcript),
                "resumed_from_seconds": offset,

                "transcription_stage_seconds": round(
                    final_metrics["elapsed_seconds"], 2
                ),

                "audio_processed_this_run_seconds": round(
                    final_metrics["newly_processed_seconds"], 2
                ),

                "processing_speed_x": round(
                    final_metrics["speed"], 3
                )
            },
            "segments": transcript
        }

