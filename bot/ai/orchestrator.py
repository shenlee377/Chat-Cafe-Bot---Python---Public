from __future__ import annotations

"""Lightweight AI Orchestrator

角色：在呼叫大模型前，先以規則判斷是否應該優先使用工具取得結果（例如：最新/即時資訊）。
避免將這些判斷分散於多個 Cog/Service，集中在此管理。

回傳結構：
- 當可由工具直接回答時，回傳 dict：
  {
    "kind": "web_multi",
    "answer": str,            # 乾淨文字答案（已清理）
    "citations": [            # 可直接渲染為引用清單
        {"index": int, "title": str, "url": str},
        ...
    ]
  }
- 否則回傳 None，表示交由大模型處理。
"""

from typing import Any, Dict, List, Optional
import re


class AIOrchestrator:
    def __init__(self, kb_module: Any | None):
        self.kb = kb_module

    @staticmethod
    def _looks_recency_question(text: str) -> bool:
        if not text:
            return False
        return re.search(r"(最新|現在|今天|即時|本月|今年|剛剛|更新|版本|價格|天氣|股價|賽果|新聞)", text) is not None

    def maybe_answer_with_tools(self, last_user_question: str) -> Optional[Dict[str, Any]]:
        """Return structured tool result when appropriate, else None.

        目前策略：若為時效性問題且 kb 可用，使用 answer_with_multi_sources。
        """
        if not self.kb or not last_user_question:
            return None
        if not self._looks_recency_question(last_user_question):
            return None
        try:
            web = self.kb.answer_with_multi_sources(last_user_question, search_limit=5)
            ans = (web.get("answer") or "").strip()
            cites = web.get("citations") or []
            if not ans:
                return None
            return {
                "kind": "web_multi",
                "answer": ans,
                "citations": cites if isinstance(cites, list) else [],
            }
        except Exception:
            return None
