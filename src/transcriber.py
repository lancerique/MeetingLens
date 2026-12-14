
from pathlib import Path
from faster_whisper import WhisperModel
from config import (
    MODEL_SIZE,
    DEVICE,
    COMPUTE_TYPE,
    MODEL_DIR,
    LANGUAGE,
    BEAM_SIZE,
    VAD_FILTER,
)


class Transcriber:

    def __init__(self, model_size=MODEL_SIZE):

        self.model_size = model_size

        print(f"Loading Whisper model: {model_size}")

        self.model = WhisperModel(
            model_size,
            device=DEVICE,
            compute_type=COMPUTE_TYPE,
            download_root=str(MODEL_DIR),
            cpu_threads=CPU_THREADS,
            num_workers=NUM_WORKERS
        )

        print("Model loaded successfully.")

    def transcribe(self, audio_path):

        audio_path = Path(audio_path)

        if not audio_path.is_file():
            raise FileNotFoundError(
                f"Audio file not found: {audio_path}"
            )

        print(f"Transcribing: {audio_path.name}")

        segments, info = self.model.transcribe(
            str(audio_path),
            language=LANGUAGE,
            beam_size=BEAM_SIZE,
            vad_filter=VAD_FILTER
        )

        transcript = []

        for segment in segments:

            record = {
                "id": segment.id,
                "start": round(segment.start, 3),
                "end": round(segment.end, 3),
                "text": segment.text.strip(),
                "avg_logprob": segment.avg_logprob
            }

            transcript.append(record)

            print(
                f"[{segment.start:.2f}s - "
                f"{segment.end:.2f}s] "
                f"{segment.text.strip()}",
                flush=True
            )

        return {
            "metadata": {
                "file_name": audio_path.name,
                "model": self.model_size,
                "language": info.language,
                "duration_seconds": info.duration,
                "total_segments": len(transcript)
            },
            "segments": transcript
        }
