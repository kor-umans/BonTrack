import secrets
import logging
from datetime import datetime, timedelta

from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user

from app import db
from models.user import User
from models.organization import Organization
from models.invitation import Invitation
from services.email_service import send_invite_email

logger = logging.getLogger(__name__)
team_bp = Blueprint('team', __name__)


def _require_business(func):
    """Decorator: 403 if user is not on Business tier."""
    from functools import wraps
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not current_user.is_business or not current_user.organization_id:
            return jsonify({'error': 'Business abonnement vereist'}), 403
        return func(*args, **kwargs)
    return wrapper


def _require_admin(func):
    """Decorator: 403 if user is not org admin/owner."""
    from functools import wraps
    @wraps(func)
    def wrapper(*args, **kwargs):
        if current_user.role not in ('admin', 'owner'):
            return jsonify({'error': 'Beheerderrechten vereist'}), 403
        return func(*args, **kwargs)
    return wrapper


# ── Team overview ──────────────────────────────────────────────────────────

@team_bp.route('', methods=['GET'])
@login_required
@_require_business
def team_info():
    org = Organization.query.get(current_user.organization_id)
    members = [{
        'id':         u.id,
        'full_name':  u.full_name,
        'email':      u.email,
        'role':       u.role,
        'joined_at':  u.created_at.isoformat() if u.created_at else None,
        'is_current': u.id == current_user.id,
    } for u in org.members.filter_by(deleted_at=None).all()]

    pending = [i.to_dict() for i in
               org.invitations.filter_by(accepted=False).all()
               if not i.is_expired]

    return jsonify({
        'organization': org.to_dict(),
        'members':     members,
        'invitations': pending,
        'can_invite':  org.members.count() < org.max_members,
    }), 200


# ── Invite member ──────────────────────────────────────────────────────────

@team_bp.route('/invite', methods=['POST'])
@login_required
@_require_business
@_require_admin
def invite():
    email = ((request.get_json(force=True) or {}).get('email') or '').strip().lower()
    if not email:
        return jsonify({'error': 'E-mailadres is verplicht'}), 400

    org = Organization.query.get(current_user.organization_id)
    if org.members.count() >= org.max_members:
        return jsonify({'error': f'Maximum van {org.max_members} leden bereikt'}), 403

    # Check if already a member
    if User.query.filter_by(email=email, organization_id=org.id).first():
        return jsonify({'error': 'Dit e-mailadres is al lid van je team'}), 409

    # Revoke existing pending invite for same email
    Invitation.query.filter_by(
        organization_id=org.id, email=email, accepted=False
    ).delete()

    invite = Invitation(
        organization_id=org.id,
        email=email,
        token=secrets.token_urlsafe(32),
        invited_by=current_user.id,
        expires_at=datetime.utcnow() + timedelta(days=7),
    )
    db.session.add(invite)
    db.session.commit()

    send_invite_email(email, org.name, current_user.full_name, invite.token)
    return jsonify({'message': f'Uitnodiging verstuurd naar {email}'}), 201


# ── Accept invitation ──────────────────────────────────────────────────────

@team_bp.route('/join', methods=['GET'])
def join_team():
    token = request.args.get('token', '')
    invite = Invitation.query.filter_by(token=token, accepted=False).first()
    if not invite or invite.is_expired:
        return jsonify({'error': 'Uitnodiging is verlopen of ongeldig'}), 400

    user = User.query.filter_by(email=invite.email, deleted_at=None).first()
    if not user:
        # Only expose the invited email — not org details or other invite fields
        return jsonify({
            'invite':  {'email': invite.email},
            'action':  'register',
            'message': 'Maak een account aan om de uitnodiging te accepteren',
        }), 200

    invite.accepted = True
    user.organization_id = invite.organization_id
    user.role = 'member'
    db.session.commit()
    return jsonify({'message': 'Je bent toegevoegd aan het team!', 'action': 'login'}), 200


# ── Remove member ──────────────────────────────────────────────────────────

@team_bp.route('/members/<int:user_id>', methods=['DELETE'])
@login_required
@_require_business
@_require_admin
def remove_member(user_id: int):
    if user_id == current_user.id:
        return jsonify({'error': 'Je kunt jezelf niet verwijderen'}), 400

    user = User.query.filter_by(id=user_id,
                                organization_id=current_user.organization_id).first()
    if not user:
        return jsonify({'error': 'Lid niet gevonden in je team'}), 404

    user.organization_id = None
    user.role            = 'member'
    user.tier            = 'free'
    user.subscription_status = None
    db.session.commit()
    return jsonify({'message': f'{user.full_name} verwijderd uit het team'}), 200


# ── Update org name ────────────────────────────────────────────────────────

@team_bp.route('/organization', methods=['PATCH'])
@login_required
@_require_business
@_require_admin
def update_org():
    name = ((request.get_json(force=True) or {}).get('name') or '').strip()[:255]
    if not name:
        return jsonify({'error': 'Naam is verplicht'}), 400
    if len(name) < 2:
        return jsonify({'error': 'Naam moet minimaal 2 tekens zijn'}), 400
    org = Organization.query.get(current_user.organization_id)
    org.name = name
    db.session.commit()
    return jsonify({'organization': org.to_dict()}), 200
