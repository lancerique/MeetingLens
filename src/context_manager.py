
import json
from pathlib import Path


class ContextManager:

    def __init__(self, context_path=None):

        self.context = {}

        if context_path:
            self.load_context(context_path)

    def load_context(self, context_path):

        context_path = Path(context_path)

        if not context_path.is_file():
            raise FileNotFoundError(
                f"Context file not found: {context_path}"
            )

        with open(context_path, "r", encoding="utf-8") as file:
            context = json.load(file)

        if not isinstance(context, dict):
            raise ValueError("Meeting context must be a JSON object")

        for key in ("participants", "organisations", "vocabulary"):
            values = context.get(key, [])

            if not isinstance(values, list) or not all(
                isinstance(value, str) for value in values
            ):
                raise ValueError(f"{key} must be a list of strings")

        self.context = context

        print("Meeting context loaded successfully.")

    def get_context(self):

        return self.context

    def build_prompt(self):

        if not self.context:
            return None

        title = self.context.get("meeting_title", "Meeting")
        industry = self.context.get("industry", "")
        organisations = ", ".join(
            self.context.get("organisations", [])
        )

        return (
            f"{title}. "
            f"Business discussion in {industry}. "
            f"Organisations: {organisations}."
        )

    def build_hotwords(self):

        terms = (
            self.context.get("participants", [])
            + self.context.get("organisations", [])
            + self.context.get("vocabulary", [])
        )

        # Remove duplicates while preserving order
        terms = list(dict.fromkeys(terms))

        return ", ".join(terms) if terms else None
