"""Optional async LLM client supporting Groq, OpenAI, and Gemini via environment variables."""

from __future__ import annotations

import httpx
from src.config import Settings, get_settings


class LLMClient:
    """Lightweight async LLM helper. Falls back gracefully when unconfigured or offline."""

    DEFAULT_MODELS = {
        "groq": "llama-3.3-70b-versatile",
        "openai": "gpt-4o-mini",
        "gemini": "gemini-2.0-flash",
    }

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def enabled(self) -> bool:
        return (
            self.settings.llm_provider.lower() in {"groq", "openai", "gemini"}
            and bool(self.settings.llm_api_key.strip())
        )

    async def generate(self, system_prompt: str, user_prompt: str, timeout: float = 30.0) -> str | None:
        """Return LLM text completion or None if disabled/failed."""
        if not self.enabled:
            return None

        provider = self.settings.llm_provider.lower()
        model = self.settings.llm_model.strip() or self.DEFAULT_MODELS.get(provider, "")
        api_key = self.settings.llm_api_key.strip()

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                if provider in {"groq", "openai"}:
                    url = (
                        "https://api.groq.com/openai/v1/chat/completions"
                        if provider == "groq"
                        else "https://api.openai.com/v1/chat/completions"
                    )
                    resp = await client.post(
                        url,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model,
                            "temperature": 0.2,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    return data["choices"][0]["message"]["content"]

                if provider == "gemini":
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                    resp = await client.post(
                        url,
                        json={
                            "contents": [
                                {"parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}
                            ]
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    return data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            return None
        return None
