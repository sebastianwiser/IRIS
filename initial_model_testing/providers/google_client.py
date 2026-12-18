import base64
import os

MODEL = "gemini-4-carbon"


async def scan(client, image, prompt):
    key = os.getenv("GEMINI_API_KEY")
    if not key or key.startswith("your_"):
        raise ValueError("GEMINI_API_KEY is missing from .env")
    response = await client.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        headers={"x-goog-api-key": key},
        json={"contents": [{"parts": [{"text": prompt}, {"inline_data": {
            "mime_type": "image/jpeg", "data": base64.b64encode(image).decode("ascii")
        }}]}]},
    )
    response.raise_for_status()
    raw = response.json()
    candidates = raw.get("candidates") or []
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    text = "\n".join(part.get("text", "") for part in parts if not part.get("thought"))
    usage = raw.get("usageMetadata") or {}
    return raw, text, {"input": usage.get("promptTokenCount"), "output": usage.get("candidatesTokenCount"),
                       "thinking": usage.get("thoughtsTokenCount")}
