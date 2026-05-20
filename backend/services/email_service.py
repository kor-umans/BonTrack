"""
Transactional emails for BonTrack.
Requires MAIL_SERVER / MAIL_USERNAME / MAIL_PASSWORD in .env.
"""
import logging
from flask import current_app
from flask_mail import Message
from app import mail

logger = logging.getLogger(__name__)

APP_NAME = 'BonTrack'


def _send(subject: str, recipients: list[str], body: str):
    """Send a plain-text email; swallow errors so they don't break the request."""
    try:
        msg = Message(
            subject=f'[{APP_NAME}] {subject}',
            recipients=recipients,
            body=body,
        )
        mail.send(msg)
    except Exception as exc:
        logger.warning('Email send failed: %s', exc)


# ── Verification ───────────────────────────────────────────────────────────

def send_verification_email(user, token: str):
    base = current_app.config.get('APP_URL', 'http://localhost:5000')
    link = f'{base}/auth.html?verify={token}'
    _send(
        subject='Bevestig je e-mailadres',
        recipients=[user.email],
        body=(
            f'Hallo {user.full_name},\n\n'
            f'Welkom bij {APP_NAME}! Klik op de link hieronder om je e-mailadres te bevestigen:\n\n'
            f'{link}\n\n'
            f'De link is 24 uur geldig.\n\n'
            f'Met vriendelijke groet,\nHet {APP_NAME} team'
        ),
    )


# ── Password reset ─────────────────────────────────────────────────────────

def send_password_reset_email(user, token: str):
    base = current_app.config.get('APP_URL', 'http://localhost:5000')
    link = f'{base}/auth.html?reset={token}'
    _send(
        subject='Wachtwoord opnieuw instellen',
        recipients=[user.email],
        body=(
            f'Hallo {user.full_name},\n\n'
            f'Je hebt een aanvraag ingediend om je wachtwoord opnieuw in te stellen.\n\n'
            f'Klik op de link hieronder (geldig 1 uur):\n\n'
            f'{link}\n\n'
            f'Heb je dit niet aangevraagd? Dan kun je deze e-mail negeren.\n\n'
            f'Met vriendelijke groet,\nHet {APP_NAME} team'
        ),
    )


# ── Welcome ────────────────────────────────────────────────────────────────

def send_welcome_email(user):
    _send(
        subject='Je account is geactiveerd',
        recipients=[user.email],
        body=(
            f'Hallo {user.full_name},\n\n'
            f'Je e-mailadres is bevestigd en je {APP_NAME} account is actief.\n\n'
            f'Je kunt nu bonnetjes scannen en beheren.\n\n'
            f'Met vriendelijke groet,\nHet {APP_NAME} team'
        ),
    )


# ── Team invitation ────────────────────────────────────────────────────────

def send_invite_email(email: str, org_name: str, inviter_name: str, token: str):
    base = current_app.config.get('APP_URL', 'http://localhost:5000')
    link = f'{base}/auth.html?invite={token}'
    _send(
        subject=f'Uitnodiging voor {org_name} op {APP_NAME}',
        recipients=[email],
        body=(
            f'Hallo,\n\n'
            f'{inviter_name} heeft je uitgenodigd om deel te nemen aan '
            f'{org_name} op {APP_NAME}.\n\n'
            f'Klik op de link hieronder om de uitnodiging te accepteren:\n\n'
            f'{link}\n\n'
            f'De uitnodiging verloopt na 7 dagen.\n\n'
            f'Met vriendelijke groet,\nHet {APP_NAME} team'
        ),
    )
