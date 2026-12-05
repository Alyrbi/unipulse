"""Export the OpenAPI document to ``docs/openapi.json``.

Usage (from ``backend/``)::

    uv run python scripts/export_openapi.py

Run it after changing any endpoint or schema. ``tests/test_openapi.py`` fails
when the committed file no longer matches the code.
"""

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
OUTPUT = BACKEND_DIR.parent / "docs" / "openapi.json"


def render() -> str:
    """The OpenAPI document as stable, pretty-printed JSON."""
    sys.path.insert(0, str(BACKEND_DIR))
    from app.main import app  # imported here so sys.path is set first

    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    """Write the document and report where it went."""
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render(), encoding="utf-8")
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
