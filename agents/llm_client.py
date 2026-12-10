import os
from typing import Type, TypeVar
from openai import OpenAI
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


def get_llm_client() -> tuple[OpenAI, str]:
    """
    Defaults to local Ollama (qwen2.5:7b).
    Set LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL to switch to Groq or OpenRouter.
    """
    base_url = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
    api_key = os.getenv("LLM_API_KEY", "ollama")
    model = os.getenv("LLM_MODEL", "qwen2.5:7b")
    return OpenAI(base_url=base_url, api_key=api_key), model


def call_structured_llm(system_prompt: str, user_payload: str, schema: Type[T]) -> T:
    """Invokes the configured LLM and enforces strict Pydantic schema parsing."""
    client, model = get_llm_client()
    try:
        completion = client.beta.chat.completions.parse(
            model=model,
            temperature=0.1,
            max_tokens=1536,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_payload},
            ],
            response_format=schema,
        )
        parsed = completion.choices[0].message.parsed if completion.choices else None
    except (AttributeError, LookupError, TypeError) as error:
        raise ValueError(f"LLM returned a malformed response for {schema.__name__}") from error
    if parsed is None:
        raise ValueError(f"LLM failed to return structured output for {schema.__name__}")
    return parsed
