from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db

FREE_MONTHLY_LIMIT = 10


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id           = db.Column(db.Integer, primary_key=True)
    email        = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    first_name   = db.Column(db.String(100))
    last_name    = db.Column(db.String(100))

    # Account status
    is_verified  = db.Column(db.Boolean, default=False)
    is_active    = db.Column(db.Boolean, default=True)

    # Subscription (free / pro / business)
    tier                         = db.Column(db.String(20), default='free')
    stripe_customer_id           = db.Column(db.String(100))
    stripe_subscription_id       = db.Column(db.String(100))
    subscription_status          = db.Column(db.String(50))   # active / canceled / past_due / trialing
    subscription_period_end      = db.Column(db.DateTime)

    # Team — set when user joins a Business organization
    organization_id = db.Column(db.Integer, db.ForeignKey('organizations.id'))
    role            = db.Column(db.String(20), default='member')   # member / admin / owner

    # GDPR
    gdpr_consent      = db.Column(db.Boolean, default=False)
    gdpr_consent_date = db.Column(db.DateTime)
    deleted_at        = db.Column(db.DateTime)     # soft-delete

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def full_name(self) -> str:
        parts = [p for p in (self.first_name, self.last_name) if p]
        return ' '.join(parts) or self.email.split('@')[0]

    @property
    def has_active_subscription(self) -> bool:
        return self.subscription_status in ('active', 'trialing')

    @property
    def is_pro_or_higher(self) -> bool:
        return self.tier in ('pro', 'business') and self.has_active_subscription

    @property
    def is_business(self) -> bool:
        return self.tier == 'business' and self.has_active_subscription

    # Monthly scan count (used for Free tier enforcement)
    def monthly_scan_count(self) -> int:
        from models.receipt import Receipt
        from sqlalchemy import extract
        now = datetime.utcnow()
        return Receipt.query.filter(
            Receipt.user_id == self.id,
            extract('year',  Receipt.created_at) == now.year,
            extract('month', Receipt.created_at) == now.month,
        ).count()

    def usage_dict(self) -> dict:
        if self.tier == 'free':
            used  = self.monthly_scan_count()
            limit = FREE_MONTHLY_LIMIT
        else:
            used  = self.monthly_scan_count()
            limit = None
        return {
            'month_count':  used,
            'month_limit':  limit,
            'remaining':    (limit - used) if limit is not None else None,
            'is_at_limit':  limit is not None and used >= limit,
        }

    def to_dict(self, include_usage: bool = False) -> dict:
        d = {
            'id':                   self.id,
            'email':                self.email,
            'first_name':           self.first_name,
            'last_name':            self.last_name,
            'full_name':            self.full_name,
            'is_verified':          self.is_verified,
            'tier':                 self.tier,
            'subscription_status':  self.subscription_status,
            'subscription_period_end': (
                self.subscription_period_end.isoformat()
                if self.subscription_period_end else None
            ),
            'organization_id':  self.organization_id,
            'role':             self.role,
            'created_at':       self.created_at.isoformat() if self.created_at else None,
        }
        if include_usage:
            d['usage'] = self.usage_dict()
        return d

    def get_id(self):
        return str(self.id)
