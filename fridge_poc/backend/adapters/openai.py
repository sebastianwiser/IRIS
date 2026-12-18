"""Fridge settings for the shared IRIS OpenAI calls. The key is read on the server at call time."""
from iris import llm

from backend import config


async def _post(path, payload, timeout):
    return await llm.post(path, payload, timeout, key=config.openai_api_key())


async def count_tokens(model, messages):
    result = await _post("/input_tokens", {"model": model, "input": messages}, 20)
    return result["input_tokens"]


async def respond(*, model: str, input_data, timeout: int, **options) -> tuple[str, dict]:
    # Look _post up on each call so tests can replace it.
    return await llm.respond(model=model, input_data=input_data, timeout=timeout,
                             send=lambda *args: _post(*args), **options)
