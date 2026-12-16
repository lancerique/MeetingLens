"""Local, CPU-only speaker diarization using Sherpa-ONNX."""
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from config import MODEL_DIR

MODEL_ROOT = MODEL_DIR / "diarization"
SEGMENTATION_MODEL = (
    MODEL_ROOT / "sherpa-onnx-pyannote-segmentation-3-0" / "model.onnx"
)
EMBEDDING_MODEL = (
    MODEL_ROOT / "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
)


class SpeakerDiarizer:
    def __init__(self, num_speakers=None, threads=4, threshold=0.5):
        if num_speakers is not None and num_speakers < 1:
            raise ValueError("num_speakers must be positive")
        if threads < 1:
            raise ValueError("threads must be positive")
        if not 0 < threshold <= 1:
            raise ValueError("threshold must be in (0, 1]")
        self.num_speakers = num_speakers
        self.threads = threads
        self.threshold = threshold

    def diarize(self, audio_path):
        # Lazy imports allow alignment-only commands without loading the model.
        import sherpa_onnx as so
        from faster_whisper.audio import decode_audio

        for path in (SEGMENTATION_MODEL, EMBEDDING_MODEL):
            if not path.is_file():
                raise FileNotFoundError(f"Missing diarization model: {path}")

        started = perf_counter()
        config = so.OfflineSpeakerDiarizationConfig(
            segmentation=so.OfflineSpeakerSegmentationModelConfig(
                pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(
                    model=str(SEGMENTATION_MODEL)
                ),
                num_threads=self.threads,
                provider="cpu",
            ),
            embedding=so.SpeakerEmbeddingExtractorConfig(
                model=str(EMBEDDING_MODEL),
                num_threads=self.threads,
                provider="cpu",
            ),
            clustering=so.FastClusteringConfig(
                num_clusters=self.num_speakers if self.num_speakers else -1,
                threshold=self.threshold,
            ),
            min_duration_on=0.3,
            min_duration_off=0.5,
        )
        if not config.validate():
            raise RuntimeError("Invalid Sherpa-ONNX model configuration")
        engine = so.OfflineSpeakerDiarization(config)
        sample_rate = engine.sample_rate
        print("Decoding original recording for diarization...", flush=True)
        audio = decode_audio(str(audio_path), sampling_rate=sample_rate)
        if not len(audio):
            raise ValueError("Recording contains no decoded audio samples")
        duration = len(audio) / sample_rate
        last_report = -5

        def report(processed, total):
            nonlocal last_report
            if total > 0:
                percentage = int(100 * processed / total)
                if percentage >= last_report + 5:
                    print(f"Diarization chunks: {percentage}%", flush=True)
                    last_report = percentage
            return 0

        print("Detecting and clustering speakers...", flush=True)
        result = engine.process(audio, callback=report).sort_by_start_time()
        turns = []
        for turn in result:
            start = max(0.0, float(turn.start))
            end = min(duration, float(turn.end))
            if end > start:
                turns.append({
                    "start": start,
                    "end": end,
                    "speaker": f"SPEAKER_{int(turn.speaker):02d}",
                })
        return {
            "metadata": {
                "backend": "sherpa-onnx",
                "backend_version": version("sherpa-onnx"),
                "device": "cpu",
                "segmentation_model": str(SEGMENTATION_MODEL.relative_to(MODEL_ROOT)),
                "embedding_model": EMBEDDING_MODEL.name,
                "sample_rate": sample_rate,
                "duration_seconds": duration,
                "requested_speakers": self.num_speakers,
                "detected_speakers": len({t["speaker"] for t in turns}),
                "threads": self.threads,
                "clustering_threshold": self.threshold,
                "processing_seconds": round(perf_counter() - started, 3),
            },
            "turns": turns,
        }
