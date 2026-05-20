from datetime import datetime
from app import db


class Organization(db.Model):
    __tablename__ = 'organizations'

    id   = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)

    # owner FK uses use_alter to break the circular dependency with users table
    owner_id = db.Column(
        db.Integer,
        db.ForeignKey('users.id', use_alter=True, name='fk_org_owner_id'),
    )

    stripe_customer_id     = db.Column(db.String(100))
    stripe_subscription_id = db.Column(db.String(100))
    subscription_status    = db.Column(db.String(50))
    subscription_period_end = db.Column(db.DateTime)

    max_members = db.Column(db.Integer, default=10)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

    # relationships
    members     = db.relationship('User', foreign_keys='User.organization_id',
                                  backref='organization', lazy='dynamic')
    invitations = db.relationship('Invitation', backref='organization', lazy='dynamic')

    def to_dict(self) -> dict:
        return {
            'id':                   self.id,
            'name':                 self.name,
            'owner_id':             self.owner_id,
            'subscription_status':  self.subscription_status,
            'max_members':          self.max_members,
            'member_count':         self.members.count(),
        }
