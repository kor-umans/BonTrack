import logging
import re
from datetime import datetime

from flask import Blueprint, request, jsonify, current_app
from flask_login import login_user, logout_user, login_required, current_user
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadSignature

from app import db, limiter
from models.user import User
from services.email_service import (
    send_verification_email, send_password_reset_email, send_welcome_email
)

logger = logging.getLogger(__name__)
auth_bp = Blueprint('auth', __name__)

_VERIFY_SALT   = 'email-verify'
_RESET_SALT    = 'password-reset'
_RESET_MAX_AGE = 3600        # 1 hour
_VERIFY_MAX_AGE = 86400 * 2  # 48 hours

# Simple email regex — enough to reject obviously malformed addresses
_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'])


def _make_token(data: dict, salt: str) -> str:
    return _serializer().dumps(data, salt=salt)


def _read_token(token: str, salt: str, max_age: int) -> dict | None:
    try:
        return _serializer().loads(token, salt=salt, max_age=max_age)
    except (SignatureExpired, BadSignature):
        return None


def _valid_email(email: str) -> bool:
    return bool(email and _EMAIL_RE.match(email) and len(email) <= 254)


# ── Register ───────────────────────────────────────────────────────────────

@auth_bp.route('/register', methods=['POST'])
@limiter.limit('5 per minute; 20 per hour')
def register():
    data     = request.get_json(force=True) or {}
    email    = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    first    = (data.get('first_name') or '').strip()[:100]
    last     = (data.get('last_name')  or '').strip()[:100]
    gdpr     = bool(data.get('gdpr_consent'))

    if not _valid_email(email):
        return jsonify({'error': 'Ongeldig e-mailadres'}), 400
    if len(password) < 8:
        return jsonify({'error': 'Wachtwoord moet minimaal 8 tekens zijn'}), 400
    if not gdpr:
        return jsonify({'error': 'GDPR toestemming is verplicht'}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'Dit e-mailadres is al in gebruik'}), 409

    user = User(
        email=email,
        first_name=first or None,
        last_name=last  or None,
        gdpr_consent=True,
        gdpr_consent_date=datetime.utcnow(),
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    token = _make_token({'user_id': user.id}, _VERIFY_SALT)
    send_verification_email(user, token)

    login_user(user, remember=True)
    return jsonify({
        'user':    user.to_dict(include_usage=True),
        'message': 'Account aangemaakt. Controleer je e-mail om je adres te bevestigen.',
    }), 201


# ── Login ──────────────────────────────────────────────────────────────────

@auth_bp.route('/login', methods=['POST'])
@limiter.limit('10 per minute; 50 per hour')
def login():
    data     = request.get_json(force=True) or {}
    email    = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    remember = bool(data.get('remember', True))

    if not _valid_email(email):
        return jsonify({'error': 'Ongeldig e-mailadres of wachtwoord'}), 401

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        return jsonify({'error': 'Ongeldig e-mailadres of wachtwoord'}), 401
    if user.deleted_at:
        return jsonify({'error': 'Dit account is verwijderd'}), 403
    if not user.is_active:
        return jsonify({'error': 'Dit account is gedeactiveerd'}), 403

    login_user(user, remember=remember)
    return jsonify({'user': user.to_dict(include_usage=True)}), 200


# ── Logout ─────────────────────────────────────────────────────────────────

@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    return jsonify({'message': 'Uitgelogd'}), 200


# ── Current user ───────────────────────────────────────────────────────────

@auth_bp.route('/me', methods=['GET'])
@login_required
def me():
    return jsonify(current_user.to_dict(include_usage=True)), 200


# ── Email verification ─────────────────────────────────────────────────────

@auth_bp.route('/verify-email', methods=['POST'])
@limiter.limit('10 per minute')
def verify_email():
    token = (request.get_json(force=True) or {}).get('token') or ''
    data  = _read_token(token, _VERIFY_SALT, _VERIFY_MAX_AGE)
    if not data:
        return jsonify({'error': 'Verificatielink is verlopen of ongeldig'}), 400

    user = User.query.get(data.get('user_id'))
    if not user:
        return jsonify({'error': 'Gebruiker niet gevonden'}), 404
    if user.is_verified:
        return jsonify({'message': 'E-mailadres is al bevestigd'}), 200

    user.is_verified = True
    db.session.commit()
    send_welcome_email(user)
    return jsonify({'message': 'E-mailadres bevestigd!'}), 200


@auth_bp.route('/resend-verification', methods=['POST'])
@login_required
@limiter.limit('3 per hour')
def resend_verification():
    if current_user.is_verified:
        return jsonify({'message': 'Al bevestigd'}), 200
    token = _make_token({'user_id': current_user.id}, _VERIFY_SALT)
    send_verification_email(current_user, token)
    return jsonify({'message': 'Verificatie-e-mail opnieuw verstuurd'}), 200


# ── Password reset ─────────────────────────────────────────────────────────

@auth_bp.route('/forgot-password', methods=['POST'])
@limiter.limit('5 per minute; 10 per hour')
def forgot_password():
    email = ((request.get_json(force=True) or {}).get('email') or '').strip().lower()
    # Always return 200 to prevent email enumeration
    if _valid_email(email):
        user = User.query.filter_by(email=email).first()
        if user and not user.deleted_at:
            token = _make_token(
                {'user_id': user.id, 'pw_hash': user.password_hash[-10:]},
                _RESET_SALT,
            )
            send_password_reset_email(user, token)
    return jsonify({'message': 'Als dit e-mailadres bekend is, ontvang je een herstel-e-mail'}), 200


@auth_bp.route('/reset-password', methods=['POST'])
@limiter.limit('10 per minute')
def reset_password():
    body     = request.get_json(force=True) or {}
    token    = body.get('token') or ''
    password = body.get('password') or ''

    if len(password) < 8:
        return jsonify({'error': 'Wachtwoord moet minimaal 8 tekens zijn'}), 400

    data = _read_token(token, _RESET_SALT, _RESET_MAX_AGE)
    if not data:
        return jsonify({'error': 'Resetlink is verlopen of ongeldig'}), 400

    user = User.query.get(data.get('user_id'))
    if not user:
        return jsonify({'error': 'Gebruiker niet gevonden'}), 404

    # Invalidate token if password already changed after token was issued
    if user.password_hash[-10:] != data.get('pw_hash'):
        return jsonify({'error': 'Resetlink is al gebruikt'}), 400

    user.set_password(password)
    db.session.commit()
    return jsonify({'message': 'Wachtwoord succesvol gewijzigd'}), 200


# ── Change password (authenticated) ───────────────────────────────────────

@auth_bp.route('/change-password', methods=['POST'])
@login_required
@limiter.limit('5 per minute')
def change_password():
    body       = request.get_json(force=True) or {}
    current_pw = body.get('current_password') or ''
    new_pw     = body.get('new_password')     or ''

    if not current_user.check_password(current_pw):
        return jsonify({'error': 'Huidig wachtwoord is onjuist'}), 401
    if len(new_pw) < 8:
        return jsonify({'error': 'Nieuw wachtwoord moet minimaal 8 tekens zijn'}), 400

    current_user.set_password(new_pw)
    db.session.commit()
    return jsonify({'message': 'Wachtwoord gewijzigd'}), 200


# ── Profile update ─────────────────────────────────────────────────────────

@auth_bp.route('/profile', methods=['PATCH'])
@login_required
def update_profile():
    body = request.get_json(force=True) or {}
    # Explicit allowlist — only these fields can be updated
    if 'first_name' in body:
        current_user.first_name = (body['first_name'] or '').strip()[:100] or None
    if 'last_name' in body:
        current_user.last_name  = (body['last_name']  or '').strip()[:100] or None
    db.session.commit()
    return jsonify({'user': current_user.to_dict()}), 200
