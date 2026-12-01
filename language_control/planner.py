"""Ollama-compatible plan generation. No hardware imports. Python 3.6+."""
import base64
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request

from validator import validate

HERE = os.path.dirname(os.path.abspath(__file__))


class PlanFailure(Exception):
    def __init__(self, message, attempts):
        super().__init__(message)
        self.attempts = attempts


class OllamaClient:
    def __init__(self, url="http://127.0.0.1:11434", model="gemma3:4b", timeout=30):
        parsed = urllib.parse.urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or
                parsed.username or parsed.password or parsed.query or parsed.fragment or
                parsed.path not in ("", "/")):
            raise ValueError("Use an Ollama base URL such as http://127.0.0.1:11434")
        if not isinstance(model, str) or not model.strip():
            raise ValueError("Model name is required")
        if not isinstance(timeout, (int,float)) or not math.isfinite(timeout) or not 0 < timeout <= 120:
            raise ValueError("timeout must be 1..120 seconds")
        self.endpoint, self.model, self.timeout = url.rstrip("/")+"/api/chat", model, timeout

    def complete(self, system, user, schema, image=None):
        message = dict(role="user", content=user)
        if image:
            with open(image, "rb") as source:
                image_bytes = source.read(8*1024*1024+1)
            if not image_bytes or len(image_bytes) > 8*1024*1024:
                raise ValueError("Image must be nonempty and at most 8 MiB")
            message["images"] = [base64.b64encode(image_bytes).decode("ascii")]
        body = dict(model=self.model, messages=[dict(role="system", content=system),message],
                    stream=False, format=schema,
                    options=dict(temperature=0, num_ctx=4096, num_predict=512))
        request = urllib.request.Request(self.endpoint,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            raw = response.read(1024*1024+1)
        if len(raw) > 1024*1024:
            raise ValueError("Model response too large")
        envelope = json.loads(raw.decode("utf-8"))
        if not isinstance(envelope, dict) or envelope.get("done") is not True:
            raise ValueError("Incomplete model response")
        content = envelope.get("message", {}).get("content")
        if not isinstance(content, str) or len(content) > 65536:
            raise ValueError("Missing/invalid model message")
        return content


class FixtureClient:
    """Hand-written response replay for tests; never presented as model inference."""
    def __init__(self, response):
        self.response = response

    def complete(self, system, user, schema, image=None):
        return json.dumps(self.response, ensure_ascii=False)


def make_plan(command, scene, client, image=None):
    if not isinstance(command, str) or not command.strip() or len(command) > 4000:
        raise ValueError("Enter a command of 1..4000 characters")
    with open(os.path.join(HERE, "system_prompt.txt"), encoding="utf-8") as source:
        system = source.read()
    with open(os.path.join(HERE, "plan_schema.json"), encoding="utf-8") as source:
        schema = json.load(source)
    system += "\nJSON schema:\n"+json.dumps(schema, ensure_ascii=False)
    payload = dict(scene=scene, command=command)
    attempts = []
    for index in range(2):
        user = json.dumps(payload, ensure_ascii=False)
        try:
            text = client.complete(system, user, schema, image=image)
        except (OSError, urllib.error.URLError, ValueError, TypeError, AttributeError) as error:
            attempts.append(dict(errors=[type(error).__name__+": "+str(error)]))
            raise PlanFailure("Model connection/response failed; no motion", attempts)
        try:
            plan = json.loads(text)
            errors = validate(plan, scene)
        except (ValueError, TypeError) as error:
            plan, errors = None, ["Invalid JSON: "+str(error)]
        attempts.append(dict(response=text, errors=errors))
        if not errors:
            return plan, attempts
        # Exactly one repair attempt, always checked again against the SAME scene.
        payload["previous_response"] = text
        payload["validation_errors"] = errors
    raise PlanFailure("Plan rejected after one repair; no motion", attempts)
