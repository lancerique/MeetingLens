
import sys
import shutil
from time import perf_counter


def format_duration(seconds):
    """Convert seconds into HH:MM:SS format."""

    if seconds is None:
        return "--:--:--"

    seconds = max(0, int(seconds))

    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


class ProgressMonitor:

    def __init__(
        self,
        total_duration,
        resume_position=0.0,
        saved_segments=0,
        refresh_interval=1.0
    ):

        self.total_duration = max(0.0, total_duration)

        self.resume_position = min(
            max(0.0, resume_position),
            self.total_duration
        )

        self.current_position = self.resume_position
        self.saved_segments = saved_segments

        self.refresh_interval = refresh_interval

        self.start_time = perf_counter()
        self.last_refresh = float("-inf")

        self.finished_at = None
        self.line_open = False
        self.previous_line_length = 0

    def get_metrics(self):
        """Calculate current execution metrics."""

        now = (
            self.finished_at
            if self.finished_at is not None
            else perf_counter()
        )

        elapsed = now - self.start_time

        newly_processed = max(
            0.0,
            self.current_position - self.resume_position
        )

        remaining_audio = max(
            0.0,
            self.total_duration - self.current_position
        )

        completed = self.finished_at is not None

        if completed:
            percentage = 100.0
        elif self.total_duration > 0:
            percentage = min(
                99.9,
                self.current_position
                / self.total_duration * 100
            )
        else:
            percentage = 0.0

        speed = 0.0

        if elapsed > 0 and (elapsed >= 2 or completed):
            speed = newly_processed / elapsed

        if completed:
            eta = 0.0
        elif speed > 0:
            eta = remaining_audio / speed
        else:
            eta = None

        return {
            "percentage": percentage,
            "elapsed_seconds": elapsed,
            "processed_seconds": self.current_position,
            "newly_processed_seconds": newly_processed,
            "remaining_seconds": remaining_audio,
            "speed": speed,
            "eta_seconds": eta,
            "saved_segments": self.saved_segments,
            "completed": completed
        }

    def update(
        self,
        current_position,
        saved_segments,
        force=False
    ):
        """Update progress after a segment is persisted."""

        self.current_position = min(
            self.total_duration,
            max(self.current_position, current_position)
        )

        self.saved_segments = saved_segments

        now = perf_counter()

        if (
            not force
            and now - self.last_refresh
            < self.refresh_interval
        ):
            return

        self.last_refresh = now

        self.render()

    def render(self):
        """Render progress in the terminal."""

        metrics = self.get_metrics()

        percentage = metrics["percentage"]

        bar_length = 20
        filled = int(bar_length * percentage / 100)

        bar = (
            "#" * filled
            + "-" * (bar_length - filled)
        )

        speed = (
            f"{metrics['speed']:.2f}x"
            if metrics["speed"] > 0
            else "--"
        )

        line = (
            f"[{bar}] {percentage:5.1f}% | "
            f"Audio: "
            f"{format_duration(metrics['processed_seconds'])}"
            f"/{format_duration(self.total_duration)} | "
            f"Saved: {metrics['saved_segments']} | "
            f"Elapsed: "
            f"{format_duration(metrics['elapsed_seconds'])} | "
            f"Speed: {speed} | "
            f"ETA: {format_duration(metrics['eta_seconds'])}"
        )

        terminal_width = shutil.get_terminal_size(
            fallback=(120, 24)
        ).columns

        if (
            sys.stdout.isatty()
            and len(line) < terminal_width
        ):

            padded_line = line.ljust(
                self.previous_line_length
            )

            print(
                "\r" + padded_line,
                end="",
                flush=True
            )

            self.previous_line_length = len(line)
            self.line_open = True

        else:

            self.close()
            print(line, flush=True)

    def finish(self):
        """Mark the transcription stage as completed."""

        self.current_position = self.total_duration
        self.finished_at = perf_counter()

        self.render()
        self.close()

    def close(self):
        """Restore normal terminal output."""

        if self.line_open:
            print(flush=True)
            self.line_open = False

        self.previous_line_length = 0
