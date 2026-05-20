import io
import os
import uuid
import logging
from datetime import datetime
from flask import Blueprint, request, jsonify, current_app, send_file
from flask_login import login_required, current_user

from app import db
from models.receipt import Receipt
from services.file_utils import safe_image_path
from services.ocr import run_ocr
from services.extractor import extract
from services.export import receipts_to_excel
from services.csv_export import receipts_to_csv
from services.zip_export import receipts_to_zip
from services.categorizer import categorize, categorize_from_text

try:
    from services.pdf_export import receipts_to_pdf
    _PDF_OK = True
except ImportError:
    _PDF_OK = False

logger = logging.getLogger(__name__)
receipts_bp = Blueprint('receipts', __name__)

ALLOWED_EXTENSIONS = {'jpg', 'jpeg', 'png', 'webp', 'heic', 'pdf'}
_CLAUDE_THRESHOLD = float(os.getenv('CLAUDE_FALLBACK_THRESHOLD', '0.70'))


def _allowed(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def _user_query():
    """Base receipt query scoped to the current user (or their whole org for Business tier)."""
    if current_user.is_business and current_user.organization_id:
        return Receipt.query.filter_by(organization_id=current_user.organization_id)
    return Receipt.query.filter_by(user_id=current_user.id)


def _build_export_query(month: str | None = None, category: str | None = None):
    """Return a user-scoped Receipt query with optional month and category filters."""
    query = _user_query().order_by(Receipt.date.desc())
    if month:
        try:
            year, m = map(int, month.split('-'))
            from sqlalchemy import extract as sql_extract
            query = query.filter(
                sql_extract('year',  Receipt.date) == year,
                sql_extract('month', Receipt.date) == m,
            )
        except (ValueError, AttributeError):
            pass
    if category:
        query = query.filter(Receipt.category == category)
    return query


@receipts_bp.route('/scan', methods=['POST'])
@login_required
def scan():
    """Upload image → OCR → extract → Claude fallback if needed → save draft."""
    # Enforce monthly limit for Free tier
    if current_user.tier == 'free':
        usage = current_user.usage_dict()
        if usage['is_at_limit']:
            return jsonify({
                'error':   'monthly_limit_reached',
                'message': 'Je hebt het maximale aantal bonnetjes bereikt voor de gratis versie.',
                'limit':   usage['month_limit'],
                'used':    usage['month_count'],
            }), 403

    if 'image' not in request.files:
        return jsonify({'error': 'Geen afbeelding meegestuurd'}), 400

    file = request.files['image']
    if not file.filename or not _allowed(file.filename):
        return jsonify({'error': 'Ongeldig bestandstype'}), 400

    ext = file.filename.rsplit('.', 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    save_path = os.path.join(current_app.config['UPLOAD_FOLDER'], unique_name)
    file.save(save_path)

    try:
        ocr_result = run_ocr(save_path)
        extracted = extract(ocr_result['text'], ocr_result.get('word_data'))

        # Claude vision fallback when regex extraction confidence is too low
        extraction_source = extracted.get('extraction_source', 'tesseract')
        if extracted['confidence'] < _CLAUDE_THRESHOLD and os.getenv('ANTHROPIC_API_KEY'):
            logger.info(
                'Low extraction confidence (%.2f) — trying Claude vision fallback',
                extracted['confidence'],
            )
            from services.claude_fallback import extract_with_claude
            claude_result = extract_with_claude(save_path)
            if claude_result:
                extracted = claude_result
                extraction_source = 'claude'

        # Categorize using the supplier name (fuzzy) or OCR text (keyword fallback)
        supplier = extracted.get('supplier')
        deductibility = categorize(supplier) if supplier else categorize_from_text(ocr_result['text'])

        # Override extractor's broad category with the categorizer's richer result
        category = deductibility['category']

        # Persist as draft; user confirms/edits in the UI before final save
        receipt = Receipt(
            supplier=supplier,
            amount=extracted.get('amount'),
            date=extracted.get('date'),
            btw_number=extracted.get('btw_number'),
            category=category,
            note=extracted.get('note', ''),
            image_path=unique_name,
            raw_text=ocr_result['text'],
            ocr_confidence=ocr_result['confidence'],
            user_id=current_user.id,
            organization_id=current_user.organization_id,
        )
        db.session.add(receipt)
        db.session.commit()

        return jsonify({
            **receipt.to_dict(),
            'confidence':    extracted['confidence'],
            'deductibility': deductibility,
            'usage':         current_user.usage_dict(),
        }), 201

    except Exception:
        logger.exception('Scan error')
        if os.path.exists(save_path):
            os.remove(save_path)
        return jsonify({'error': 'Scan verwerking mislukt. Probeer opnieuw.'}), 500


@receipts_bp.route('', methods=['POST'])
@login_required
def save_receipt():
    """Save or update receipt after user confirms/edits extracted data."""
    data = request.get_json(force=True)
    if not data:
        return jsonify({'error': 'Geen data'}), 400

    receipt_id = data.get('id')
    if receipt_id:
        receipt = _user_query().filter_by(id=receipt_id).first()
        if not receipt:
            return jsonify({'error': 'Bonnetje niet gevonden'}), 404
    else:
        receipt = Receipt(user_id=current_user.id, organization_id=current_user.organization_id)
        db.session.add(receipt)

    receipt.supplier = data.get('supplier') or receipt.supplier
    receipt.amount = data.get('amount') if data.get('amount') is not None else receipt.amount
    receipt.category = data.get('category') or receipt.category
    receipt.note = data.get('note', receipt.note or '')

    raw_date = data.get('date')
    if raw_date:
        try:
            from datetime import date
            receipt.date = date.fromisoformat(raw_date)
        except ValueError:
            pass

    db.session.commit()
    return jsonify(receipt.to_dict()), 200


@receipts_bp.route('', methods=['GET'])
@login_required
def list_receipts():
    """List receipts for current user, optional ?month=YYYY-MM filter."""
    month = request.args.get('month')
    query = _user_query().order_by(Receipt.date.desc(), Receipt.created_at.desc())

    if month:
        try:
            year, m = map(int, month.split('-'))
            from sqlalchemy import extract as sql_extract
            query = query.filter(
                sql_extract('year', Receipt.date) == year,
                sql_extract('month', Receipt.date) == m,
            )
        except (ValueError, AttributeError):
            pass

    receipts = query.all()
    return jsonify({'receipts': [r.to_dict() for r in receipts]}), 200


@receipts_bp.route('/<int:receipt_id>', methods=['GET'])
@login_required
def get_receipt(receipt_id):
    receipt = _user_query().filter_by(id=receipt_id).first_or_404()
    return jsonify(receipt.to_dict()), 200


@receipts_bp.route('/<int:receipt_id>', methods=['DELETE'])
@login_required
def delete_receipt(receipt_id):
    receipt = _user_query().filter_by(id=receipt_id).first_or_404()
    img_abs = safe_image_path(receipt.image_path, current_app.config['UPLOAD_FOLDER'])
    if img_abs:
        try:
            os.remove(img_abs)
        except OSError:
            pass
    db.session.delete(receipt)
    db.session.commit()
    return jsonify({'deleted': receipt_id}), 200


@receipts_bp.route('/export', methods=['GET'])
@login_required
def export_excel():
    """Download receipts as Excel (two sheets: detail + per-category summary)."""
    receipts  = [r.to_dict() for r in _build_export_query(
        request.args.get('month'), request.args.get('category')
    ).all()]
    filename  = f"bonnetjes_{datetime.now().strftime('%Y-%m-%d')}.xlsx"
    return send_file(
        io.BytesIO(receipts_to_excel(receipts)),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename,
    )


@receipts_bp.route('/export/pdf', methods=['GET'])
@login_required
def export_pdf():
    """Download receipts as PDF rapport (per-category tables + photo appendix)."""
    if not _PDF_OK:
        return jsonify({'error': 'fpdf2 not installed — run: pip install fpdf2'}), 501

    month    = request.args.get('month', '')
    category = request.args.get('category', '')
    receipts = [r.to_export_dict() for r in _build_export_query(month, category).all()]
    period   = month or ''
    pdf_bytes = receipts_to_pdf(receipts, current_app.config['UPLOAD_FOLDER'], period)
    filename  = f"bonnetjes_{datetime.now().strftime('%Y-%m-%d')}.pdf"
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=filename,
    )


@receipts_bp.route('/export/csv', methods=['GET'])
@login_required
def export_csv():
    """Download receipts as CSV (Exact / Yuki compatible)."""
    receipts = [r.to_dict() for r in _build_export_query(
        request.args.get('month'), request.args.get('category')
    ).all()]
    filename = f"bonnetjes_{datetime.now().strftime('%Y-%m-%d')}.csv"
    return send_file(
        io.BytesIO(receipts_to_csv(receipts)),
        mimetype='text/csv; charset=utf-8',
        as_attachment=True,
        download_name=filename,
    )


@receipts_bp.route('/export/zip', methods=['GET'])
@login_required
def export_zip():
    """Download everything: Excel + CSV + original photos in a ZIP archive."""
    receipts  = [r.to_export_dict() for r in _build_export_query(
        request.args.get('month'), request.args.get('category')
    ).all()]
    zip_bytes = receipts_to_zip(receipts, current_app.config['UPLOAD_FOLDER'])
    filename  = f"bontrack_backup_{datetime.now().strftime('%Y-%m-%d')}.zip"
    return send_file(
        io.BytesIO(zip_bytes),
        mimetype='application/zip',
        as_attachment=True,
        download_name=filename,
    )


@receipts_bp.route('/categorize', methods=['GET'])
@login_required
def categorize_supplier():
    """
    Live categorization for the frontend supplier field.
    GET /api/receipts/categorize?supplier=Shell
    """
    supplier = request.args.get('supplier', '').strip()
    if not supplier:
        return jsonify({'error': 'supplier parameter required'}), 400
    return jsonify(categorize(supplier)), 200
