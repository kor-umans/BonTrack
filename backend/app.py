import os
from datetime import timedelta
from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_mail import Mail
from dotenv import load_dotenv

load_dotenv()

db           = SQLAlchemy()
login_manager = LoginManager()
mail         = Mail()

# Limiter is initialised lazily inside create_app(); routes import this object.
try:
    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address
    limiter = Limiter(key_func=get_remote_address, default_limits=[], storage_uri='memory://')
    _LIMITER_OK = True
except ImportError:
    # flask-limiter not installed (e.g. Windows dev without it) — use a no-op stub
    class _NoopLimiter:
        def limit(self, *a, **kw):
            return lambda f: f
        def init_app(self, app):
            pass
    limiter = _NoopLimiter()
    _LIMITER_OK = False


def _database_url() -> str:
    """Return SQLAlchemy-compatible DB URL. Render uses postgres://, SQLAlchemy needs postgresql://."""
    url = os.getenv('DATABASE_URL', 'postgresql://bontrack:bontrack@localhost:5432/bontrack')
    if url.startswith('postgres://'):
        url = 'postgresql://' + url[len('postgres://'):]
    
    # ✅ ADD SSL FOR RENDER POSTGRESQL
    if '?' not in url:
        url += '?sslmode=require'
    elif 'sslmode' not in url:
        url += '&sslmode=require'
    
    return url


def create_app():
    app = Flask(__name__, static_folder='../frontend', static_url_path='')

    is_production = os.getenv('FLASK_ENV') == 'production'

    # ── CORS ─────────────────────────────────────────────────────────────────
    if is_production:
        app_url = os.getenv('APP_URL', '').rstrip('/')
        if not app_url:
            raise RuntimeError('APP_URL environment variable is required in production')
        allowed_origins = app_url
    else:
        allowed_origins = '*'

    CORS(app,
         resources={r'/api/*': {'origins': allowed_origins}},
         supports_credentials=True)

    # ── Core config ───────────────────────────────────────────────────────────
    secret = os.getenv('SECRET_KEY', '')
    if not secret:
        if is_production:
            raise RuntimeError('SECRET_KEY environment variable is required in production')
        secret = 'dev-only-insecure-key'
    app.config['SECRET_KEY'] = secret

    app.config['DEBUG']                      = not is_production
    app.config['SQLALCHEMY_DATABASE_URI']    = _database_url()
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['MAX_CONTENT_LENGTH']         = 16 * 1024 * 1024  # 16 MB
    app.config['APP_URL']                    = os.getenv('APP_URL', 'http://localhost:5000')

    # Upload folder: /tmp/uploads on Render (ephemeral), local path otherwise
    default_upload = '/tmp/uploads' if is_production else os.path.join(os.path.dirname(__file__), 'uploads')
    app.config['UPLOAD_FOLDER'] = os.getenv('UPLOAD_FOLDER', default_upload)

    # ── Session ───────────────────────────────────────────────────────────────
    app.config['REMEMBER_COOKIE_DURATION'] = timedelta(days=30)
    app.config['SESSION_COOKIE_SAMESITE']  = 'Lax'
    app.config['SESSION_COOKIE_SECURE']    = is_production
    app.config['SESSION_COOKIE_HTTPONLY']  = True

    # ── Mail ──────────────────────────────────────────────────────────────────
    app.config['MAIL_SERVER']         = os.getenv('MAIL_SERVER',   'smtp.gmail.com')
    app.config['MAIL_PORT']           = int(os.getenv('MAIL_PORT', '587'))
    app.config['MAIL_USE_TLS']        = os.getenv('MAIL_USE_TLS',  'true').lower() == 'true'
    app.config['MAIL_USERNAME']       = os.getenv('MAIL_USERNAME', '')
    app.config['MAIL_PASSWORD']       = os.getenv('MAIL_PASSWORD', '')
    app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_DEFAULT_SENDER', 'noreply@bontrack.be')

    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # ── Extensions ────────────────────────────────────────────────────────────
    db.init_app(app)
    mail.init_app(app)
    limiter.init_app(app)

    login_manager.init_app(app)
    login_manager.session_protection = 'strong'

    @login_manager.unauthorized_handler
    def unauthorized():
        return jsonify({'error': 'Niet ingelogd'}), 401

    @login_manager.user_loader
    def load_user(user_id):
        from models.user import User
        return User.query.get(int(user_id))

    # ── Blueprints ────────────────────────────────────────────────────────────
    from routes.receipts import receipts_bp
    from routes.auth     import auth_bp
    from routes.billing  import billing_bp
    from routes.team     import team_bp
    from routes.gdpr     import gdpr_bp

    app.register_blueprint(receipts_bp, url_prefix='/api/receipts')
    app.register_blueprint(auth_bp,     url_prefix='/api/auth')
    app.register_blueprint(billing_bp,  url_prefix='/api/billing')
    app.register_blueprint(team_bp,     url_prefix='/api/team')
    app.register_blueprint(gdpr_bp,     url_prefix='/api/gdpr')

    # ── Frontend fallback ─────────────────────────────────────────────────────
    @app.route('/', defaults={'path': ''})
    @app.route('/<path:path>')
    def serve_frontend(path):
        if path and os.path.exists(os.path.join(app.static_folder, path)):
            return app.send_static_file(path)
        return app.send_static_file('index.html')

    # ── Error handlers (always return JSON, never HTML with stack traces) ────
    @app.errorhandler(400)
    def bad_request(e):
        return jsonify({'error': 'Ongeldig verzoek'}), 400

    @app.errorhandler(401)
    def unauthorized_error(e):
        return jsonify({'error': 'Niet ingelogd'}), 401

    @app.errorhandler(403)
    def forbidden(e):
        return jsonify({'error': 'Geen toegang'}), 403

    @app.errorhandler(404)
    def not_found(e):
        # API routes → JSON; everything else → PWA shell
        if request.path.startswith('/api/'):
            return jsonify({'error': 'Niet gevonden'}), 404
        return app.send_static_file('index.html')

    @app.errorhandler(405)
    def method_not_allowed(e):
        return jsonify({'error': 'Methode niet toegestaan'}), 405

    @app.errorhandler(429)
    def rate_limited(e):
        return jsonify({'error': 'Te veel verzoeken — probeer later opnieuw'}), 429

    @app.errorhandler(500)
    def server_error(e):
        logger.exception('Unhandled server error')
        return jsonify({'error': 'Interne serverfout'}), 500

    with app.app_context():
        db.create_all()

    return app


if __name__ == '__main__':
    app = create_app()
    app.run(host='0.0.0.0', port=5000, debug=app.config['DEBUG'])
