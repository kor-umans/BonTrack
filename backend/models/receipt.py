from datetime import datetime, date
from app import db


class Receipt(db.Model):
    __tablename__ = 'receipts'

    id             = db.Column(db.Integer, primary_key=True)
    supplier       = db.Column(db.String(255))
    amount         = db.Column(db.Numeric(10, 2))
    date           = db.Column(db.Date, default=date.today)
    category       = db.Column(db.String(100))
    btw_number     = db.Column(db.String(20))
    note           = db.Column(db.Text)
    image_path     = db.Column(db.String(512))
    raw_text       = db.Column(db.Text)
    ocr_confidence = db.Column(db.Float)
    created_at     = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at     = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Ownership — nullable so pre-auth records aren't broken
    # Migration required for existing DB:
    #   ALTER TABLE receipts ADD COLUMN user_id INTEGER REFERENCES users(id);
    #   ALTER TABLE receipts ADD COLUMN organization_id INTEGER REFERENCES organizations(id);
    user_id         = db.Column(db.Integer, db.ForeignKey('users.id'),         nullable=True)
    organization_id = db.Column(db.Integer, db.ForeignKey('organizations.id'), nullable=True)

    def to_dict(self) -> dict:
        return {
            'id':           self.id,
            'supplier':     self.supplier,
            'amount':       float(self.amount) if self.amount is not None else None,
            'date':         self.date.isoformat() if self.date else None,
            'category':     self.category,
            'btw_number':   self.btw_number,
            'note':         self.note,
            'has_image':    bool(self.image_path),   # boolean only — path stays server-side
            'confidence':   self.ocr_confidence,
            'created_at':   self.created_at.isoformat() if self.created_at else None,
        }

    def to_export_dict(self) -> dict:
        """Full dict including image_path — only for server-side export services."""
        return {**self.to_dict(), 'image_path': self.image_path}
