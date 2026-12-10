from flask import Flask

from .config import Config, secret_key_problem
from .extensions import csrf, db, login_manager, migrate


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)

    problem = secret_key_problem(app.config.get("SECRET_KEY"), testing=app.testing)
    if problem:
        raise RuntimeError(problem)

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    login_manager.init_app(app)

    from . import models  # noqa: F401  (enregistre les modeles)
    from .auth import bp as auth_bp
    from .cli import register_cli
    from .errors import register_error_handlers
    from .filters import register_filters
    from .routes.audit_log import bp as audit_bp
    from .routes.devices import bp as devices_bp
    from .routes.main import bp as main_bp
    from .routes.sites import bp as sites_bp
    from .routes.users import bp as users_bp
    from .routes.vlans import bp as vlans_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(devices_bp)
    app.register_blueprint(sites_bp)
    app.register_blueprint(vlans_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(audit_bp)
    register_cli(app)
    register_filters(app)
    register_error_handlers(app)
    return app
