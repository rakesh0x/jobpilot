"""Write the OpenAPI schema the web client's types are generated from: python -m app.openapi <path>"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def render() -> str:
    from app.main import app

    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(render())
