import os
from pathlib import Path

from dotenv import dotenv_values


def groq_key():
    key = os.getenv("GROQ_API_KEY", "").strip()
    if key:
        return key
    values = dotenv_values(Path(__file__).with_name(".env"), encoding="utf-8-sig")
    return (values.get("GROQ_API_KEY") or "").strip()


if __name__ == "__main__":
    # Let the launcher check availability without printing the secret.
    raise SystemExit(0 if groq_key() else 1)
