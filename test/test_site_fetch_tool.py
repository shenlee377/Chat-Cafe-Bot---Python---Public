from types import SimpleNamespace


def _install_fake_kb(mod, captured=None):
    if captured is None:
        captured = {}

    def web_fetch(url: str):
        captured['url'] = url
        return {"ok": True, "url": url}

    def web_search(query: str, limit: int = 5):
        return {"ok": True, "query": query, "limit": limit}

    def answer_with_web_context(question: str):
        return {"ok": True, "answer": f"A:{question}"}

    fake_kb = SimpleNamespace(
        web_fetch=web_fetch,
        web_search=web_search,
        answer_with_web_context=answer_with_web_context,
    )
    mod.kb = fake_kb
    return captured


def test_site_fetch_appends_discord_id():
    import importlib
    mod = importlib.import_module('bot.ai.tool_executor')

    captured = _install_fake_kb(mod, captured={})

    # Build a fake thread with owner_id
    thread = SimpleNamespace(owner_id=1234567890, guild=None)

    # Create executor
    executor = mod.ToolExecutor(bot=None, thread=thread)

    # Call site_fetch via internal registry
    import urllib.parse as up
    url = '/api/user/info'
    result_json = executor._tools['site_fetch'](url)
    assert result_json['ok'] is True
    final_url = result_json['url']
    parsed = up.urlparse(final_url)
    qs = dict(up.parse_qsl(parsed.query))
    assert qs.get('discord_id') == str(thread.owner_id)


def test_site_fetch_handles_absolute_url():
    import importlib
    mod = importlib.import_module('bot.ai.tool_executor')

    _install_fake_kb(mod)

    thread = SimpleNamespace(owner_id=987654321, guild=None)
    executor = mod.ToolExecutor(bot=None, thread=thread)

    result_json = executor._tools['site_fetch']('https://example.com/path')
    assert result_json['ok'] is True
    assert 'discord_id=' in result_json['url']
