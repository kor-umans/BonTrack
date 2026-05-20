"""
Stripe integration for BonTrack subscriptions.
Requires STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET,
STRIPE_PRO_PRICE_ID, STRIPE_BUSINESS_PRICE_ID in .env.
"""
import logging
import os
import stripe

logger = logging.getLogger(__name__)

stripe.api_key = os.getenv('STRIPE_SECRET_KEY', '')

PLANS = {
    'pro': {
        'name':     'BonTrack Pro',
        'price':    12.00,
        'currency': 'EUR',
        'features': ['Onbeperkte scans', 'PDF/Excel/CSV export', 'Prioriteitsondersteuning'],
        'price_id': os.getenv('STRIPE_PRO_PRICE_ID', ''),
    },
    'business': {
        'name':     'BonTrack Business',
        'price':    25.00,
        'currency': 'EUR',
        'features': ['Alles van Pro', 'Tot 10 teamleden', 'Gedeelde bonnetjes', 'Admin panel'],
        'price_id': os.getenv('STRIPE_BUSINESS_PRICE_ID', ''),
    },
}


# ── Customer management ────────────────────────────────────────────────────

def get_or_create_customer(user) -> str:
    """Return existing Stripe customer ID or create one."""
    if user.stripe_customer_id:
        return user.stripe_customer_id
    customer = stripe.Customer.create(
        email=user.email,
        name=user.full_name,
        metadata={'user_id': str(user.id)},
    )
    user.stripe_customer_id = customer.id
    from app import db
    db.session.commit()
    return customer.id


# ── Checkout session ───────────────────────────────────────────────────────

def create_checkout_session(user, tier: str, success_url: str, cancel_url: str) -> str:
    """Create a Stripe Checkout session and return the hosted URL."""
    plan = PLANS.get(tier)
    if not plan or not plan['price_id']:
        raise ValueError(f'Unknown tier or missing price ID: {tier}')

    customer_id = get_or_create_customer(user)
    session = stripe.checkout.Session.create(
        customer=customer_id,
        payment_method_types=['card'],
        mode='subscription',
        line_items=[{'price': plan['price_id'], 'quantity': 1}],
        success_url=success_url,
        cancel_url=cancel_url,
        metadata={'user_id': str(user.id), 'tier': tier},
        subscription_data={'metadata': {'user_id': str(user.id), 'tier': tier}},
        allow_promotion_codes=True,
    )
    return session.url


# ── Customer portal ────────────────────────────────────────────────────────

def create_portal_session(user, return_url: str) -> str:
    """Create a Stripe Customer Portal session and return the URL."""
    customer_id = get_or_create_customer(user)
    session = stripe.billing_portal.Session.create(
        customer=customer_id,
        return_url=return_url,
    )
    return session.url


# ── Webhook event processing ───────────────────────────────────────────────

def construct_event(payload: bytes, sig: str) -> stripe.Event:
    secret = os.getenv('STRIPE_WEBHOOK_SECRET', '')
    return stripe.Webhook.construct_event(payload, sig, secret)


def process_webhook_event(event: stripe.Event):
    """Update user subscription state based on Stripe events."""
    from app import db
    from models.user import User
    from models.organization import Organization

    etype = event['type']
    data  = event['data']['object']

    logger.info('Stripe webhook: %s', etype)

    if etype in ('customer.subscription.created',
                 'customer.subscription.updated',
                 'customer.subscription.deleted'):
        _handle_subscription_change(data, db)

    elif etype == 'invoice.payment_failed':
        customer_id = data.get('customer')
        user = User.query.filter_by(stripe_customer_id=customer_id).first()
        if user:
            user.subscription_status = 'past_due'
            db.session.commit()


def _handle_subscription_change(sub, db):
    from models.user import User
    from models.organization import Organization
    from datetime import datetime

    customer_id = sub.get('customer')
    user = User.query.filter_by(stripe_customer_id=customer_id).first()
    if not user:
        logger.warning('No user found for Stripe customer %s', customer_id)
        return

    status = sub.get('status')          # active / canceled / past_due / trialing
    tier   = sub.get('metadata', {}).get('tier', 'pro')
    period_end = sub.get('current_period_end')

    user.stripe_subscription_id  = sub.get('id')
    user.subscription_status     = status
    user.subscription_period_end = (
        datetime.utcfromtimestamp(period_end) if period_end else None
    )

    if status in ('active', 'trialing'):
        user.tier = tier
        if tier == 'business' and not user.organization_id:
            # Auto-create an organization for new Business subscribers
            org = Organization(
                name=f"{user.full_name}'s Bedrijf",
                owner_id=user.id,
                stripe_subscription_id=sub.get('id'),
                subscription_status=status,
            )
            db.session.add(org)
            db.session.flush()
            user.organization_id = org.id
            user.role = 'owner'
    else:
        # Canceled or past_due: downgrade to free
        user.tier = 'free'

    db.session.commit()
