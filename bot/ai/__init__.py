from __future__ import annotations
import logging

try:
	from .cloudflare_workers_ai import WorkersAIClient, CloudflareAIError  # noqa: F401
except Exception:  # pragma: no cover
	WorkersAIClient = None  # type: ignore
	CloudflareAIError = Exception  # type: ignore

_cf_client = None

def get_cf_ai_client():
	"""Get Cloudflare Workers AI client (required). No mock fallback."""
	global _cf_client
	if _cf_client is None:
		if WorkersAIClient is None:
			raise RuntimeError("WorkersAIClient not available")
		_cf_client = WorkersAIClient.from_env()
		logging.info("[AI] Using Cloudflare Workers AI client")
	return _cf_client

__all__ = [
	"WorkersAIClient",
	"CloudflareAIError",
	"get_cf_ai_client",
]

