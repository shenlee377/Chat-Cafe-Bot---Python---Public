from flask import Blueprint, jsonify
import time
import os

bp = Blueprint('debug_mongo', __name__, url_prefix='/debug')

@bp.route('/mongo')
def debug_mongo():
    start = time.time()
    info = {
        'enabled': True,
        'uri_set': bool(os.getenv('MONGODB_URI')),
    }
    try:
        from web.db_mongo import get_mongo_client, get_note_db
        client = get_mongo_client()
        client.admin.command('ping')
        db = get_note_db()
        info.update({
            'ping': 'ok',
            'db_name': db.name,
            'collections': sorted(db.list_collection_names()),
        })
    except Exception as e:
        info['error'] = str(e)
    info['elapsed_ms'] = round((time.time()-start)*1000,2)
    return jsonify(info)
