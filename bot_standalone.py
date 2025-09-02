#!/usr/bin/env python3
"""
獨立啟動 Discord Bot 的腳本。
供 /api/bot/start 及 Railway 自動啟動使用。

職責：
1. 設定工作目錄與環境變數 (載入 .env)
2. 寫入啟動 / 狀態到 Mongo cache (set_cache)
3. 執行 bot.bot.main() 啟動事件迴圈
4. 捕捉例外並回寫錯誤狀態
5. 結束時寫入關閉狀態

注意：bot/bot.py 已經建立 logging handler，不在此重複設定，避免重複日誌。
"""
import os
import sys
import asyncio
import traceback
from datetime import datetime

# 確保工作目錄為專案根目錄
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJECT_ROOT)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# 載入 .env
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

# 匯入 set_cache（失敗時提供空函數避免崩潰）
try:
    from web.db_mongo import set_cache
except Exception:
    def set_cache(*a, **k):
        pass

# 匯入 bot 主程式
from bot.bot import main as bot_main  # main 是 async 函數
import shared_config

LOG_PATH = os.path.join(PROJECT_ROOT, 'Userfile', 'bot.log')
os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)


def write_log_line(text: str):
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
    except Exception:
        pass


def update_cache(status: str, message: str = "", **extra):
    payload = {
        'status': status,
        'timestamp': datetime.now().isoformat(),
        'message': message,
    }
    payload.update(extra)
    try:
        set_cache('bot_status', payload, ttl_seconds=3600)
    except Exception:
        pass


async def run_bot():
    update_cache('starting', '機器人啟動中...')
    write_log_line('=' * 60)
    write_log_line('啟動 bot_standalone.py')
    try:
        await bot_main()
    except SystemExit:
        write_log_line('收到 SystemExit，準備關閉')
        update_cache('shutdown', '機器人已關閉')
        raise
    except Exception as e:
        tb = traceback.format_exc()
        write_log_line(f'啟動 / 執行期間發生錯誤: {e}')
        write_log_line(tb)
        update_cache('error', '機器人執行錯誤', error=str(e), traceback=tb)
    else:
        # 正常結束（通常不會走到這裡，除非 bot.stop()）
        update_cache('shutdown', '機器人已關閉')
        write_log_line('機器人正常結束')
    finally:
        write_log_line('=' * 60)


def main():
    # 標記 shared_config 狀態，方便 web 查詢
    shared_config.bot_status = 'starting'
    try:
        asyncio.run(run_bot())
    except KeyboardInterrupt:
        write_log_line('收到 KeyboardInterrupt，關閉中...')
        update_cache('shutdown', 'KeyboardInterrupt 關閉')
    except Exception as e:
        tb = traceback.format_exc()
        write_log_line(f'主程式未捕捉錯誤: {e}')
        write_log_line(tb)
        update_cache('error', '主程式未捕捉錯誤', error=str(e))


if __name__ == '__main__':
    main()
