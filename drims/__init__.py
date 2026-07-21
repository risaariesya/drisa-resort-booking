from pathlib import Path

from flask import Flask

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
    from drims.blueprints.public import public_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)

    from drims.cli import register_commands

    register_commands(app)

    from drims.web import register_web_helpers

    register_web_helpers(app)

    return app
