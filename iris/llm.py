"""Shared OpenAI Responses API calls and JSON parsing. Applications supply the model, prompt and key."""
import base64
import json
import re

import httpx

API_URL = "https://api.openai.com/v1/responses"
# Accept a single Markdown code block around JSON; models sometimes add one.
FENCED_JSON = re.compile(r"\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*", re.DOTALL | re.IGNORECASE)


async def post(path, payload, timeout, *, key):
    """Send one request. The key comes from the server and never reaches the browser."""
    if not key or key.startswith("your_"):
        raise ValueError("OPENAI_API_KEY is not configured")
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(API_URL + path, headers={"Authorization": f"Bearer {key}"}, json=payload)
        response.raise_for_status()
        return response.json()


async def respond(*, model, input_data, timeout, send, **options):
    """Return the response text and provider-reported usage.

    `send(path, payload, timeout)` makes the request. Applications pass a
    function that adds their key, which also lets tests replace it.
    """
    payload = {"model": model, "input": input_data, "store": False, **options}
    result = await send("", payload, timeout)
    if result.get("status") in ("failed", "incomplete"):
        raise ValueError("Incomplete model response")
    text = "\n".join(part.get("text", "") for output in result.get("output", [])
                     for part in output.get("content", []) if part.get("type") == "output_text")
    return text.strip(), result.get("usage") or {}


def image_input(prompt, jpeg):
    """One user message containing a prompt and a JPEG image."""
    encoded = base64.b64encode(jpeg).decode("ascii")
    return [{"role": "user", "content": [
        {"type": "input_text", "text": prompt},
        {"type": "input_image", "image_url": f"data:image/jpeg;base64,{encoded}"},
    ]}]


def parse_json(text):
    """Parse a JSON response, unwrapping one Markdown code block. Raises ValueError."""
    fenced = FENCED_JSON.fullmatch(text or "")
    return json.loads(fenced.group(1) if fenced else text)
