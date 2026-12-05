"""Write the API's OpenAPI schema (the contract the frontend types are generated from)."""

import json
import sys
from pathlib import Path

from app.api.main import app

out = Path(sys.argv[1] if len(sys.argv) > 1 else "openapi.json")
out.write_text(json.dumps(app.openapi(), indent=2) + "\n")
print(f"wrote {out} ({len(app.openapi()['paths'])} paths)")
