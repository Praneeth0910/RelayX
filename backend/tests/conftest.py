"""Shared test configuration; environment is set before importing app modules."""

import os

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("AUTH_JWT_SECRET", "test-only-signing-secret-not-for-production-0001")
os.environ.setdefault("AUTH_JWT_ISSUER", "relayx-test")
os.environ.setdefault("AUTH_JWT_AUDIENCE", "relayx-api-test")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://relayx:relayx@127.0.0.1:5432/relayx",
)
