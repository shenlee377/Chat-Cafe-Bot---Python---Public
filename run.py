import os
import sys
from web.app import run_app
from dotenv import load_dotenv

if __name__ == '__main__':
    # 載入環境變數
    load_dotenv()
    
    # 確保正確的工作目錄
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    
    # 添加當前目錄到 Python 路徑
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    
    # 啟動應用
    run_app()