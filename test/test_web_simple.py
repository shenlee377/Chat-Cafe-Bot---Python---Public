#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""簡單的測試 web 服務器"""

import os
import sys
from flask import Flask, render_template, jsonify, request, session, redirect, url_for
from flask_cors import CORS

# 添加專案路徑
project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, project_root)

# 創建 Flask 應用
app = Flask(__name__, template_folder='web/templates', static_folder='web/static')
app.secret_key = 'test-secret-key-for-testing'
CORS(app)

# 配置 session
app.config['SESSION_TYPE'] = 'filesystem'
app.config['SESSION_PERMANENT'] = False
app.config['SESSION_USE_SIGNER'] = True
app.config['SESSION_KEY_PREFIX'] = 'myapp:'

# 模擬登入的使用者
@app.before_request
def simulate_login():
    if 'user_id' not in session:
        session['user_id'] = 'test_admin'
        session['is_admin'] = True
        session['username'] = 'Test Admin'

# 首頁路由
@app.route('/')
def index():
    return redirect('/admin/bot')

# 機器人狀態頁面
@app.route('/admin/bot')
def bot_status():
    return render_template('admin/bot_status.html')

# API 路由
@app.route('/api/bot/status')
def api_bot_status():
    return jsonify({
        'status': 'offline',
        'is_running': False,
        'is_ready': False,
        'uptime': '未運行',
        'version': '1.0.0',
        'latency': None,
        'last_restart': None,
        'message': '機器人未運行'
    })

@app.route('/api/bot/start', methods=['POST'])
def api_bot_start():
    print(f"收到啟動請求: {request.method} {request.url}")
    print(f"Headers: {dict(request.headers)}")
    print(f"Session: {dict(session)}")
    
    if 'user_id' not in session:
        return jsonify({'error': '未登入'}), 401
    
    if not session.get('is_admin', False):
        return jsonify({'error': '需要管理員權限'}), 403
    
    # 模擬啟動
    print("模擬啟動機器人...")
    return jsonify({
        'success': True,
        'message': '機器人啟動指令已發送，請稍候...'
    })

@app.route('/api/bot/stop', methods=['POST'])
def api_bot_stop():
    print(f"收到停止請求: {request.method} {request.url}")
    
    if 'user_id' not in session:
        return jsonify({'error': '未登入'}), 401
    
    if not session.get('is_admin', False):
        return jsonify({'error': '需要管理員權限'}), 403
    
    # 模擬停止
    print("模擬停止機器人...")
    return jsonify({
        'success': True,
        'message': '機器人已停止'
    })

@app.route('/api/bot/restart', methods=['POST'])
def api_bot_restart():
    print(f"收到重啟請求: {request.method} {request.url}")
    
    if 'user_id' not in session:
        return jsonify({'error': '未登入'}), 401
    
    if not session.get('is_admin', False):
        return jsonify({'error': '需要管理員權限'}), 403
    
    # 模擬重啟
    print("模擬重啟機器人...")
    return jsonify({
        'success': True,
        'message': '機器人正在重啟中，請稍候...'
    })

# 系統統計 (模擬數據)
@app.route('/api/system/stats')
def api_system_stats():
    return jsonify({
        'resources': {
            'cpu_percent': 25.4,
            'memory_percent': 45.2,
            'disk_percent': 65.1
        }
    })

@app.route('/api/usage/stats')
def api_usage_stats():
    return jsonify({
        'total_users': 156,
        'active_users': 32,
        'total_guilds': 3,
        'total_commands': 1234
    })

@app.route('/api/commands/top')
def api_top_commands():
    return jsonify([
        {'name': '/help', 'count': 234},
        {'name': '/music', 'count': 178},
        {'name': '/voice', 'count': 89}
    ])

@app.route('/api/logs/recent')
def api_recent_logs():
    return jsonify([
        {'timestamp': '2024-01-01 12:00:00', 'level': 'INFO', 'message': '測試日誌 1'},
        {'timestamp': '2024-01-01 12:01:00', 'level': 'DEBUG', 'message': '測試日誌 2'},
        {'timestamp': '2024-01-01 12:02:00', 'level': 'WARNING', 'message': '測試警告'},
    ])

@app.route('/api/cogs')
def api_cogs():
    return jsonify([
        {'name': 'ChatCog', 'status': 'loaded', 'description': '聊天功能'},
        {'name': 'VoiceCog', 'status': 'loaded', 'description': '語音功能'},
        {'name': 'MusicCog', 'status': 'error', 'description': '音樂功能'}
    ])

if __name__ == '__main__':
    print("啟動測試 Web 服務器...")
    print("請訪問 http://localhost:5000/admin/bot")
    app.run(debug=True, port=5000, host='0.0.0.0')
