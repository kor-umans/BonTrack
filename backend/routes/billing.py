import logging
import os

from flask import Blueprint, request, jsonify, current_app
from flask_login import login_required, current_user

from services.stripe_service import (
    PLANS, create_checkout_session, create_portal_session,
    construct_event, process_webhook_event,
)

logger = logging.getLogger(__name__)
billing_bp = Blueprint('billing', __name__)


# ── Plans (public) ─────────────────────────────────────────────────────────

@billing_bp.route('/plans', methods=['GET'])
def plans():
    public_plans = {
        'free': {
            'name':     'BonTrack Free',
            'price':    0,
            'currency': 'EUR',
            'features': ['10 scans per maand', 'Excel & CSV export', 'Basis OCR'],
        },
        **{
            tier: {k: v for k, v in info.items() if k != 'price_id'}
            for tier, info in PLANS.items()
        },
    }
    return jsonify(public_plans), 200


# ── Stripe Checkout ────────────────────────────────────────────────────────

@billing_bp.route('/checkout', methods=['POST'])
@login_required
def checkout():
    tier = (request.get_json(force=True) or {}).get('tier', '')
    if tier not in PLANS:
        return jsonify({'error': 'Ongeldig abonnement'}), 400

    base = current_app.config.get('APP_URL', 'http://localhost:5000')
    try:
        url = create_checkout_session(
            user=current_user,
            tier=tier,
            success_url=f'{base}/?billing_success=1',
            cancel_url=f'{base}/',
        )
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception:
        logger.exception('Stripe checkout error')
        return jsonify({'error': 'Kan betaalpagina niet aanmaken'}), 500

    return jsonify({'url': url}), 200


# ── Stripe Customer Portal ─────────────────────────────────────────────────

@billing_bp.route('/portal', methods=['POST'])
@login_required
def portal():
    base = current_app.config.get('APP_URL', 'http://localhost:5000')
    try:
        url = create_portal_session(current_user, return_url=base)
    except Exception:
        logger.exception('Stripe portal error')
        return jsonify({'error': 'Kan abonnementspagina niet openen'}), 500

    return jsonify({'url': url}), 200


# ── Subscription status ────────────────────────────────────────────────────

@billing_bp.route('/status', methods=['GET'])
@login_required
def status():
    return jsonify({
        'tier':                current_user.tier,
        'subscription_status': current_user.subscription_status,
        'period_end':          (
            current_user.subscription_period_end.isoformat()
            if current_user.subscription_period_end else None
        ),
        'usage': current_user.usage_dict(),
    }), 200


# ── Stripe Webhook (no auth — verified via Stripe signature) ───────────────

@billing_bp.route('/webhook', methods=['POST'])
def webhook():
    payload = request.get_data()
    sig     = request.headers.get('Stripe-Signature', '')
    secret  = os.getenv('STRIPE_WEBHOOK_SECRET', '')

    if not secret:
        # In production this is a hard error — never process unsigned events
        if os.getenv('FLASK_ENV') == 'production':
            logger.error('STRIPE_WEBHOOK_SECRET not configured — rejecting webhook')
            return jsonify({'error': 'Webhook not configured'}), 400
        # Dev/test: log loudly but allow through so local testing works
        logger.warning('STRIPE_WEBHOOK_SECRET not set — skipping signature check (dev only)')
    else:
        try:
            event = construct_event(payload, sig)
        except Exception as e:
            logger.warning('Webhook signature verification failed: %s', e)
            return jsonify({'error': 'Invalid signature'}), 400

        try:
            process_webhook_event(event)
        except Exception:
            logger.exception('Webhook processing error')
            return jsonify({'error': 'Processing error'}), 500

    return jsonify({'received': True}), 200
