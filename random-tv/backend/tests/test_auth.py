from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.user import User, UserRole


def _create_user(
    db: Session,
    username: str = "admin",
    password: str = "secret123",
    role: UserRole = UserRole.ADMIN,
    active: bool = True,
) -> User:
    user = User(
        username=username,
        password_hash=hash_password(password),
        role=role,
        active=active,
    )
    db.add(user)
    db.commit()
    return user


def test_login_success_returns_token(client: TestClient, db_session: Session) -> None:
    _create_user(db_session, "admin", "secret123", UserRole.ADMIN)

    response = client.post("/api/auth/login", data={"username": "admin", "password": "secret123"})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]


def test_me_returns_current_user(client: TestClient, db_session: Session) -> None:
    _create_user(db_session, "admin", "secret123", UserRole.ADMIN)
    token = client.post(
        "/api/auth/login", data={"username": "admin", "password": "secret123"}
    ).json()["access_token"]

    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "admin"
    assert body["role"] == "ADMIN"
    assert body["active"] is True
    assert "password_hash" not in body


def test_login_wrong_password_is_rejected(client: TestClient, db_session: Session) -> None:
    _create_user(db_session, "admin", "secret123")

    response = client.post("/api/auth/login", data={"username": "admin", "password": "wrong"})

    assert response.status_code == 401


def test_login_unknown_user_is_rejected(client: TestClient) -> None:
    response = client.post("/api/auth/login", data={"username": "ghost", "password": "x"})

    assert response.status_code == 401


def test_inactive_user_cannot_login(client: TestClient, db_session: Session) -> None:
    _create_user(db_session, "bob", "secret123", UserRole.VIEWER, active=False)

    response = client.post("/api/auth/login", data={"username": "bob", "password": "secret123"})

    assert response.status_code == 403


def test_me_requires_authentication(client: TestClient) -> None:
    response = client.get("/api/auth/me")

    assert response.status_code == 401


def test_me_rejects_invalid_token(client: TestClient) -> None:
    response = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-real-token"})

    assert response.status_code == 401
