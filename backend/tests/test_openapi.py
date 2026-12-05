"""The exported API specification stays complete and in sync with the code."""

import json

from app.main import app
from scripts.export_openapi import OUTPUT, render

PUBLIC = {("/api/health", "get"), ("/api/auth/login", "post"), ("/api/auth/register", "post")}


def test_committed_openapi_matches_the_code():
    assert OUTPUT.exists(), "run: uv run python scripts/export_openapi.py"
    assert json.loads(OUTPUT.read_text(encoding="utf-8")) == json.loads(render()), (
        "docs/openapi.json is out of date; run: uv run python scripts/export_openapi.py"
    )


def test_every_endpoint_documents_role_and_errors():
    spec = app.openapi()
    for path, operations in spec["paths"].items():
        for method, op in operations.items():
            where = f"{method.upper()} {path}"
            if (path, method) == ("/api/health", "get"):
                continue
            assert "**Role:**" in op.get("description", ""), f"{where}: no role"
            assert "422" in op["responses"], f"{where}: no validation error"
            if (path, method) not in PUBLIC:
                assert "401" in op["responses"], f"{where}: no 401"
                assert op.get("security"), f"{where}: no bearer security"
            for status, response in op["responses"].items():
                if status.startswith(("4", "5")):
                    schema = response["content"]["application/json"]["schema"]
                    assert schema == {"$ref": "#/components/schemas/ErrorResponse"}, where


def test_request_bodies_have_examples():
    schemas = app.openapi()["components"]["schemas"]
    for path, operations in app.openapi()["paths"].items():
        for method, op in operations.items():
            body = op.get("requestBody")
            if not body:
                continue
            ref = body["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
            assert schemas[ref].get("examples"), f"{method.upper()} {path}: {ref} has no example"
