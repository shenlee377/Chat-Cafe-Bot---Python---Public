from flask import Blueprint, render_template

bp = Blueprint('policy', __name__)

@bp.route('/terms-of-service')
def terms_of_service():
    """顯示服務條款頁面"""
    return render_template('Policy & Rules/terms_of_service.html')

@bp.route('/privacy-policy')
def privacy_policy():
    """顯示隱私權政策頁面"""
    return render_template('Policy & Rules/privacy_policy.html')