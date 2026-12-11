"""Inspect one fictional topic sample with the configured local language model."""
import json
from backend import context_mentions, knowledge

text = "The Platform department uses Redis for the Atlas project. Asha performed the staging cache recovery. The team decided to document the recovery steps."
result = knowledge.model_extract(text)
valid, invalid = [], []
for mention in result.mentions or []:
    try:
        valid.append(context_mentions.validate(mention, text))
    except ValueError as exc:
        invalid.append(str(exc))
print(json.dumps({"claims": list(result), "mentions": valid, "invalid_mentions": invalid, "mentions_array_present": result.mentions is not None}, indent=2))
