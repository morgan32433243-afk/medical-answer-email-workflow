#!/usr/bin/env python3
"""Project-local Hermes tool wrapper; no Hermes installation/config is changed."""
from medmail.cli import main

if __name__ == "__main__":
    # Hermes can execute this wrapper after it writes its answer payload to a JSON file.
    # Example: python3 hermes_adapter.py --data-dir /safe/path ingest payload.json
    raise SystemExit(main())
