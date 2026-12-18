"""Kiem thu adapter LLM & Vision da nha cung cap (Gemini, OpenAI-compatible, Ollama), retry backoff & dem token."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from backend.summarizer.llm_client import (
    LLMClient,
    LLMClientConfig,
    LLMProviderError,
)


def test_gemini_text_and_vision_with_token_counting() -> None:
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "secret-gemini-key"
        assert "secret-gemini-key" not in str(request.url)
        body = json.loads(request.content.decode("utf-8"))
        captured.append(body)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Tóm tắt Gemini thành công."}]}}],
                "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 45},
            },
        )

    cfg = LLMClientConfig(provider="gemini", model="gemini-2.5-flash", api_key="secret-gemini-key")
    assert "secret-gemini-key" not in repr(cfg)

    client = LLMClient(cfg, transport=httpx.MockTransport(handler))
    res_text = client.generate_text("Tóm tắt bài học", system_prompt="Chỉ dùng dữ liệu nguồn")
    assert res_text.text == "Tóm tắt Gemini thành công."
    assert res_text.tokens_in == 120 and res_text.tokens_out == 45
    assert "systemInstruction" in captured[0]

    res_vis = client.generate_vision("Đọc infographic", b"\x89PNG\r\n\x1a\nfake", mime_type="image/png")
    assert res_vis.provider == "gemini"
    parts = captured[1]["contents"][0]["parts"]
    assert parts[1]["inline_data"]["mime_type"] == "image/png"
    assert client.total_tokens_in == 240 and client.total_tokens_out == 90 and client.call_count == 2


def test_openai_compatible_and_ollama_text_vision_and_async() -> None:
    def openai_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer sk-test-123"
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "gpt-4o-mini"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Kết quả OpenAI"}}],
                "usage": {"prompt_tokens": 80, "completion_tokens": 25},
            },
        )

    oa_client = LLMClient(
        LLMClientConfig(provider="openai", model="gpt-4o-mini", api_key="sk-test-123"),
        transport=httpx.MockTransport(openai_handler),
        async_transport=httpx.MockTransport(openai_handler),
    )
    r1 = oa_client.generate_vision("Phân tích sơ đồ", b"fake-jpeg", mime_type="image/jpeg")
    assert r1.text == "Kết quả OpenAI" and r1.tokens_in == 80
    r_async = asyncio.run(oa_client.agenerate_text("Tóm tắt async"))
    assert r_async.text == "Kết quả OpenAI" and oa_client.call_count == 2

    ollama_seen: list[dict] = []

    def ollama_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        ollama_seen.append(body)
        return httpx.Response(
            200,
            json={
                "message": {"role": "assistant", "content": "Kết quả Ollama local"},
                "prompt_eval_count": 64,
                "eval_count": 19,
            },
        )

    ol_client = LLMClient(
        LLMClientConfig(
            provider="ollama",
            model="qwen2.5:7b",
            vision_model="qwen2.5vl:7b",
            base_url="http://ollama:11434",
        ),
        transport=httpx.MockTransport(ollama_handler),
    )
    r_txt = ol_client.generate_text("Tóm tắt cục bộ")
    r_img = ol_client.generate_vision("Đọc ảnh cục bộ", b"png-bytes")
    assert r_txt.text == "Kết quả Ollama local" and ollama_seen[0]["model"] == "qwen2.5:7b"
    assert ollama_seen[1]["model"] == "qwen2.5vl:7b" and len(ollama_seen[1]["messages"][0]["images"]) == 1
    assert r_img.tokens_out == 19


def test_retry_backoff_on_429_and_fail_fast_on_401() -> None:
    attempts = {"n": 0}

    def flaky_handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] < 3:
            return httpx.Response(429, json={"error": "rate_limit"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Thành công sau retry"}}]},
        )

    client = LLMClient(
        LLMClientConfig(
            provider="openai",
            model="gpt-4o-mini",
            api_key="sk-retry",
            max_retries=3,
            base_backoff_sec=0.01,
        ),
        transport=httpx.MockTransport(flaky_handler),
    )
    res = client.generate_text("Thử retry")
    assert attempts["n"] == 3
    assert res.text == "Thành công sau retry"

    # 401 phai dung ngay lap tuc (khong retry va khong lo API key)
    auth_calls = {"n": 0}

    def unauth_handler(request: httpx.Request) -> httpx.Response:
        auth_calls["n"] += 1
        return httpx.Response(401, json={"error": "unauthorized"})

    bad_client = LLMClient(
        LLMClientConfig(
            provider="openai",
            model="gpt-4o-mini",
            api_key="sk-super-secret-xyz",
            max_retries=3,
            base_backoff_sec=0.01,
        ),
        transport=httpx.MockTransport(unauth_handler),
    )
    with pytest.raises(LLMProviderError) as exc_info:
        bad_client.generate_text("Test 401")
    assert auth_calls["n"] == 1
    assert exc_info.value.status_code == 401
    assert "sk-super-secret-xyz" not in str(exc_info.value)
