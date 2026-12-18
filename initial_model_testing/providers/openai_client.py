import base64
import os

MODEL = "gpt-6.3-astra"


async def scan(client, image, prompt):
    key = os.getenv("OPENAI_API_KEY")
    if not key or key.startswith("your_"):
        raise ValueError("OPENAI_API_KEY is missing from .env")
    encoded = base64.b64encode(image).decode("ascii")
    response = await client.post(
        "https://api.openai.com/v1/responses",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": MODEL, "store": False, "input": [{"role": "user", "content": [
            {"type": "input_text", "text": prompt},
            {"type": "input_image", "image_url": f"data:image/jpeg;base64,{encoded}"},
        ]}]},
    )
    response.raise_for_status()
    raw = response.json()
    text = "\n".join(part.get("text", "") for output in raw.get("output", [])
                     for part in output.get("content", []) if part.get("type") == "output_text")
    usage = raw.get("usage") or {}
    return raw, text, {"input": usage.get("input_tokens"), "output": usage.get("output_tokens")}
