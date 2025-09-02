from flask import Blueprint, render_template
from web.decorators import login_required

bp = Blueprint('settings', __name__)

@bp.route('/settings')
@login_required
def settings_page():
	"""使用者設定頁面：集中帳號相關操作 (Discord 連結、變更密碼、登出、YouTube 連結) - KKBOX 已移除"""
	# 僅展示簡單按鈕，實際處理仍走原有路由
	return render_template('settings/settings.html')


@bp.route('/settings/spotify')
@login_required
def settings_spotify():
	"""Spotify 個人化設定頁 (指令開關 / 隱私 / 一起聽權限)。"""
	return render_template('settings/Spotify_settings/Spotify_setting.html')


@bp.route('/settings/discord')
@login_required
def settings_discord():
	"""管理 Discord 綁定頁：顯示目前綁定、提供重新授權與解除綁定。"""
	return render_template('settings/Discord_settings/Discord_settings.html')
