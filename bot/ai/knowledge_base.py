from __future__ import annotations
"""Knowledge base and lightweight web tools.

Features:
- Web search (DuckDuckGo lite) without API keys, with Wikipedia fallback.
- Aggregated multi-source search and multi-page synthesis with citations.
- Fetch and extract readable text from a URL.
- Summarization via Cloudflare Workers AI (optional).

Notes:
- Avoids heavy dependencies; uses regex-based HTML stripping for robustness.
- Network timeouts are conservative to keep Discord interactions responsive.
- Includes a small in-memory cache to reduce repeated requests.
"""

import html as _html
import json
import re
import time
from typing import Dict, Iterable, List, Optional, Tuple

import requests

try:
	# Optional: summarize long texts with our existing CF AI client
	from . import get_cf_ai_client  # type: ignore
except Exception:  # pragma: no cover
	get_cf_ai_client = None  # type: ignore


UA = (
	"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
	"(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


# Very small, process-local cache (TTL seconds)
_CACHE: Dict[str, Tuple[float, object]] = {}


def _cache_get(key: str, *, ttl: float) -> Optional[object]:
	now = time.time()
	ent = _CACHE.get(key)
	if not ent:
		return None
	ts, value = ent
	if now - ts > ttl:
		try:
			del _CACHE[key]
		except Exception:
			pass
		return None
	return value


def _cache_set(key: str, value: object) -> None:
	_CACHE[key] = (time.time(), value)


def _session() -> requests.Session:
	s = requests.Session()
	s.headers.update({"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
	return s


def _strip_html(html: str, *, keep_links: bool = True) -> Tuple[str, List[Tuple[str, str]]]:
	"""Convert HTML to plain text.

	Returns: (text, links)
	"""
	# Remove scripts/styles
	html = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
	html = re.sub(r"<style[\s\S]*?</style>", " ", html, flags=re.I)

	# Extract links
	links: List[Tuple[str, str]] = []
	if keep_links:
		for m in re.finditer(r"<a [^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", html, flags=re.I | re.S):
			href = _html.unescape(m.group(1))
			title = re.sub(r"<[^>]+>", "", m.group(2) or "")
			title = _html.unescape(title).strip()
			if href and title:
				links.append((title, href))

	# Replace breaks and paragraphs with newlines
	html = re.sub(r"<(br|br/|/p|/div|/h\d)>", "\n", html, flags=re.I)
	# Drop all tags
	text = re.sub(r"<[^>]+>", " ", html)
	# HTML entities
	text = _html.unescape(text)
	# Normalize whitespace
	text = re.sub(r"\s+", " ", text)
	text = re.sub(r"\n\s*\n+", "\n\n", text)
	return text.strip(), links


def web_fetch(url: str, *, timeout: float = 10.0, max_chars: int = 20000) -> Dict[str, object]:
	"""Fetch URL and return structured content.

	Returns dict: {"url", "title", "text", "links"}
	"""
	if not url.lower().startswith(("http://", "https://")):
		raise ValueError("URL must start with http:// or https://")

	cache_key = f"fetch::{url}::{int(max_chars)}"
	cached = _cache_get(cache_key, ttl=600.0)
	if isinstance(cached, dict):
		return cached

	s = _session()
	r = s.get(url, timeout=timeout, allow_redirects=True)
	r.raise_for_status()
	ctype = r.headers.get("Content-Type", "").lower()
	if "text/html" in ctype or "text/" in ctype or not ctype:
		html = r.text
		title_match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
		title = _html.unescape(title_match.group(1)).strip() if title_match else ""
		text, links = _strip_html(html)
		if len(text) > max_chars:
			text = text[:max_chars] + "..."
		res = {
			"url": r.url,
			"title": title,
			"text": text,
			"links": links[:20],
		}
	else:
		res = {
			"url": r.url,
			"title": "",
			"text": f"Non-text content: {ctype}",
			"links": [],
		}

	_cache_set(cache_key, res)
	return res


def _ddg_lite_search(query: str, *, limit: int = 5, timeout: float = 8.0) -> List[Dict[str, str]]:
	if not query.strip():
		return []
	url = "https://duckduckgo.com/lite/"
	s = _session()
	try:
		s.get(url, timeout=timeout)
	except Exception:
		pass
	try:
		r = s.post(url, data={"q": query}, timeout=timeout)
		r.raise_for_status()
		html = r.text
	except Exception:
		return []
	items: List[Dict[str, str]] = []
	for m in re.finditer(r"<a href=\"[^\"]*?uddg=([^\"]+)\"[^>]*>(.*?)</a>", html, flags=re.I | re.S):
		enc_url = m.group(1)
		title = re.sub(r"<[^>]+>", "", m.group(2) or "")
		title = _html.unescape(title).strip()
		try:
			from urllib.parse import unquote
			real_url = unquote(enc_url)
		except Exception:
			real_url = enc_url
		if real_url.startswith("http") and title:
			items.append({"title": title, "url": real_url})
		if len(items) >= max(1, int(limit)):
			break
	return items


def _wikipedia_search(query: str, *, limit: int = 5, timeout: float = 6.0, lang: str = "en") -> List[Dict[str, str]]:
	if not query.strip():
		return []
	api = f"https://{lang}.wikipedia.org/w/api.php"
	params = {
		"action": "opensearch",
		"search": query,
		"limit": str(limit),
		"namespace": "0",
		"format": "json",
	}
	try:
		r = _session().get(api, params=params, timeout=timeout)
		r.raise_for_status()
		data = r.json()
		titles: List[str] = data[1] or []
		urls: List[str] = data[3] or []
		out: List[Dict[str, str]] = []
		for t, u in zip(titles, urls):
			if u.startswith("http"):
				out.append({"title": t, "url": u})
		return out
	except Exception:
		return []


def web_search(query: str, *, limit: int = 5, timeout: float = 8.0) -> List[Dict[str, str]]:
	"""Primary search via DuckDuckGo lite; fallback to Wikipedia if empty.

	Returns a list of {title, url}.
	"""
	cache_key = f"search::{query}::{limit}"
	cached = _cache_get(cache_key, ttl=300.0)
	if isinstance(cached, list):
		return cached  # type: ignore[return-value]

	items = _ddg_lite_search(query, limit=limit, timeout=timeout)
	if not items:
		# fallback to Wikipedia (en)
		items = _wikipedia_search(query, limit=limit)

	_cache_set(cache_key, items)
	return items


def summarize_text(text: str, *, task: str = "重點摘要", max_words: int = 180) -> str:
	"""Summarize long text via CF AI if available; otherwise return head snippet.
	"""
	if not text:
		return ""
	if get_cf_ai_client is None:
		return text[:800]
	try:
		cf = get_cf_ai_client()
	except Exception:
		return text[:800]

	# Keep prompt small; chunk if needed
	chunks: List[str] = []
	max_chunk = 4000  # characters
	t = text
	while t:
		chunks.append(t[:max_chunk])
		t = t[max_chunk:]

	if len(chunks) == 1:
		return cf.chat([
			{"role": "system", "content": "你是摘要助手，輸出繁體中文。"},
			{"role": "user", "content": f"請以要點整理以下內容（上限約 {max_words} 字）：\n{task}\n\n{text}"},
		], temperature=0.3)

	# Multi-chunk: summarize iteratively
	partials: List[str] = []
	for i, ch in enumerate(chunks, 1):
		part = cf.chat([
			{"role": "system", "content": "你是摘要助手，輸出繁體中文。"},
			{"role": "user", "content": f"第 {i}/{len(chunks)} 部分：請擷取 5-8 個重點：\n{ch}"},
		], temperature=0.3)
		partials.append(part)
		time.sleep(0.2)
	combined = "\n".join(partials)
	final = cf.chat([
		{"role": "system", "content": "你是摘要助手，輸出繁體中文。"},
		{"role": "user", "content": f"請統整以下重點為最終摘要（上限約 {max_words} 字）：\n{combined}"},
	], temperature=0.2)
	return final


def answer_with_web_context(question: str, *, search_limit: int = 5) -> Dict[str, object]:
	"""One-shot: search -> fetch first result -> summarize -> return all.

	Returns dict with keys: question, search, page, summary
	"""
	results = web_search(question, limit=search_limit)
	page = web_fetch(results[0]["url"]) if results else {"url": "", "title": "", "text": "", "links": []}
	summary = summarize_text(page.get("text", "")) if page else ""
	return {
		"question": question,
		"search": results,
		"page": page,
		"summary": summary,
	}


def answer_with_multi_sources(
	question: str,
	*,
	search_limit: int = 6,
	per_page_chars: int = 8000,
) -> Dict[str, object]:
	"""Search multiple sources, fetch several pages, and synthesize an answer with citations.

	Returns dict with keys: question, sources, pages, answer, citations
	citations is a list like [{"index": 1, "title": str, "url": str}]
	"""
	results = web_search(question, limit=search_limit)
	# Deduplicate by domain+path prefix
	seen: set[str] = set()
	pages: List[Dict[str, object]] = []
	for item in results[:search_limit]:
		url = item.get("url", "")
		title = item.get("title", "")
		if not url:
			continue
		key = url.split("#")[0]
		if key in seen:
			continue
		seen.add(key)
		try:
			page = web_fetch(url, max_chars=per_page_chars)
		except Exception:
			page = {"url": url, "title": title, "text": "", "links": []}
		pages.append({
			"title": page.get("title") or title,
			"url": page.get("url", url),
			"text": page.get("text", ""),
		})
		if len(pages) >= min(5, search_limit):
			break

	# If no pages fetched, fallback to simple
	if not pages:
		simple = answer_with_web_context(question, search_limit=search_limit)
		return {
			"question": question,
			"sources": results,
			"pages": [simple.get("page", {})],
			"answer": simple.get("summary", ""),
			"citations": ([{"index": 1, "title": simple.get("page", {}).get("title", ""), "url": simple.get("page", {}).get("url", "")}] if simple.get("page") else []),
		}

	# Compose synthesis prompt
	if get_cf_ai_client is None:
		# Fallback: basic stitched summary
		body = []
		for i, p in enumerate(pages, 1):
			t = (p.get("text", "") or "")
			body.append(f"[{i}] {p.get('title','')}\n{t[:600]}...\n")
		stitched = "\n".join(body)[:1600]
		answer = summarize_text(stitched, task=f"整合多來源回答問題：{question}", max_words=220)
	else:
		cf = get_cf_ai_client()
		# Prepare compact context
		context_chunks: List[str] = []
		for i, p in enumerate(pages, 1):
			t = (p.get("text", "") or "").strip()
			if len(t) > 1600:
				t = t[:1600] + "..."
			context_chunks.append(f"來源[{i}] {p.get('title','')}\nURL: {p.get('url','')}\n內容節選:\n{t}")
		context_text = "\n\n".join(context_chunks)
		prompt = (
			"你是精準的網路研究助理，請用繁體中文回答。\n"
			"任務：整合多個來源，回答使用者問題，並在段落末尾列出引用編號，如 [1][3]。\n"
			"原則：\n- 僅使用提供的內容；不胡亂猜測。\n- 先給出直接答案，再補充要點。\n- 結尾列出『參考來源』清單（含標題與 URL）。\n"
			f"問題：{question}\n\n以下是來源資料：\n{context_text}\n\n請產生回答："
		)
		answer = cf.chat([
			{"role": "system", "content": "你是嚴謹的研究助理，輸出繁體中文且附上引用編號。"},
			{"role": "user", "content": prompt},
		], temperature=0.2)

	citations = [{"index": i + 1, "title": p.get("title", ""), "url": p.get("url", "")} for i, p in enumerate(pages)]
	return {
		"question": question,
		"sources": results,
		"pages": pages,
		"answer": (answer or "").strip(),
		"citations": citations,
	}
