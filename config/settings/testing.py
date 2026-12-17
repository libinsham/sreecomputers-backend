"""Test-only settings. Fast password hashing so the suite runs quickly. Never use outside tests."""
from .development import *  # noqa: F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
