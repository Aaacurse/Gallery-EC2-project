import os
from datetime import timedelta
from dotenv import load_dotenv
load_dotenv()

from flask import Flask, render_template, request
from routes.photo_routes import photo_bp
from auth import auth_bp, require_login

def create_app():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ["SECRET_KEY"],
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("PRODUCTION") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=2),
    )
    app.register_blueprint(auth_bp)
    app.register_blueprint(photo_bp)
    app.before_request(require_login)

    @app.after_request
    def no_cache(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/")
    def home():
        return render_template("index.html")

    return app

app = create_app()

if __name__ == "__main__":
    app.run()