import json

from app.agents.schema import Classification
from app.main import app

schema = app.openapi()
classifier = Classification.model_json_schema(
    ref_template="#/components/schemas/{model}"
)
schema["components"]["schemas"].update(classifier.pop("$defs"))
schema["components"]["schemas"]["Classification"] = classifier
print(json.dumps(schema, indent=2))
