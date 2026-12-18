"""Send one JPEG and prompt to the fridge's vision model."""
from iris.llm import image_input

from backend import config
from backend.adapters.openai import respond


async def analyze_image(image: bytes, prompt: str) -> tuple[str, dict]:
    """Return the model's text and reported token usage for one JPEG image."""
    return await respond(model=config.MODEL, timeout=180, input_data=image_input(prompt, image))
