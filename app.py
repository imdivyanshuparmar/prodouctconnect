"""
GridGuard AI — AI-Powered B2B Outreach System
================================================
Main application file: config and Flask app factory.
"""

import os
from dotenv import load_dotenv

# Load environment variables FIRST before importing any modules that use them
load_dotenv()

from flask import Flask
from sqlalchemy import inspect, text
from extensions import db, login_manager
import models


def _ensure_column(table_name, column_name, column_sql):
    inspector = inspect(db.engine)
    columns = {column["name"] for column in inspector.get_columns(table_name)}
    if column_name not in columns:
        db.session.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_sql}"))
        db.session.commit()


def _upgrade_existing_database():
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    if "campaigns" in tables:
        _ensure_column("campaigns", "execution_type", "execution_type VARCHAR(20) DEFAULT 'PRODUCTION'")
        _ensure_column("campaigns", "token_usage", "token_usage INTEGER DEFAULT 0")
        _ensure_column("campaigns", "execution_seconds", "execution_seconds FLOAT DEFAULT 0")
    if "companies" in tables:
        _ensure_column("companies", "is_selected", "is_selected BOOLEAN DEFAULT 1")


def create_app():
    app = Flask(__name__)

    app.config["SECRET_KEY"]             = os.getenv("SECRET_KEY", "dev-secret-change-me")
    app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv(
        "DATABASE_URL",
        "sqlite:///productconnect.db"
    )
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["UPLOAD_FOLDER"]          = os.path.join(os.path.dirname(__file__), "uploads")
    app.config["MAX_CONTENT_LENGTH"]     = 5 * 1024 * 1024

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"

    @login_manager.user_loader
    def load_user(user_id):
        return models.User.query.get(int(user_id))

    from routes.auth       import auth_bp
    from routes.campaign   import campaign_bp
    from routes.dashboard  import dashboard_bp
    from routes.settings   import settings_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(campaign_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(settings_bp)

    with app.app_context():
        db.create_all()
        _upgrade_existing_database()

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(debug=True)
