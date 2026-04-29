import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import os

os.environ.setdefault("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/insighta_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key")
os.environ.setdefault("GITHUB_CLIENT_ID", "dummy")
os.environ.setdefault("GITHUB_CLIENT_SECRET", "dummy")

from app.main import app
from app.database import Base, get_db
from app.models import User, Profile
import uuid

engine = create_engine(os.environ["DATABASE_URL"])
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

Base.metadata.create_all(bind=engine)

client = TestClient(app, raise_server_exceptions=False)

HEADERS = {"X-API-Version": "1"}


def make_token(role="analyst"):
    from app.auth.tokens import create_access_token
    user_id = str(uuid.uuid4())
    # Insert a real user so get_current_user can find them
    db = TestingSessionLocal()
    user = User(
        id=uuid.UUID(user_id),
        github_id=f"gh_{user_id[:8]}",
        username=f"user_{role}",
        role=role,
        is_active=True,
    )
    db.merge(user)
    db.commit()
    db.close()
    return create_access_token(user_id, role), user_id


def test_health():
    r = client.get("/health")
    assert r.status_code == 200


def test_missing_api_version_header():
    r = client.get("/api/profiles")
    assert r.status_code == 400
    assert "version" in r.json()["message"].lower()


def test_get_profiles_unauthenticated():
    r = client.get("/api/profiles", headers=HEADERS)
    assert r.status_code == 401


def test_get_profiles_authenticated():
    token, _ = make_token("analyst")
    r = client.get(
        "/api/profiles",
        headers={**HEADERS, "Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "success"
    assert "total_pages" in body
    assert "links" in body
    assert "self" in body["links"]


def test_create_profile_as_analyst_forbidden():
    token, _ = make_token("analyst")
    r = client.post(
        "/api/profiles",
        json={"name": "TestName"},
        headers={**HEADERS, "Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 403


def test_export_csv():
    token, _ = make_token("analyst")
    r = client.get(
        "/api/profiles/export?format=csv",
        headers={**HEADERS, "Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]


def test_nlp_search():
    token, _ = make_token("analyst")
    r = client.get(
        "/api/profiles/search?q=males+from+nigeria",
        headers={**HEADERS, "Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200


def test_nlp_search_bad_query():
    token, _ = make_token("analyst")
    r = client.get(
        "/api/profiles/search?q=xyzxyzxyz",
        headers={**HEADERS, "Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 400
