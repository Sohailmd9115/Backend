
from app.models import User, RefreshToken
from app.auth.security import hash_password, hash_refresh_token


def create_test_user(db):
    user = User(
        full_name="Test Admin",
        email="testadmin@example.com",
        password_hash=hash_password("TestPassword123!"),
        role="MASTER_ADMIN",
        company_id=None,
        status="ACTIVE",
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


def test_login_success(client, test_db):
    create_test_user(test_db)

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "testadmin@example.com",
            "password": "TestPassword123!",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["success"] is True
    assert data["data"]["access_token"]
    assert data["data"]["refresh_token"]
    assert data["data"]["token_type"] == "bearer"


def test_login_invalid_password(client, test_db):
    create_test_user(test_db)

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "testadmin@example.com",
            "password": "WrongPassword123!",
        },
    )

    assert response.status_code == 401


def test_login_unknown_email(client):
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "unknown@example.com",
            "password": "TestPassword123!",
        },
    )

    assert response.status_code == 401


def test_login_inactive_user(client, test_db):
    user = create_test_user(test_db)
    user.status = "INACTIVE"
    test_db.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "testadmin@example.com",
            "password": "TestPassword123!",
        },
    )

    assert response.status_code == 403


def test_get_current_user(client, test_db):
    create_test_user(test_db)

    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "testadmin@example.com",
            "password": "TestPassword123!",
        },
    )

    access_token = login_response.json()["data"]["access_token"]

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "testadmin@example.com"


def test_invalid_access_token(client):
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401


def test_refresh_token_rotation(client, test_db):
    create_test_user(test_db)

    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "testadmin@example.com",
            "password": "TestPassword123!",
        },
    )

    old_refresh_token = login_response.json()["data"]["refresh_token"]

    refresh_response = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh_token},
    )

    assert refresh_response.status_code == 200

    new_refresh_token = refresh_response.json()["data"]["refresh_token"]

    assert new_refresh_token != old_refresh_token

    old_token_record = test_db.query(RefreshToken).filter(
        RefreshToken.token_hash == hash_refresh_token(old_refresh_token)
    ).first()

    assert old_token_record is not None
    assert old_token_record.revoked is True

    reuse_response = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh_token},
    )

    assert reuse_response.status_code == 401


def test_logout_revokes_refresh_token(client, test_db):
    create_test_user(test_db)

    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "testadmin@example.com",
            "password": "TestPassword123!",
        },
    )

    refresh_token = login_response.json()["data"]["refresh_token"]

    logout_response = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": refresh_token},
    )

    assert logout_response.status_code == 200
    assert logout_response.json()["success"] is True

    refresh_response = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )

    assert refresh_response.status_code == 401
