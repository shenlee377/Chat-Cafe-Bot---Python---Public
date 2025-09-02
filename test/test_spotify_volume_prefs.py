#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最小測試：/spotify/prefs/volume 偏好儲存/讀取"""

from flask import Flask


class FakeCol:
    """簡易 Mongo 集合替身，支援 find_one 與 update_one（含巢狀 $set）"""
    def __init__(self):
        self.docs = {}

    def find_one(self, filter, projection=None):
        uid = (filter or {}).get('user_id')
        doc = self.docs.get(uid)
        if not doc:
            return None
        if projection:
            proj_doc = {}
            for k, v in projection.items():
                if v and k in doc:
                    proj_doc[k] = doc[k]
            return proj_doc or {}
        return doc

    def update_one(self, filter, update, upsert=False):
        uid = (filter or {}).get('user_id')
        doc = self.docs.get(uid) or {'user_id': uid}
        # 處理 $set（含巢狀鍵，如 'spotify_panel.volume_percent'）
        for key, value in (update.get('$set') or {}).items():
            parts = key.split('.')
            cur = doc
            for part in parts[:-1]:
                if part not in cur or not isinstance(cur.get(part), dict):
                    cur[part] = {}
                cur = cur[part]
            cur[parts[-1]] = value
        # 僅在插入時設定 $setOnInsert
        if upsert and uid not in self.docs:
            for key, value in (update.get('$setOnInsert') or {}).items():
                doc.setdefault(key, value)
        self.docs[uid] = doc
        class Result:
            matched_count = 1
            upserted_id = None
        return Result()


def create_app_with_spotify(fake_col):
    # 延後匯入以便替換模組層級依賴
    from web.routes import spotify_auth as spa
    app = Flask(__name__)
    app.secret_key = 'test-secret'
    # 替換偏好集合取得函式為假集合
    spa._prefs_col = lambda: fake_col
    app.register_blueprint(spa.bp)
    return app


def test_volume_prefs_get_default_then_save_and_get_again():
    fake = FakeCol()
    app = create_app_with_spotify(fake)

    with app.test_client() as client:
        # 模擬登入
        with client.session_transaction() as sess:
            sess['user_id'] = 'u_test'

        # 初次 GET 應回 None
        r1 = client.get('/spotify/prefs/volume')
        assert r1.status_code == 200
        assert r1.is_json
        assert r1.get_json().get('volume_percent', 'missing') is None

        # POST 儲存音量
        r2 = client.post('/spotify/prefs/volume', json={'volume_percent': 65})
        assert r2.status_code == 200
        assert r2.is_json and r2.get_json().get('ok') is True

        # 再次 GET 應回 65
        r3 = client.get('/spotify/prefs/volume')
        assert r3.status_code == 200
        assert r3.is_json
        assert r3.get_json().get('volume_percent') == 65


def test_volume_prefs_missing_body_returns_400():
    fake = FakeCol()
    app = create_app_with_spotify(fake)
    with app.test_client() as client:
        # 模擬登入
        with client.session_transaction() as sess:
            sess['user_id'] = 'u_test2'

        r = client.post('/spotify/prefs/volume', json={})
        assert r.status_code == 400
        assert r.is_json
        assert r.get_json().get('error') == 'MISSING_VOLUME'
