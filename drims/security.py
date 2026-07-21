import hashlib
from pathlib import Path

from flask import request


DEFAULT_SECRET = "dev-only-change-before-production"


def validate_runtime_config(app):
    environment = str(app.config.get("ENVIRONMENT", "development")).lower()
    is_production = environment == "production"
    app.config["IS_PRODUCTION"] = is_production

    if not is_production:
        return
    secret = str(app.config.get("SECRET_KEY") or "")
    if secret == DEFAULT_SECRET or len(secret) < 32:
        raise RuntimeError(
            "Production memerlukan SECRET_KEY rawak sekurang-kurangnya 32 aksara."
        )
    if app.config.get("DEBUG"):
        raise RuntimeError("Debug mesti dinyahaktifkan dalam production.")
    app.config["SESSION_COOKIE_SECURE"] = True
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


def static_asset_version(static_folder):
    digest = hashlib.sha256()
    root = Path(static_folder)
    for pattern in ("css/*.css", "js/*.js", "favicon.*"):
        for path in sorted(root.glob(pattern)):
            digest.update(path.name.encode("utf-8"))
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def register_security_headers(app):
    @app.after_request
    def secure_response(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=()",
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "base-uri 'self'; object-src 'none'; frame-ancestors 'self'; "
            "form-action 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data: https:; connect-src 'self'; "
            "frame-src https://google.com https://*.google.com",
        )
        if app.config.get("IS_PRODUCTION"):
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )

        if request.path.startswith(app.static_url_path + "/"):
            if request.args.get("v"):
                response.headers["Cache-Control"] = (
                    "public, max-age=31536000, immutable"
                )
            else:
                response.headers["Cache-Control"] = "public, max-age=3600"
        elif response.mimetype in {"text/html", "application/json"}:
            response.headers["Cache-Control"] = "no-store"
        return response
