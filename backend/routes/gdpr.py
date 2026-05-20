"""
GDPR endpoints — data export and account deletion.
Both require authentication.
"""
import io
import json
import logging
import os
import zipfile
from datetime import datetime

from flask import Blueprint, jsonify, current_app, send_file
from flask_login import login_required, current_user, logout_user

from app import db
from models.receipt import Receipt
from services.csv_export import receipts_to_csv
from services.export import receipts_to_excel
from services.file_utils import safe_image_path

logger = logging.getLogger(__name__)
gdpr_bp = Blueprint('gdpr', __name__)


# ── Data export ────────────────────────────────────────────────────────────

@gdpr_bp.route('/export', methods=['GET'])
@login_required
def export_data():
    """Download a ZIP archive with all personal data for this account."""
    receipts = Receipt.query.filter_by(user_id=current_user.id).all()
    receipt_dicts = [r.to_dict() for r in receipts]
    upload_folder = current_app.config['UPLOAD_FOLDER']

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        # 1. User profile JSON
        user_data = current_user.to_dict()
        user_data['gdpr_consent']      = current_user.gdpr_consent
        user_data['gdpr_consent_date'] = (
            current_user.gdpr_consent_date.isoformat()
            if current_user.gdpr_consent_date else None
        )
        zf.writestr('bontrack_export/profiel.json',
                    json.dumps(user_data, ensure_ascii=False, indent=2))

        # 2. Receipts JSON
        zf.writestr('bontrack_export/bonnetjes.json',
                    json.dumps(receipt_dicts, ensure_ascii=False, indent=2))

        # 3. Receipts Excel
        if receipt_dicts:
            zf.writestr('bontrack_export/bonnetjes.xlsx',
                        receipts_to_excel(receipt_dicts))

        # 4. Receipts CSV
        if receipt_dicts:
            zf.writestr('bontrack_export/bonnetjes.csv',
                        receipts_to_csv(receipt_dicts))

        # 5. Receipt images
        for r in receipts:
            img_abs = safe_image_path(r.image_path, upload_folder)
            if img_abs:
                zf.write(img_abs, f'bontrack_export/fotos/{os.path.basename(r.image_path)}')

        # 6. README
        readme = (
            'BonTrack — GDPR Gegevensexport\n'
            '================================\n\n'
            f'Exportdatum: {datetime.utcnow().strftime("%Y-%m-%d %H:%M")} UTC\n'
            f'E-mailadres: {current_user.email}\n\n'
            'Inhoud:\n'
            '  profiel.json     — Uw accountgegevens\n'
            '  bonnetjes.json   — Al uw bonnetjes (JSON formaat)\n'
            '  bonnetjes.xlsx   — Al uw bonnetjes (Excel formaat)\n'
            '  bonnetjes.csv    — Al uw bonnetjes (CSV formaat)\n'
            '  fotos/           — Originele bonnetje-afbeeldingen\n\n'
            'Voor vragen: privacy@bontrack.be\n'
        )
        zf.writestr('bontrack_export/README.txt', readme)

    filename = f'bontrack_export_{datetime.utcnow().strftime("%Y-%m-%d")}.zip'
    return send_file(
        io.BytesIO(buf.getvalue()),
        mimetype='application/zip',
        as_attachment=True,
        download_name=filename,
    )


# ── Account deletion ───────────────────────────────────────────────────────

@gdpr_bp.route('/account', methods=['DELETE'])
@login_required
def delete_account():
    """
    Anonymise the account and delete personal data.
    Financial records (amounts/dates/categories) are retained for tax compliance
    (Belgian law: 7-year retention period for accounting records).
    """
    body     = current_app.extensions.get('json', {})
    password = (current_app.request_class.get_json(current_app._get_current_object())
                or {}).get('password', '')

    # Re-read from request in route context
    from flask import request as r
    password = (r.get_json(force=True) or {}).get('password', '')

    if not current_user.check_password(password):
        return jsonify({'error': 'Wachtwoord onjuist — bevestig uw wachtwoord om uw account te verwijderen'}), 401

    uid           = current_user.id
    upload_folder = current_app.config['UPLOAD_FOLDER']

    # 1. Anonymise personal fields on the user record
    current_user.email             = f'deleted_{uid}@bontrack.deleted'
    current_user.password_hash     = 'deleted'
    current_user.first_name        = None
    current_user.last_name         = None
    current_user.stripe_customer_id     = None
    current_user.stripe_subscription_id = None
    current_user.subscription_status    = None
    current_user.organization_id        = None
    current_user.is_active         = False
    current_user.deleted_at        = datetime.utcnow()

    # 2. Anonymise receipts — keep amounts/dates/categories, clear personal fields
    receipts = Receipt.query.filter_by(user_id=uid).all()
    for receipt in receipts:
        # Delete image file
        img_abs = safe_image_path(receipt.image_path, upload_folder)
        if img_abs:
            try:
                os.remove(img_abs)
            except OSError:
                pass
        receipt.supplier   = '[verwijderd]'
        receipt.note       = None
        receipt.btw_number = None
        receipt.raw_text   = None
        receipt.image_path = None

    db.session.commit()
    logout_user()

    return jsonify({
        'message': (
            'Uw account is verwijderd. Financiële gegevens worden bewaard '
            'conform de Belgische boekhoudwetgeving (7 jaar).'
        )
    }), 200
