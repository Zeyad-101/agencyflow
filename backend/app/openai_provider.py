"""Only ai.infer should call this adapter, after reserving spend."""
import json
import os

from .connected import configured, request
from .providers import ProviderError


def complete(*, model, instructions, evidence, schema, max_input_tokens, max_output_tokens):
    if any(os.getenv(k + "_MODE") != "connected" for k in ("AGENCYFLOW", "OPENAI")):
        raise RuntimeError("Connected inference disabled")
    body = dict(model=model, instructions=instructions, input=evidence, store=False,
                max_output_tokens=min(300, max_output_tokens),
                text={"format": dict(type="json_schema", name="result", strict=True, schema=schema)})
    # Allow overhead for message framing and schema serialization.
    if len(evidence) > 4000 or len(json.dumps(body, ensure_ascii=False).encode()) + 1024 > max_input_tokens:
        raise ValueError
    try:
        response = request("POST", "https://api.openai.com/v1/responses", json=body,
                           headers={"Authorization": "Bearer " + configured("OPENAI_API_KEY")})
        message, = [m for m in response["output"] if m["type"] == "message"]
        content, = message["content"]
        if response["status"] != "completed" or content["type"] != "output_text":
            raise ValueError
        usage = response["usage"]
        return json.loads(content["text"]), usage["input_tokens"], usage["output_tokens"]
    except (ProviderError, KeyError, TypeError, ValueError):
        raise RuntimeError("Structured inference failed") from None
