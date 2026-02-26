from __future__ import annotations

import argparse
import json
import os
import requests


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest local PDF files")
    parser.add_argument("--api", default="http://localhost:8000/v1/ingest/local")
    parser.add_argument("--provider", default="openai")
    parser.add_argument("paths", nargs="+")
    args = parser.parse_args()

    payload = {"paths": args.paths, "provider": args.provider}
    response = requests.post(args.api, json=payload, timeout=120)
    response.raise_for_status()
    print(json.dumps(response.json(), indent=2))


if __name__ == "__main__":
    main()
