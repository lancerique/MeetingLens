
from dataclasses import dataclass, replace

from config import (
    MODEL_SIZE,
    DEVICE,
    COMPUTE_TYPE,
    LANGUAGE,
    BEAM_SIZE,
    VAD_FILTER,
    CPU_THREADS,
    NUM_WORKERS
)


@dataclass(frozen=True)
class ExecutionProfile:

    model: str
    device: str
    compute_type: str
    language: str
    beam_size: int
    vad_filter: bool
    cpu_threads: int
    num_workers: int


# Default configuration
BALANCED_PROFILE = ExecutionProfile(
    model=MODEL_SIZE,
    device=DEVICE,
    compute_type=COMPUTE_TYPE,
    language=LANGUAGE,
    beam_size=BEAM_SIZE,
    vad_filter=VAD_FILTER,
    cpu_threads=CPU_THREADS,
    num_workers=NUM_WORKERS
)


# Available execution profiles
PROFILES = {

    "fast": replace(
        BALANCED_PROFILE,
        model="small",
        beam_size=1
    ),

    "balanced": BALANCED_PROFILE,

    "high-accuracy": replace(
        BALANCED_PROFILE,
        model="large-v3",
        beam_size=5
    )
}


SUPPORTED_MODELS = (
    "tiny",
    "base",
    "small",
    "medium",
    "large-v3",
    "turbo"
)


def resolve_profile(
    profile_name="balanced",
    model_override=None
):

    if profile_name not in PROFILES:
        raise ValueError(
            f"Unknown execution profile: {profile_name}"
        )

    profile = PROFILES[profile_name]

    if model_override:

        if model_override not in SUPPORTED_MODELS:
            raise ValueError(
                f"Unsupported model: {model_override}"
            )

        profile = replace(
            profile,
            model=model_override
        )

    return profile
