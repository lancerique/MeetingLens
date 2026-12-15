
import hashlib
import json
import os
from pathlib import Path


def file_fingerprint(file_path):
    """Generate a unique fingerprint for the recording."""

    digest = hashlib.sha256()

    with open(file_path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def atomic_write_json(path, data):
    """Write JSON without exposing an incomplete file."""

    path = Path(path)
    temp_path = path.with_suffix(".tmp")

    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)
        file.flush()
        os.fsync(file.fileno())

    os.replace(temp_path, path)


class CheckpointManager:

    def __init__(self, output_dir, signature, resume=False):

        self.output_dir = Path(output_dir)

        self.manifest_path = self.output_dir / "run.json"
        self.segments_path = self.output_dir / "segments.jsonl"
        self.complete_path = self.output_dir / "complete.json"

        if resume:

            if not self.manifest_path.is_file():
                raise FileNotFoundError(
                    "No valid checkpoint found in the directory."
                )

            with open(
                self.manifest_path, "r", encoding="utf-8"
            ) as file:
                saved_signature = json.load(file)

            if saved_signature != signature:
                raise ValueError(
                    "Checkpoint configuration mismatch. "
                    "Use the original recording, model and context."
                )

        else:

            self.output_dir.mkdir(
                parents=True, exist_ok=False
            )

            atomic_write_json(
                self.manifest_path, signature
            )

        self.segments_path.touch(exist_ok=True)

        self.segments = self.load_segments()

    def load_segments(self):

        raw = self.segments_path.read_bytes()

        # Discard an incomplete final line after a crash.
        if raw and not raw.endswith(b"\n"):

            valid_length = raw.rfind(b"\n") + 1

            with open(self.segments_path, "r+b") as file:
                file.truncate(valid_length)
                file.flush()
                os.fsync(file.fileno())

            raw = raw[:valid_length]

        segments = []

        for line in raw.splitlines():

            segment = json.loads(line)

            expected_id = len(segments) + 1

            if segment["id"] != expected_id:
                raise ValueError(
                    "Invalid checkpoint segment sequence."
                )

            segments.append(segment)

        return segments

    def append_segment(self, segment):

        segment = dict(segment)
        segment["id"] = len(self.segments) + 1

        line = (
            json.dumps(segment, ensure_ascii=False) + "\n"
        ).encode("utf-8")

        with open(self.segments_path, "ab") as file:

            file.write(line)
            file.flush()
            os.fsync(file.fileno())

        self.segments.append(segment)

    def get_resume_position(self):

        return max(
            (segment["end"] for segment in self.segments),
            default=0.0
        )

    def get_segments(self):

        return self.segments.copy()

    def is_complete(self):

        return self.complete_path.is_file()

    def mark_complete(self, metadata):

        atomic_write_json(self.complete_path, metadata)

    def get_completed_result(self):

        with open(
            self.complete_path, "r", encoding="utf-8"
        ) as file:
            metadata = json.load(file)

        if metadata["total_segments"] != len(self.segments):
            raise ValueError("Completed checkpoint is inconsistent.")

        return {
            "metadata": metadata,
            "segments": self.get_segments()
        }
