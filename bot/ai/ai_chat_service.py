from __future__ import annotations

import asyncio
import logging
import json
import re
from typing import Any, Awaitable, Callable, Dict, List, Optional, Iterable, Union

try:
    from .chat_config import ChatConfig
except Exception:  # pragma: no cover
    class ChatConfig:  # type: ignore
        update_interval = 0.8
        word_threshold = 8
        min_first_len = 15


class AIChatService:
    """Encapsulates AI chat streaming, update gating, and auto-continuation.

        Contract:
        - input: messages (list of {role, content}), temperature, optional progress_cb(str)->awaitable
        - output: final draft string (post auto-continuation when needed)
        - errors: raises exceptions from underlying client; caller handles fallbacks

        Notes on design:
        - This service is deliberately synchronous with respect to the underlying
            model client's streaming generator (iterable). The outer API remains
            async because we await the optional progress callback and continuation.
        - The client is expected to expose `.chat_stream(messages, temperature)`
            yielding plain string chunks (or dicts with a 'content' field), and
            `.chat(messages, temperature)` returning a final string.
        - Update gating and completeness heuristics live here to keep callers
            (cogs/UI) minimal and consistent.
    """

    def __init__(self, cf_client: Any, system_prompt: str, config: Optional[ChatConfig] = None):
        self.cf = cf_client
        self.system_prompt = (system_prompt or "").strip()
        self.config = config or ChatConfig()

    async def generate_response(
        self,
        messages: List[Dict[str, str]],
        *,
        temperature: float = 0.6,
        progress_cb: Optional[Callable[[str], Awaitable[None]]] = None,
        auto_continue: bool = True,
        histories_for_continue: Optional[List[Dict[str, str]]] = None,
        cancel_event: Optional[asyncio.Event] = None,
        on_chunk: Optional[Callable[[str, Dict[str, Any]], Awaitable[None]]] = None,
        on_finalize: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
    ) -> str:
        """Stream-generate a response and optionally auto-continue if incomplete.

        progress_cb receives a displayable text snapshot (no typing indicator appended here).
        """
        # Pull config knobs with sane defaults (compatible with legacy ChatConfig)
        update_interval = getattr(self.config, 'update_interval', 0.8)
        word_threshold = getattr(self.config, 'word_threshold', 8)
        min_first_len = getattr(self.config, 'min_first_len', 15)
        progress_max_len = getattr(self.config, 'progress_max_len', 1800)
        max_stream_seconds = getattr(self.config, 'max_stream_seconds', 120.0)
        allow_first = getattr(self.config, 'immediate_first_update', True)

        accumulated = ""
        last_update_time = 0.0
        last_displayed = ""
        last_word_count = 0
        start_time = asyncio.get_event_loop().time()
        edits = 0

        def _normalize_chunk(ch: Union[str, Dict[str, Any]]) -> str:
            if isinstance(ch, str):
                return ch
            if isinstance(ch, dict):
                # Best effort: accept {"content": "..."} or OpenAI-like delta structures
                if 'content' in ch and isinstance(ch['content'], str):
                    return ch['content']
                # stitch minimal text if present
                for k in ('text', 'delta', 'choices'):
                    v = ch.get(k)
                    if isinstance(v, str):
                        return v
                try:
                    return json.dumps(ch, ensure_ascii=False)
                except Exception:
                    return ""
            return ""

        try:
            stream: Iterable[Union[str, Dict[str, Any]]] = self.cf.chat_stream(messages, temperature=temperature)
            for raw in stream:
                # cooperative cancellation
                if cancel_event is not None and cancel_event.is_set():
                    logging.info("[AIChatService] cancel_event set; stopping stream early")
                    break
                chunk = _normalize_chunk(raw)
                if not chunk or not chunk.strip():
                    continue
                accumulated += chunk

                # optional per-chunk telemetry
                if on_chunk is not None:
                    try:
                        await on_chunk(chunk, {"accumulated_len": len(accumulated)})
                    except Exception as hook_e:
                        logging.debug(f"[AIChatService] on_chunk hook failed: {hook_e}")

                if not progress_cb:
                    continue

                now = asyncio.get_event_loop().time()
                # timeout guard
                if (now - start_time) > max_stream_seconds:
                    logging.warning("[AIChatService] streaming timeout reached; finalizing current draft")
                    break

                display = accumulated.strip()
                if allow_first and not last_displayed and display:
                    await self._safe_progress(progress_cb, display[:progress_max_len])
                    last_update_time = now
                    last_word_count = len(display.split())
                    last_displayed = display
                    edits += 1
                    continue

                if len(display) < min_first_len:
                    continue

                # gating
                should_update_time = (now - last_update_time) > update_interval
                current_words = len(display.split())
                if current_words - last_word_count >= word_threshold:
                    should_update_time = True

                if should_update_time and self._should_update_streaming_text(display, last_displayed):
                    await self._safe_progress(progress_cb, display[:progress_max_len])
                    last_update_time = now
                    last_word_count = current_words
                    last_displayed = display
                    edits += 1

        except Exception as e:
            logging.warning(f"[AIChatService] streaming failed: {e}")
            # fallback to non-streaming
            draft = self._non_stream_chat(messages, temperature)
            if auto_continue:
                final_text = await self._maybe_continue(draft, histories_for_continue)
                if on_finalize is not None:
                    try:
                        await on_finalize({
                            "duration": asyncio.get_event_loop().time() - start_time,
                            "edits": edits,
                            "len": len(final_text or ""),
                            "continued": (final_text or "") != (draft or ""),
                        })
                    except Exception as hook_e:
                        logging.debug(f"[AIChatService] on_finalize hook failed: {hook_e}")
                return final_text or ""
            if on_finalize is not None:
                try:
                    await on_finalize({
                        "duration": asyncio.get_event_loop().time() - start_time,
                        "edits": edits,
                        "len": len(draft or ""),
                        "continued": False,
                    })
                except Exception as hook_e:
                    logging.debug(f"[AIChatService] on_finalize hook failed: {hook_e}")
            return draft or ""

        draft = accumulated.strip()
        if not draft:
            # try non-streaming if empty final
            draft = self._non_stream_chat(messages, temperature)
        # Respect config if caller uses default
        if auto_continue is True and hasattr(self.config, 'auto_continue_enabled'):
            auto_continue = getattr(self.config, 'auto_continue_enabled')
        final_text = draft or ""
        continued = False
        if auto_continue:
            before = final_text
            final_text = await self._maybe_continue(final_text, histories_for_continue)
            continued = (final_text != before)
        # finalize hook (after continuation decision)
        if on_finalize is not None:
            try:
                await on_finalize({
                    "duration": asyncio.get_event_loop().time() - start_time,
                    "edits": edits,
                    "len": len(final_text),
                    "continued": continued,
                })
            except Exception as hook_e:
                logging.debug(f"[AIChatService] on_finalize hook failed: {hook_e}")
        return final_text

    def _non_stream_chat(self, messages: List[Dict[str, str]], temperature: float) -> str:
        try:
            return self.cf.chat(messages, temperature=temperature)
        except Exception as e:
            logging.warning(f"[AIChatService] non-stream chat failed: {e}")
            return ""

    @staticmethod
    async def _safe_progress(cb: Callable[[str], Awaitable[None]], text: str) -> None:
        try:
            await cb(text)
        except Exception as e:
            logging.warning(f"[AIChatService] progress_cb failed: {e}")

    async def _maybe_continue(self, draft: str, histories: Optional[List[Dict[str, str]]]) -> str:
        if not draft:
            return ""
        if not self._looks_incomplete(draft):
            return draft
        try:
            logging.info("[AIChatService] detected incomplete, auto-continuing…")
            cont_messages: List[Dict[str, str]] = []
            if self.system_prompt:
                cont_messages.append({"role": "system", "content": self.system_prompt})
            if histories:
                cont_messages.extend(histories)
            cont_messages.append({"role": "assistant", "content": draft})
            cont_messages.append({"role": "user", "content": "你的回應似乎沒有完成，請直接從中斷處繼續完成，不要重複前面的內容。"})
            continuation = self._non_stream_chat(cont_messages, 0.4)
            if continuation and continuation.strip():
                combined = draft.rstrip() + " " + continuation.strip()
                # minimal extension check: ensure we really added something meaningful
                if len(combined) > len(draft) + 5:
                    return combined
            # Second attempt with a crisper instruction if first was empty/too short
            logging.info("[AIChatService] first continuation insufficient; attempting second pass")
            cont_messages[-1] = {"role": "user", "content": "請以相同格式直接續寫上一段的內容，補完未結束的句子或清單，避免重複開頭，並在 80~200 字內收尾。"}
            continuation2 = self._non_stream_chat(cont_messages, 0.3)
            if continuation2 and continuation2.strip():
                combined2 = draft.rstrip() + " " + continuation2.strip()
                if len(combined2) > len(draft) + 5:
                    return combined2
        except Exception as e:
            logging.warning(f"[AIChatService] auto-continue failed: {e}")
        return draft

    async def continue_if_incomplete(self, draft: str, histories: Optional[List[Dict[str, str]]]) -> str:
        """Public helper to continue a draft if it's likely incomplete.

        - If draft looks complete, returns it unchanged.
        - If incomplete, asks the model to continue and returns combined text.
        """
        return await self._maybe_continue(draft, histories)

    def is_incomplete(self, text: str) -> bool:
        """Public check for whether a text likely looks incomplete.

        This exposes the single source of truth for callers (cogs/UI) to avoid
        duplicating heuristic rules outside the service layer.
        """
        return self._looks_incomplete(text)

    def _looks_incomplete(self, text: str) -> bool:
        t = (text or "").strip()
        if len(t) < 2:
            return True
        if len(t) < 20:
            if re.search(r"我可以使用以下[^\n]*$", t) or re.search(r"以下是[^\n]*$", t):
                return True
            if re.search(r"Discord API.*工具[^\n]*$", t) and not re.search(r"[。！？；：]$", t):
                return True
            if re.search(r"[。！？；：]$", t):
                return False
            return len(t) < 3

        patterns = [
            r"我可以使用以下[^\n]*$",
            r"以下是[^\n]*$",
            r"\n-\s*$",
            r"\n\*\s*$",
            r"\n\d+\.\s*$",
            r"```[a-zA-Z]*\s*$",
            r"```[^`]*[^`][^`]$",
            r"\*\*[^*\n]*[^*\n]$",
            r"__[^_\n]*[^_\n]$",
            r"\[\[call:\s*\w+[^\[\]]*$",
            # trailing separator without closing punctuation
            r"[,，:：;；]\s*$",
        ]
        for p in patterns:
            if re.search(p, t, re.MULTILINE):
                return True
        if len(re.findall(r"```", t)) % 2 == 1:
            return True
        # sparse token tail: short last line with single unfinished clause
        last_lines = [ln.strip() for ln in t.split("\n") if ln.strip()]
        if last_lines:
            tail = last_lines[-1]
            # looks like a half sentence without clause-ending punctuation
            if 8 <= len(tail) <= 60 and not re.search(r"[。！？；：.!?]$", tail):
                # if previous line was a list item, be more sensitive
                prev = last_lines[-2] if len(last_lines) >= 2 else ""
                if prev.startswith(('- ', '* ', '1.', '2.', '3.')):
                    return True
        # imbalance of brackets/parentheses
        if t.count('(') > t.count(')') or t.count('[') > t.count(']') or t.count('（') > t.count('）'):
            return True
        lines = t.split("\n")
        for line in lines[-2:]:
            line = line.strip()
            if line and len(line) > 15 and re.search(r"[a-zA-Z\u4e00-\u9fff]{3,}$", line) and not re.search(r"[。！？；：,，.!?;:]$", line):
                return True
        return False

    def _should_update_streaming_text(self, text: str, last_text: str = "") -> bool:
        """Heuristic to decide if the visible streaming text should be updated.

        Prefers natural boundaries and avoids overly-frequent updates while
        still providing responsive feedback.
        """
        t = (text or "").strip()
        l = (last_text or "").strip()
        # Always allow the very first update once any text exists
        if not l and t:
            return True
        if len(t) < 8:
            return False
        if t == l:
            return False
        # Update at sentence or line boundaries
        if re.search(r"[。！？；：\n]$", t):
            return True
        # Or every 8+ words (after we have some content)
        if len(t.split()) - len(l.split()) >= 8 and len(t.split()) > 10:
            return True
        # Paragraph boundary
        if "\n\n" in t and "\n\n" not in l:
            return True
        # Code block completion
        if re.search(r"```[\s\S]*?```$", t) and not re.search(r"```[\s\S]*?```$", l):
            return True
        return False
