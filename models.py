import os
from datetime import datetime
from extensions import db


class User(db.Model):
    __tablename__ = "users"

    id            = db.Column(db.Integer, primary_key=True)
    name          = db.Column(db.String(120), nullable=False)
    email         = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

    campaigns = db.relationship("Campaign", backref="user", lazy=True)
    sender_settings = db.relationship("SenderSettings", backref="user", lazy=True, uselist=False)

    @property
    def is_authenticated(self):
        return True

    @property
    def is_active(self):
        return True

    @property
    def is_anonymous(self):
        return False

    def get_id(self):
        return str(self.id)


class Campaign(db.Model):
    __tablename__ = "campaigns"

    id                  = db.Column(db.Integer, primary_key=True)
    user_id             = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    product_description = db.Column(db.Text, nullable=False)
    product_summary     = db.Column(db.Text)
    created_at          = db.Column(db.DateTime, default=datetime.utcnow)
    execution_type      = db.Column(db.String(20), default="PRODUCTION")
    token_usage         = db.Column(db.Integer, default=0)
    execution_seconds   = db.Column(db.Float, default=0)

    companies = db.relationship("Company", backref="campaign", lazy=True)


class Company(db.Model):
    __tablename__ = "companies"

    id                  = db.Column(db.Integer, primary_key=True)
    campaign_id         = db.Column(db.Integer, db.ForeignKey("campaigns.id"), nullable=False)
    company_name        = db.Column(db.String(255))
    company_url         = db.Column(db.String(500))
    company_email       = db.Column(db.String(255))
    company_description = db.Column(db.Text)
    match_reason        = db.Column(db.Text)
    match_score         = db.Column(db.Integer, default=0)
    is_selected         = db.Column(db.Boolean, default=True)

    emails = db.relationship("Email", backref="company", lazy=True)


class Email(db.Model):
    __tablename__ = "emails"

    id         = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    subject    = db.Column(db.String(500))
    body       = db.Column(db.Text)
    status     = db.Column(db.String(20), default="pending")
    error_msg  = db.Column(db.Text)
    sent_at    = db.Column(db.DateTime)


class SenderSettings(db.Model):
    __tablename__ = "sender_settings"

    id                 = db.Column(db.Integer, primary_key=True)
    user_id            = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    sender_name        = db.Column(db.String(120))
    sender_company     = db.Column(db.String(255))
    gmail_address      = db.Column(db.String(255))
    gmail_app_password = db.Column(db.String(255))
    timezone           = db.Column(db.String(80), default="Asia/Kolkata")
    test_email         = db.Column(db.String(255))
    updated_at         = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
