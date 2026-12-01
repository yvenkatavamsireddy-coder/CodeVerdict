import os

from app.demo_config import DEMO_PASSWORD_HASH, DEMO_USERNAME


def demo_enabled():
    return os.getenv("RENDER_EXTERNAL_HOSTNAME") == "codeverdict-lq89.onrender.com" or os.getenv("CODEVERDICT_DEMO") == "1"


def is_demo_user(user):
    return demo_enabled() and user.username == DEMO_USERNAME and user.hashed_password == DEMO_PASSWORD_HASH
