"""Adapter ket noi AI da nha cung cap (Gemini, OpenAI-compatible, Ollama) cho ca Text & Vision, co retry backoff va dem token."""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import random
import time
from typing import Any
import unicodedata

import httpx

from backend.core.config import Settings, get_settings
from backend.parsers.chunker import count_tokens


RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
VALID_PROVIDERS: frozenset[str] = frozenset({"gemini", "openai", "ollama"})


class LLMProviderError(RuntimeError):
    """Loi goi API LLM/Vision (khong bao gio de lo API key trong thong diep loi)."""

    def __init__(self, message: str, *, provider: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


@dataclass(frozen=True)
class LLMClientConfig:
    provider: str  # "gemini" | "openai" | "ollama"
    model: str
    vision_model: str = ""
    api_key: str = ""
    base_url: str = ""
    timeout_sec: float = 60.0
    max_retries: int = 3
    base_backoff_sec: float = 0.5
    temperature: float = 0.2
    max_output_tokens: int = 2048

    def __repr__(self) -> str:
        masked = "[REDACTED]" if self.api_key else ""
        return (
            f"LLMClientConfig(provider={self.provider!r}, model={self.model!r}, "
            f"vision_model={self.vision_model!r}, api_key={masked!r}, base_url={self.base_url!r})"
        )

    @classmethod
    def from_settings(
        cls,
        *,
        provider: str | None = None,
        model: str | None = None,
        settings: Settings | None = None,
    ) -> "LLMClientConfig":
        cfg = settings or get_settings()
        raw_prov = (provider or cfg.default_llm_provider or "none").strip().lower()
        prov = {
            "google": "gemini",
            "openai_compatible": "openai",
            "local": "ollama",
        }.get(raw_prov, raw_prov)

        if prov not in VALID_PROVIDERS:
            raise ValueError(f"LLM provider khong ho tro hoac chua duoc bat: {raw_prov!r}")

        if prov == "gemini":
            chosen_model = model or cfg.gemini_model
            return cls(
                provider="gemini",
                model=chosen_model,
                vision_model=chosen_model,
                api_key=cfg.gemini_api_key,
                base_url="https://generativelanguage.googleapis.com/v1beta",
            )
        if prov == "openai":
            chosen_model = model or cfg.openai_model
            return cls(
                provider="openai",
                model=chosen_model,
                vision_model=chosen_model,
                api_key=cfg.openai_api_key,
                base_url=cfg.openai_base_url.rstrip("/"),
            )
        chosen_model = model or cfg.ollama_model
        return cls(
            provider="ollama",
            model=chosen_model,
            vision_model=cfg.ollama_vision_model or chosen_model,
            api_key="",
            base_url=cfg.ollama_base_url.rstrip("/"),
        )


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int


class LLMClient:
    """Adapter thong nhat cho Gemini, OpenAI-compatible va Ollama (Text + Vision, sync + async)."""

    def __init__(
        self,
        config: LLMClientConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        async_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        prov = config.provider.strip().lower()
        if prov not in VALID_PROVIDERS:
            raise ValueError(f"Provider khong hop le: {config.provider!r}")
        if prov in {"gemini", "openai"} and not config.api_key.strip():
            raise ValueError(f"Thieu API key cho nha cung cap {prov!r}.")

        self.config = config
        self._transport = transport
        self._async_transport = async_transport
        self.total_tokens_in: int = 0
        self.total_tokens_out: int = 0
        self.call_count: int = 0

    def _build_request(
        self,
        *,
        prompt: str,
        system_prompt: str,
        image_bytes: bytes | None,
        mime_type: str,
        temperature: float | None,
        max_tokens: int | None,
    ) -> tuple[str, dict[str, str], dict[str, Any], str]:
        temp = self.config.temperature if temperature is None else temperature
        max_out = self.config.max_output_tokens if max_tokens is None else max_tokens
        use_vision = image_bytes is not None
        active_model = (
            (self.config.vision_model or self.config.model) if use_vision else self.config.model
        )

        if self.config.provider == "gemini":
            base = (self.config.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            url = f"{base}/models/{active_model}:generateContent"
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": self.config.api_key,
            }
            parts: list[dict[str, Any]] = [{"text": prompt}]
            if image_bytes is not None:
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": base64.b64encode(image_bytes).decode("ascii"),
                        }
                    }
                )
            payload: dict[str, Any] = {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {
                    "temperature": temp,
                    "maxOutputTokens": max_out,
                },
            }
            if system_prompt.strip():
                payload["systemInstruction"] = {"parts": [{"text": system_prompt.strip()}]}
            return url, headers, payload, active_model

        if self.config.provider == "openai":
            base = (self.config.base_url or "https://api.openai.com/v1").rstrip("/")
            url = f"{base}/chat/completions"
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.api_key}",
            }
            messages: list[dict[str, Any]] = []
            if system_prompt.strip():
                messages.append({"role": "system", "content": system_prompt.strip()})

            if image_bytes is not None:
                b64 = base64.b64encode(image_bytes).decode("ascii")
                user_content: Any = [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                ]
            else:
                user_content = prompt

            messages.append({"role": "user", "content": user_content})
            payload = {
                "model": active_model,
                "messages": messages,
                "temperature": temp,
                "max_tokens": max_out,
            }
            return url, headers, payload, active_model

        # Ollama local (/api/chat)
        base = (self.config.base_url or "http://ollama:11434").rstrip("/")
        url = f"{base}/api/chat"
        headers = {"Content-Type": "application/json"}
        messages = []
        if system_prompt.strip():
            messages.append({"role": "system", "content": system_prompt.strip()})
        user_msg: dict[str, Any] = {"role": "user", "content": prompt}
        if image_bytes is not None:
            user_msg["images"] = [base64.b64encode(image_bytes).decode("ascii")]
        messages.append(user_msg)
        payload = {
            "model": active_model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temp, "num_predict": max_out},
        }
        return url, headers, payload, active_model

    def _parse_response(
        self,
        data: dict[str, Any],
        *,
        active_model: str,
        prompt_for_fallback: str,
        latency_ms: int,
    ) -> LLMResponse:
        if self.config.provider == "gemini":
            candidates = data.get("candidates") or []
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            text = "\n".join(str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("text"))
            usage = data.get("usageMetadata") or {}
            tokens_in = int(usage.get("promptTokenCount") or count_tokens(prompt_for_fallback))
            tokens_out = int(usage.get("candidatesTokenCount") or count_tokens(text))
        elif self.config.provider == "openai":
            choices = data.get("choices") or []
            msg = choices[0].get("message", {}) if choices else {}
            content = msg.get("content", "")
            if isinstance(content, list):
                text = "\n".join(str(c.get("text", "")) for c in content if isinstance(c, dict))
            else:
                text = str(content or "")
            usage = data.get("usage") or {}
            tokens_in = int(usage.get("prompt_tokens") or count_tokens(prompt_for_fallback))
            tokens_out = int(usage.get("completion_tokens") or count_tokens(text))
        else:  # ollama
            msg = data.get("message") or {}
            text = str(msg.get("content") or data.get("response") or "")
            tokens_in = int(data.get("prompt_eval_count") or count_tokens(prompt_for_fallback))
            tokens_out = int(data.get("eval_count") or count_tokens(text))

        clean_text = unicodedata.normalize("NFC", text).strip()
        self.total_tokens_in += tokens_in
        self.total_tokens_out += tokens_out
        self.call_count += 1
        return LLMResponse(
            text=clean_text,
            provider=self.config.provider,
            model=active_model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
        )

    def _compute_backoff(self, attempt: int) -> float:
        base = self.config.base_backoff_sec * (2**attempt)
        jitter = random.uniform(0.0, self.config.base_backoff_sec * 0.25)
        return base + jitter

    def _execute_sync(
        self,
        *,
        prompt: str,
        system_prompt: str = "",
        image_bytes: bytes | None = None,
        mime_type: str = "image/png",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        url, headers, payload, active_model = self._build_request(
            prompt=prompt,
            system_prompt=system_prompt,
            image_bytes=image_bytes,
            mime_type=mime_type,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        max_attempts = max(1, self.config.max_retries + 1)
        last_exc: Exception | None = None

        with httpx.Client(timeout=self.config.timeout_sec, transport=self._transport) as client:
            for attempt in range(max_attempts):
                t0 = time.monotonic()
                try:
                    resp = client.post(url, headers=headers, json=payload)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_exc = exc
                    if attempt + 1 < max_attempts:
                        time.sleep(self._compute_backoff(attempt))
                        continue
                    raise LLMProviderError(
                        f"Loi ket noi toi {self.config.provider} sau {max_attempts} lan thu.",
                        provider=self.config.provider,
                    ) from exc

                if resp.status_code in RETRYABLE_STATUS_CODES:
                    last_exc = LLMProviderError(
                        f"{self.config.provider} tra HTTP {resp.status_code}",
                        provider=self.config.provider,
                        status_code=resp.status_code,
                    )
                    if attempt + 1 < max_attempts:
                        time.sleep(self._compute_backoff(attempt))
                        continue
                    raise last_exc

                if resp.status_code >= 400:
                    raise LLMProviderError(
                        f"{self.config.provider} tu choi yeu cau (HTTP {resp.status_code}).",
                        provider=self.config.provider,
                        status_code=resp.status_code,
                    )

                latency_ms = int((time.monotonic() - t0) * 1000)
                return self._parse_response(
                    resp.json(),
                    active_model=active_model,
                    prompt_for_fallback=f"{system_prompt}\n{prompt}",
                    latency_ms=latency_ms,
                )

        raise LLMProviderError(
            f"Khong the nhan phan hoi tu {self.config.provider}.",
            provider=self.config.provider,
        ) from last_exc

    async def _execute_async(
        self,
        *,
        prompt: str,
        system_prompt: str = "",
        image_bytes: bytes | None = None,
        mime_type: str = "image/png",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        url, headers, payload, active_model = self._build_request(
            prompt=prompt,
            system_prompt=system_prompt,
            image_bytes=image_bytes,
            mime_type=mime_type,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        max_attempts = max(1, self.config.max_retries + 1)
        last_exc: Exception | None = None

        async with httpx.AsyncClient(
            timeout=self.config.timeout_sec, transport=self._async_transport
        ) as client:
            for attempt in range(max_attempts):
                t0 = time.monotonic()
                try:
                    resp = await client.post(url, headers=headers, json=payload)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_exc = exc
                    if attempt + 1 < max_attempts:
                        await asyncio.sleep(self._compute_backoff(attempt))
                        continue
                    raise LLMProviderError(
                        f"Loi ket noi toi {self.config.provider} sau {max_attempts} lan thu.",
                        provider=self.config.provider,
                    ) from exc

                if resp.status_code in RETRYABLE_STATUS_CODES:
                    last_exc = LLMProviderError(
                        f"{self.config.provider} tra HTTP {resp.status_code}",
                        provider=self.config.provider,
                        status_code=resp.status_code,
                    )
                    if attempt + 1 < max_attempts:
                        await asyncio.sleep(self._compute_backoff(attempt))
                        continue
                    raise last_exc

                if resp.status_code >= 400:
                    raise LLMProviderError(
                        f"{self.config.provider} tu choi yeu cau (HTTP {resp.status_code}).",
                        provider=self.config.provider,
                        status_code=resp.status_code,
                    )

                latency_ms = int((time.monotonic() - t0) * 1000)
                return self._parse_response(
                    resp.json(),
                    active_model=active_model,
                    prompt_for_fallback=f"{system_prompt}\n{prompt}",
                    latency_ms=latency_ms,
                )

        raise LLMProviderError(
            f"Khong the nhan phan hoi tu {self.config.provider}.",
            provider=self.config.provider,
        ) from last_exc

    def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        return self._execute_sync(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    def generate_vision(
        self,
        prompt: str,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        system_prompt: str = "",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        return self._execute_sync(
            prompt=prompt,
            system_prompt=system_prompt,
            image_bytes=image_bytes,
            mime_type=mime_type,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    async def agenerate_text(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        return await self._execute_async(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    async def agenerate_vision(
        self,
        prompt: str,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        system_prompt: str = "",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        return await self._execute_async(
            prompt=prompt,
            system_prompt=system_prompt,
            image_bytes=image_bytes,
            mime_type=mime_type,
            temperature=temperature,
            max_tokens=max_tokens,
        )
