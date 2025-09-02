from flask import Blueprint, current_app, Response
import os

bp = Blueprint('pwa', __name__)

# Display names shown by launchers / install banners
APP_NAME = "「咖啡廳的服務生！」網站"  # Keep consistent with site branding
SHORT_NAME = "咖啡廳服務生"            # Short name (<=12 chars ideal on some platforms)
MANIFEST_VERSION = "3"  # Bump to refresh cached manifest/icons on devices

@bp.route('/manifest.webmanifest')
def manifest():
    """Return the Web App Manifest dynamically."""
    # Add a version query string so iOS / Android refresh the icon (some launchers cache aggressively)
    ver = f"?v={MANIFEST_VERSION}"
    icon_src = f"/static/img/main_visual.png{ver}"
    icons = [
        # Enhanced icon sizes for better iPad and device support
        {"src": icon_src, "sizes": "1024x1024", "type": "image/png", "purpose": "any"},  # iPad Pro, iOS App Store
        {"src": icon_src, "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        {"src": icon_src, "sizes": "384x384", "type": "image/png", "purpose": "any"},
        {"src": icon_src, "sizes": "256x256", "type": "image/png", "purpose": "any"},
        {"src": icon_src, "sizes": "192x192", "type": "image/png", "purpose": "any"},  # Android Chrome minimum
        {"src": icon_src, "sizes": "180x180", "type": "image/png", "purpose": "any"},  # iOS home screen
        {"src": icon_src, "sizes": "167x167", "type": "image/png", "purpose": "any"},  # iPad Pro
        {"src": icon_src, "sizes": "152x152", "type": "image/png", "purpose": "any"},  # iPad retina
        {"src": icon_src, "sizes": "144x144", "type": "image/png", "purpose": "any"},  # Windows tiles
        {"src": icon_src, "sizes": "128x128", "type": "image/png", "purpose": "any"},
        {"src": icon_src, "sizes": "120x120", "type": "image/png", "purpose": "any"},  # iPhone retina
        {"src": icon_src, "sizes": "96x96", "type": "image/png", "purpose": "any"},
        {"src": icon_src, "sizes": "76x76", "type": "image/png", "purpose": "any"},   # iPad non-retina
        {"src": icon_src, "sizes": "72x72", "type": "image/png", "purpose": "any"},
        {"src": icon_src, "sizes": "60x60", "type": "image/png", "purpose": "any"},   # iPhone non-retina
        {"src": icon_src, "sizes": "57x57", "type": "image/png", "purpose": "any"},   # iPhone original
    ]
    data = {
        "name": APP_NAME,
        "short_name": SHORT_NAME,
        "id": "/",
        "start_url": "/?source=pwa",
        "scope": "/",
        "display": "standalone",
        "display_override": ["standalone", "minimal-ui", "browser"],  # Fallback display modes
        "background_color": "#23272a",
        "theme_color": "#23272a",
        "lang": "zh-TW",
        "description": "Discord 管理面板 / 學習筆記 / 分析儀表板",
        "icons": icons,
        "orientation": "any",  # Allow any orientation for better tablet support
        "prefer_related_applications": False,
        "categories": ["productivity", "utilities", "social"],
        "screenshots": [  # Enhanced for better app store presentation
            {
                "src": icon_src,
                "sizes": "1024x1024", 
                "type": "image/png",
                "form_factor": "wide",
                "label": "Discord 管理面板主畫面"
            }
        ],
        "shortcuts": [
            {"name": "儀表板", "short_name": "Dashboard", "url": "/index", "icons": icons[:1]},
            {"name": "筆記", "short_name": "Notes", "url": "/notes/public", "icons": icons[:1]},
            {"name": "Spotify", "short_name": "Spotify", "url": "/spotify/panel", "icons": icons[:1]},
        ],
        # Enhanced iPad and tablet support
        "related_applications": [],
        "iarc_rating_id": "",
        "edge_side_panel": {"preferred_width": 400}  # Edge browser side panel support
    }
    return Response(current_app.json.dumps(data, ensure_ascii=False), mimetype='application/manifest+json')

@bp.route('/sw.js')
def service_worker():
    """Serve the service worker with correct MIME so scope=/ works."""
    static_path = os.path.join(current_app.static_folder, 'js', 'sw.js')
    try:
        with open(static_path, 'r', encoding='utf-8') as f:
            code = f.read()
    except Exception:
        code = '// sw.js missing'
    return Response(code, mimetype='application/javascript')
