import base64
import os

MODEL = "claude-opus-5-5"


async def scan(client, image, prompt):
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key or key.startswith("your_"):
        raise ValueError("ANTHROPIC_API_KEY is missing from .env")
    response = await client.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
        json={"model": MODEL, "max_tokens": 8192, "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(image).decode("ascii")}},
            {"type": "text", "text": prompt},
        ]}]},
    )
    response.raise_for_status()
    raw = response.json()
    text = "\n".join(part.get("text", "") for part in raw.get("content", []) if part.get("type") == "text")
    usage = raw.get("usage") or {}
    return raw, text, {"input": usage.get("input_tokens"), "output": usage.get("output_tokens")}
