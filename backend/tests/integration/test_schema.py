"""Guards against drift between models, migrations, the database and the published API spec."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from django.core.management import call_command
from django.db import connection

pytestmark = pytest.mark.django_db

REPO = Path(__file__).resolve().parents[3]


def test_models_and_migrations_agree() -> None:
    out = io.StringIO()
    call_command("makemigrations", "--check", "--dry-run", stdout=out)
    assert "No changes detected" in out.getvalue()


def test_integrity_constraints_exist_in_postgres() -> None:
    with connection.cursor() as cur:
        cur.execute(
            "SELECT conname, contype FROM pg_constraint "
            "WHERE conrelid = 'salon_appointment'::regclass"
        )
        constraints = dict(cur.fetchall())
    assert constraints["appointment_no_double_booking"] == "x"  # EXCLUDE
    assert constraints["appointment_order"] == "c"
    with connection.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'btree_gist'")
        assert cur.fetchone() is not None


def test_published_openapi_matches_the_code() -> None:
    out = io.StringIO()
    call_command("spectacular", "--validate", "--fail-on-warn", stdout=out)
    published = (REPO / "docs" / "openapi.yaml").read_text()
    assert out.getvalue() == published, (
        "Run `make openapi` (or see docs/API.md) to refresh docs/openapi.yaml"
    )
