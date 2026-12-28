"""Checks that your Gemini key and both models work. Run this first.

Run with:  python test_setup.py
"""

import logging

from google.genai import errors

from agent import NETWORK_ERRORS, explain_error, make_client, quiet_library_logs
from config import load_settings


def main() -> None:
    settings = load_settings()
    logging.basicConfig(level=settings.log_level)
    quiet_library_logs()
    client = make_client(settings)

    failed = False
    for label, model in (("Main", settings.model), ("Backup", settings.backup_model)):
        if not model:
            continue
        try:
            client.models.generate_content(
                model=model,
                contents="Reply with one short sentence confirming the connection works.",
            )
        except (errors.APIError, *NETWORK_ERRORS) as error:
            failed = True
            print(f"FAILED: {label} model {model}: {explain_error(error)}")
            print(f"  Details: {error}")
        else:
            print(f"SUCCESS: {label} model {model} works.")

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
