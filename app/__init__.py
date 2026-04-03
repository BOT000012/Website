"""
Application factory for the Luxe E-commerce platform.
Creates and configures the Flask application instance.

This refactors the monolithic app.py into a modular, maintainable structure
using Flask blueprints and application factory pattern.
"""
import os
import logging
from flask import Flask, request, jsonify
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_caching import Cache
from flask_compress import Compress
from flask_mail import Mail
from flask_wtf.csrf import CSRFProtect
from authlib.integrations.flask_client import OAuth

from .config import config_map
from .blueprints.models import db, User
from .blueprints import main, admin, api


def create_app(config_name=None):
    """
    Application factory function.
    
    Args:
        config_name: Configuration name ('development', 'production', 'testing')
                    If None, uses FLASK_ENV environment variable or defaults to 'development'
    
    Returns:
        Configured Flask application instance
    """
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')
    
    app = Flask(__name__)
    
    # Load configuration
    config_class = config_map.get(config_name, config_map['default'])
    app.config.from_object(config_class)
    
    # Initialize extensions
    initialize_extensions(app)
    
    # Register blueprints
    register_blueprints(app)
    
    # Setup logging
    setup_logging(app)
    
    # Register error handlers
    register_error_handlers(app)
    
    # Setup login manager
    setup_login_manager(app)
    
    # Register shell context
    register_shell_context(app)
    
    # Run config-specific initialization
    config_class.init_app(app)
    
    return app


def initialize_extensions(app):
    """Initialize Flask extensions."""
    
    # Database
    db.init_app(app)
    migrate = Migrate(app, db)
    
    # Cache
    cache = Cache(app)
    
    # Compression
    Compress(app)
    
    # Mail
    mail = Mail(app)
    
    # CSRF Protection
    csrf = CSRFProtect(app)
    
    # OAuth
    oauth = OAuth(app)
    
    # Configure OAuth providers
    github = oauth.register(
        name='github',
        client_id=app.config.get('GITHUB_CLIENT_ID'),
        client_secret=app.config.get('GITHUB_CLIENT_SECRET'),
        access_token_url='https://github.com/login/oauth/access_token',
        access_token_params=None,
        authorize_url='https://github.com/login/oauth/authorize',
        authorize_params=None,
        api_base_url='https://api.github.com/',
        client_kwargs={'scope': 'user:email'},
    )
    
    facebook = oauth.register(
        name='facebook',
        client_id=app.config.get('FACEBOOK_APP_ID'),
        client_secret=app.config.get('FACEBOOK_APP_SECRET'),
        access_token_url='https://graph.facebook.com/oauth/access_token',
        access_token_params=None,
        authorize_url='https://www.facebook.com/dialog/oauth',
        authorize_params=None,
        api_base_url='https://graph.facebook.com/',
        client_kwargs={'scope': 'email'},
    )
    
    # Store oauth instance in app for later access
    app.extensions['oauth'] = oauth
    app.extensions['oauth_github'] = github
    app.extensions['oauth_facebook'] = facebook


def register_blueprints(app):
    """Register Flask blueprints."""
    
    # Main routes (public facing)
    app.register_blueprint(main)
    
    # Admin routes
    app.register_blueprint(admin, url_prefix='/admin')
    
    # API routes
    app.register_blueprint(api, url_prefix='/api')


def setup_login_manager(app):
    """Setup Flask-Login manager."""
    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = 'main.login'
    login_manager.login_message = 'Please log in to access this page.'
    login_manager.login_message_category = 'warning'
    
    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))
    
    app.extensions['login_manager'] = login_manager


def setup_logging(app):
    """Configure application logging."""
    
    log_level = getattr(logging, app.config.get('LOG_LEVEL', 'INFO'))
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(log_level)
    
    # Formatter
    formatter = logging.Formatter(
        '%(asctime)s %(levelname)s: %(message)s '
        '[in %(pathname)s:%(lineno)d]'
    )
    console_handler.setFormatter(formatter)
    
    # Add handler to app logger
    app.logger.addHandler(console_handler)
    app.logger.setLevel(log_level)
    
    # Production: Add Sentry if configured
    if app.config.get('SENTRY_DSN'):
        try:
            import sentry_sdk
            from sentry_sdk.integrations.flask import FlaskIntegration, LoggingIntegration
            
            sentry_logging = LoggingIntegration(
                level=logging.INFO,
                event_level=logging.ERROR
            )
            
            sentry_sdk.init(
                dsn=app.config['SENTRY_DSN'],
                integrations=[FlaskIntegration(), sentry_logging],
                traces_sample_rate=0.1,
            )
            
            app.logger.info("Sentry error tracking enabled")
        except ImportError:
            app.logger.warning("Sentry SDK not installed, error tracking disabled")
    
    app.logger.info(f"Application started in {app.config.get('FLASK_ENV', 'development')} mode")


def register_error_handlers(app):
    """Register error handlers for common HTTP errors."""
    
    @app.errorhandler(400)
    def bad_request(error):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'error': 'Bad request'}), 400
        return jsonify({'error': 'Bad request'}), 400
    
    @app.errorhandler(404)
    def not_found(error):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'error': 'Not found'}), 404
        return jsonify({'error': 'Page not found'}), 404
    
    @app.errorhandler(405)
    def method_not_allowed(error):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'error': 'Method not allowed'}), 405
        return jsonify({'error': 'Method not allowed'}), 405
    
    @app.errorhandler(500)
    def internal_server_error(error):
        db.session.rollback()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'error': 'Internal server error'}), 500
        return jsonify({'error': 'Internal server error'}), 500
    
    @app.errorhandler(429)
    def rate_limit_exceeded(error):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'error': 'Rate limit exceeded'}), 429
        return jsonify({'error': 'Too many requests'}), 429


def register_shell_context(app):
    """Register shell context for easier debugging."""
    
    def shell_context():
        return {
            'db': db,
            'User': User,
            'Product': db.Model,  # Will be imported properly in shell
        }
    
    app.shell_context_processor(shell_context)


# Create application instance for WSGI servers
app = create_app()
