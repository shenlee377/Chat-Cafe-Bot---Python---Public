from __future__ import annotations
"""Cloudflare Workers AI minimal Python client for Discord bot usage.

Environment variables:
  - CLOUDFLARE_ACCOUNT_ID (required)
  - CLOUDFLARE_API_TOKEN (required; token with Workers AI permissions)
  - CLOUDFLARE_AI_TEXT_MODEL (optional; default @cf/openai/gpt-oss-120b)
  - CLOUDFLARE_AI_EMBED_MODEL (optional; default @cf/baai/bge-m3)

Usage:
  from bot.ai.cloudflare_workers_ai import WorkersAIClient
  cf = WorkersAIClient.from_env()
  text = cf.chat("你好，幫我寫一段問候語")
  for delta in cf.chat_stream("續寫上一句"):
      ...
"""

import os
import json
import re
from typing import Any, Dict, Generator, Iterable, List, Optional, Union

import requests


CF_API_BASE = os.getenv("CLOUDFLARE_API_BASE", "https://api.cloudflare.com/client/v4")
DEFAULT_TEXT_MODEL = os.getenv("CLOUDFLARE_AI_TEXT_MODEL", "@cf/openai/gpt-oss-120b")
DEFAULT_EMBED_MODEL = os.getenv("CLOUDFLARE_AI_EMBED_MODEL", "@cf/baai/bge-m3")


class CloudflareAIError(RuntimeError):
    pass


class WorkersAIClient:
    def __init__(self, account_id: str, api_token: str, *, api_base: str = CF_API_BASE):
        self.account_id = account_id
        self.api_token = api_token
        self.api_base = api_base.rstrip("/")
        self._session = requests.Session()
        self._session.headers.update({
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        })

    @classmethod
    def from_env(cls) -> "WorkersAIClient":
        def _sanitize(val: Optional[str]) -> str:
            if not val:
                return ""
            v = val.strip().strip('"').strip("'")
            if v.startswith('='):
                v = v.lstrip('=')
            return v.strip()

        account_id_raw = os.getenv("CLOUDFLARE_ACCOUNT_ID")
        api_token_raw = os.getenv("CLOUDFLARE_API_TOKEN")
        account_id = _sanitize(account_id_raw)
        api_token = _sanitize(api_token_raw)
        if not account_id or not api_token:
            raise CloudflareAIError("Missing CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN")
        # Normalize 32-hex account id (remove dashes if present), but tolerate others
        try:
            norm = account_id.replace('-', '')
            if re.fullmatch(r"[a-fA-F0-9]{32}", norm):
                account_id = norm.lower()
        except Exception:
            pass
        return cls(account_id, api_token)

    # ---- Low-level runner ----
    def run(self, model: str, payload: Dict[str, Any], *, stream: bool = False) -> Dict[str, Any]:
        url = f"{self.api_base}/accounts/{self.account_id}/ai/run/{model.lstrip('/')}"
        if stream:
            raise CloudflareAIError("Use chat_stream() for stream=True")
        resp = self._session.post(url, data=json.dumps(payload), timeout=60)
        if resp.status_code >= 400:
            raise CloudflareAIError(f"HTTP {resp.status_code}: {resp.text[:500]}")
        data = resp.json()
        if not data.get("success", True) and "result" not in data:
            raise CloudflareAIError(f"API error: {data}")
        return data

    # ---- Text generation (chat/instruct) ----
    def chat(
        self,
        messages_or_text: Union[str, List[Dict[str, str]]],
        *,
        model: str = DEFAULT_TEXT_MODEL,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        system: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> str:
        payload: Dict[str, Any] = {}
        if isinstance(messages_or_text, str):
            payload["input"] = messages_or_text
        else:
            payload["messages"] = messages_or_text
        if system:
            payload["system"] = system
        if temperature is not None:
            payload["temperature"] = float(temperature)
        if max_tokens is not None:
            payload["max_tokens"] = int(max_tokens)
        if extra:
            payload.update(extra)
        model = (model or DEFAULT_TEXT_MODEL).strip()
        data = self.run(model, payload)
        # Result shapes may vary; prefer result.response, then choices[0].message.content
        result = data.get("result") or {}
        if isinstance(result, dict):
            if isinstance(result.get("response"), str):
                return result["response"]
            choices = result.get("choices")
            if isinstance(choices, list) and choices:
                msg = (choices[0] or {}).get("message", {})
                content = msg.get("content") or msg.get("text")
                if isinstance(content, str):
                    return content
        # Fallback to whole json string
        return json.dumps(result, ensure_ascii=False)

    def chat_stream(
        self,
        messages_or_text: Union[str, List[Dict[str, str]]],
        *,
        model: str = DEFAULT_TEXT_MODEL,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        system: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Generator[str, None, None]:
        """Yield incremental response text using SSE streaming."""
        model = (model or DEFAULT_TEXT_MODEL).strip()
        url = f"{self.api_base}/accounts/{self.account_id}/ai/run/{model.lstrip('/')}"
        payload: Dict[str, Any] = {}
        if isinstance(messages_or_text, str):
            payload["input"] = messages_or_text
        else:
            payload["messages"] = messages_or_text
        if system:
            payload["system"] = system
        if temperature is not None:
            payload["temperature"] = float(temperature)
        if max_tokens is not None:
            payload["max_tokens"] = int(max_tokens)
        if extra:
            payload.update(extra)
        headers = self._session.headers.copy()
        headers["Accept"] = "text/event-stream"
        with self._session.post(url, data=json.dumps(payload), headers=headers, stream=True, timeout=300) as resp:
            if resp.status_code >= 400:
                raise CloudflareAIError(f"HTTP {resp.status_code}: {resp.text[:500]}")
            for raw in resp.iter_lines(decode_unicode=True):
                if not raw:
                    continue
                if raw.startswith(":"):
                    continue  # comment/keep-alive
                if raw.startswith("data:"):
                    data_line = raw[len("data:"):].strip()
                    if data_line == "[DONE]":
                        break
                    try:
                        evt = json.loads(data_line)
                    except Exception:
                        continue
                    text: Optional[str] = None
                    if isinstance(evt, dict):
                        if isinstance(evt.get("response"), str):
                            text = evt.get("response")
                        elif isinstance(evt.get("delta"), str):
                            text = evt.get("delta")
                        else:
                            # OpenAI-like
                            choices = evt.get("choices")
                            if isinstance(choices, list) and choices:
                                delta = (choices[0] or {}).get("delta", {})
                                t = delta.get("content") or delta.get("text")
                                if isinstance(t, str):
                                    text = t
                    if text:
                        yield text

    # ---- Embeddings ----
    def embed(self, texts: Union[str, Iterable[str]], *, model: str = DEFAULT_EMBED_MODEL) -> List[List[float]]:
        if isinstance(texts, str):
            inputs = [texts]
        else:
            inputs = list(texts)
        payload = {"input": inputs}
        data = self.run(model, payload)
        result = data.get("result") or {}
        vectors: List[List[float]] = []
        if isinstance(result, dict):
            items = result.get("data") or result.get("embeddings")
            if isinstance(items, list):
                for it in items:
                    if isinstance(it, dict) and isinstance(it.get("embedding"), list):
                        vectors.append(list(it["embedding"]))
        return vectors
