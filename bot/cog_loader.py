"""集中管理 Discord Bot Cogs 載入與斜線指令同步的模組。

目標：
1. 自動掃描 bot/cogs/*.py 取得所有可載入模組。
2. 支援排除清單 / 強制順序 (例如需要先載入的 error_handler / config handler)。
3. 提供統一的同步函式 sync_app_commands：
   - 先嘗試 global sync
   - 針對主要 Guild 做 guild sync（加速可見）
   - 若 0 指令，重試數次並輸出診斷資料
4. 提供 debug 統計：已載入 cogs, 成功 / 失敗, 指令數。
"""
from __future__ import annotations
import os
import logging
from typing import List, Dict, Any
import asyncio

from config import Config

COG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cogs')

# 可以在此定義需要優先載入的 cogs (不含前綴) 例: ['error_handler_cog']
PRIORITY_COGS: List[str] = []
# 排除不載入
# 新增 'sever_insights'：與 'server_insights_cog' 重複定義同名 ServerInsightsCog，導致第二次載入噴錯。
EXCLUDE_COGS: List[str] = ['__init__', 'sever_insights']

_last_load_result: Dict[str, Any] = {}
_last_sync_result: Dict[str, Any] = {}

def discover_cog_modules() -> List[str]:
    modules: List[str] = []
    if not os.path.isdir(COG_PATH):
        return modules
    for fname in os.listdir(COG_PATH):
        if not fname.endswith('.py'):
            continue
        name = fname[:-3]
        if name in EXCLUDE_COGS:
            continue
        modules.append(f'bot.cogs.{name}')
    # 依優先順序重排
    priority_full = [f'bot.cogs.{n}' for n in PRIORITY_COGS]
    ordered = []
    for p in priority_full:
        if p in modules:
            ordered.append(p)
    for m in modules:
        if m not in ordered:
            ordered.append(m)
    return ordered

async def load_all_cogs(bot) -> Dict[str, Any]:
    result = {'loaded': [], 'failed': {}, 'total': 0}
    modules = discover_cog_modules()
    for mod in modules:
        try:
            if mod in bot.extensions:
                logging.info(f"[Cogs] 已載入，跳過: {mod}")
                continue
            await bot.load_extension(mod)
            logging.info(f"[Cogs] 載入成功: {mod}")
            result['loaded'].append(mod)
        except Exception as e:
            logging.error(f"[Cogs] 載入失敗 {mod}: {e}")
            result['failed'][mod] = str(e)
    result['total'] = len(modules)
    # DEBUG: 列出目前已註冊的斜線指令名稱，協助排查指令未出現問題
    try:
        names = [c.name for c in bot.tree.get_commands()]
        logging.info(f"[Cogs] 目前已註冊斜線指令 {len(names)} 個: {sorted(names)}")
        # 特別標記 Spotify 相關是否存在
        sp = [n for n in names if n.startswith('sp_')]
        if not sp:
            logging.warning('[Cogs] 尚未發現任何 sp_ 前綴指令，若預期應存在 Spotify 指令請檢查: 1) 是否匯入失敗 2) 是否應用 commands scope 3) 是否等待全域散佈。')
        else:
            logging.info(f"[Cogs] Spotify 指令偵測: {sp}")
    except Exception as e:
        logging.warning(f"[Cogs] 無法列出指令以供診斷: {e}")
    global _last_load_result
    _last_load_result = result
    return result

async def sync_app_commands(bot, *, retries: int = 3, delay: float = 5.0) -> Dict[str, Any]:
    """同步全域與 Guild 斜線指令，並在需要時重試。"""
    summary: Dict[str, Any] = {
        'attempts': [],
        'global_count': 0,
        'guild_count': 0,
        'final_status': 'unknown'
    }
    main_guild_id = None
    try:
        main_guild_id = int(getattr(Config, 'GUILD_ID', '0') or 0)
    except Exception:
        main_guild_id = None

    for i in range(1, retries + 1):
        attempt_info: Dict[str, Any] = {'try': i}
        try:
            global_cmds = await bot.tree.sync()
            attempt_info['global'] = len(global_cmds)
            summary['global_count'] = len(global_cmds)
            if main_guild_id:
                g = bot.get_guild(main_guild_id)
                if g:
                    guild_cmds = await bot.tree.sync(guild=g)
                    attempt_info['guild'] = len(guild_cmds)
                    summary['guild_count'] = len(guild_cmds)
                else:
                    attempt_info['guild'] = 'guild_not_cached'
            else:
                attempt_info['guild'] = 'no_main_guild'
            attempt_info['status'] = 'ok'
        except Exception as e:
            attempt_info['status'] = f'error: {e}'
        summary['attempts'].append(attempt_info)
        # 若已有指令則提前結束
        if summary['global_count'] > 0 or summary['guild_count'] > 0:
            summary['final_status'] = 'success'
            break
        if i < retries:
            await asyncio.sleep(delay)
    else:
        summary['final_status'] = 'empty'

    # 列出登記名稱便於診斷
    try:
        names = [c.name for c in bot.tree.get_commands()]
        summary['registered_names'] = names
    except Exception as e:
        summary['registered_names_error'] = str(e)

    global _last_sync_result
    _last_sync_result = summary
    logging.info(f"[SlashSync] Summary: {summary}")
    return summary

def get_last_load_result():
    return _last_load_result

def get_last_sync_result():
    return _last_sync_result
