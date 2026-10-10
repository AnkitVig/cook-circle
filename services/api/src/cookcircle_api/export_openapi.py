"""Print the OpenAPI schema to stdout; `make generate-client` builds the TS client from it."""

import json
import sys

from cookcircle_api.main import app

json.dump(app.openapi(), sys.stdout, indent=2, sort_keys=True)
sys.stdout.write("\n")
