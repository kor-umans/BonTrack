from datetime import datetime
from app import db


class Invitation(db.Model):
    __tablename__ = 'invitations'

    id              = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey('organizations.id'), nullable=False)
    email           = db.Column(db.String(255), nullable=False, index=True)
    token           = db.Column(db.String(255), unique=True, nullable=False)
    invited_by      = db.Column(db.Integer, db.ForeignKey('users.id'))
    accepted        = db.Column(db.Boolean, default=False)
    expires_at      = db.Column(db.DateTime, nullable=False)
    created_at      = db.Column(db.DateTime, default=datetime.utcnow)

    inviter = db.relationship('User', foreign_keys=[invited_by])

    @property
    def is_expired(self) -> bool:
        return datetime.utcnow() > self.expires_at

    def to_dict(self) -> dict:
        return {
            'id':              self.id,
            'email':           self.email,
            'invited_by_name': self.inviter.full_name if self.inviter else None,
            'accepted':        self.accepted,
            'expires_at':      self.expires_at.isoformat(),
            'is_expired':      self.is_expired,
        }
