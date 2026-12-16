
from pathlib import Path

# Project directories
BASE_DIR = Path(__file__).resolve().parent.parent

INPUT_DIR = BASE_DIR / "data" / "input"
OUTPUT_DIR = BASE_DIR / "data" / "output"
MODEL_DIR = BASE_DIR / "models"

# Default model configuration
MODEL_SIZE = "medium"
DEVICE = "cpu"
COMPUTE_TYPE = "int8"

# CPU configuration
CPU_THREADS = 8
NUM_WORKERS = 1

# Transcription configuration
LANGUAGE = "en"
BEAM_SIZE = 5
VAD_FILTER = True
