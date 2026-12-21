"""Write the HTTP schema or reject drift without updating tracked files."""

import argparse
import json
from pathlib import Path

from backend.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    schema = create_app().openapi()
    data = json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    path = Path("contracts/openapi.json")
    if args.check:
        if path.read_text(encoding="utf8") != data:
            raise SystemExit("OpenAPI changed")
    else:
        path.write_text(data, encoding="utf8", newline="\n")
    print(len(schema["paths"]), "paths")


if __name__ == "__main__":
    main()
