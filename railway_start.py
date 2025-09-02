#!/usr/bin/env python3
"""
Railway 啟動腳本
在 Railway 環境中同時啟動 web 應用和 Discord 機器人
"""

import os
import sys
import logging

# 嘗試載入 dotenv，如果不可用則忽略
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    print("Warning: python-dotenv not available, skipping .env file loading")
    def load_dotenv():
        pass

# 設置日誌
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def main():
    """主啟動函數"""
    logger.info("Starting application on Railway...")
    
    # 載入環境變數
    load_dotenv()
    
    # 確保正確的工作目錄
    project_root = os.path.dirname(os.path.abspath(__file__))
    os.chdir(project_root)
    
    # 添加專案根目錄到 Python 路徑
    sys.path.insert(0, project_root)
    
    # 設置 Railway 環境標識（如果還沒有的話）
    if 'RAILWAY_ENVIRONMENT' not in os.environ:
        os.environ['RAILWAY_ENVIRONMENT'] = 'production'
    
    # 顯示環境信息
    logger.info(f"Working directory: {os.getcwd()}")
    logger.info(f"Python executable: {sys.executable}")
    logger.info(f"Railway environment: {os.environ.get('RAILWAY_ENVIRONMENT', 'Not set')}")
    logger.info(f"Port: {os.environ.get('PORT', 'Not set')}")
    
    # 確保 Userfile 目錄存在
    userfile_dir = os.path.join(project_root, 'Userfile')
    os.makedirs(userfile_dir, exist_ok=True)
    logger.info(f"Created Userfile directory: {userfile_dir}")
    
    # 導入並啟動 web 應用（會自動啟動機器人）
    try:
        from web.app import run_app
        logger.info("Starting web application with automatic bot startup...")
        run_app()
    except Exception as e:
        logger.error(f"Failed to start application: {str(e)}")
        raise

if __name__ == '__main__':
    main()
