"""Settings for the test suite and static analysis: no secret needed, fast password hashing."""

import os

os.environ.setdefault("DJANGO_ALLOW_INSECURE_KEY", "1")

from .settings import *  # noqa: F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
MIDDLEWARE = [m for m in MIDDLEWARE if "whitenoise" not in m]  # noqa: F405
