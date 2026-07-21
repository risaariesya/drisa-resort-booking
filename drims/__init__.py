from pathlib import Path

from flask import Flask, send_from_directory

from drims.config import Config
from drims.extensions import db, migrate


def create_app(config_object=Config):
    app = Flask(
        __name__,
        instance_relative_config=True,
        static_folder="../public",
        static_url_path="/public",
        template_folder="templates",
    )
    app.config.from_object(config_object)

    from drims.security import (
        register_security_headers,
        static_asset_version,
        validate_runtime_config,
    )

    validate_runtime_config(app)
    app.config["STATIC_ASSET_VERSION"] = static_asset_version(app.static_folder)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["BACKUP_DIRECTORY"]).mkdir(parents=True, exist_ok=True)
    for media_folder in ("rooms", "facilities", "gallery"):
        Path(app.root_path).parent.joinpath("public", "images", media_folder).mkdir(
            parents=True, exist_ok=True
        )

    db.init_app(app)
    migrate.init_app(app, db)

    # Ensure Alembic and the application use the same complete metadata.
    import drims.models  # noqa: F401

    from drims.blueprints.admin import admin_bp
    from drims.blueprints.auth import auth_bp
    from drims.blueprints.customer import customer_bp
    from drims.blueprints.public import public_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(customer_bp)
    app.register_blueprint(admin_bp)

    from drims.cli import register_commands

    register_commands(app)

    from drims.web import register_web_helpers

    register_web_helpers(app)

    register_security_headers(app)

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(
            app.static_folder, "favicon.svg", mimetype="image/svg+xml"
        )

    return app
