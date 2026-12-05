
from app.models import User, Company
from app.auth.security import hash_password


def create_company(db, name):
    company = Company(
        company_name=name,
        status="ACTIVE",
    )
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


def create_user(db, name, email, role, company_id=None):
    user = User(
        full_name=name,
        email=email,
        password_hash=hash_password("TestPassword123!"),
        role=role,
        company_id=company_id,
        status="ACTIVE",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_token(client, email):
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "TestPassword123!",
        },
    )
    assert response.status_code == 200
    return response.json()["data"]["access_token"]


def test_master_admin_create_super_admin(client, test_db):
    company = create_company(test_db, "Company One")
    create_user(
        test_db,
        "Master Admin",
        "master@test.com",
        "MASTER_ADMIN",
    )

    token = get_token(client, "master@test.com")

    response = client.post(
        "/api/v1/users/",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "full_name": "Super Admin",
            "email": "super@test.com",
            "password": "TestPassword123!",
            "role": "SUPER_ADMIN",
            "company_id": company.id,
        },
    )

    assert response.status_code == 201
    assert response.json()["data"]["role"] == "SUPER_ADMIN"
    assert response.json()["data"]["company_id"] == company.id


def test_super_admin_create_admin_in_own_company(client, test_db):
    company = create_company(test_db, "Company One")
    create_user(
        test_db,
        "Super Admin",
        "super@test.com",
        "SUPER_ADMIN",
        company.id,
    )

    token = get_token(client, "super@test.com")

    response = client.post(
        "/api/v1/users/",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "full_name": "Company Admin",
            "email": "companyadmin@test.com",
            "password": "TestPassword123!",
            "role": "ADMIN",
        },
    )

    assert response.status_code == 201
    assert response.json()["data"]["role"] == "ADMIN"
    assert response.json()["data"]["company_id"] == company.id


def test_super_admin_cannot_create_admin_in_another_company(client, test_db):
    company_one = create_company(test_db, "Company One")
    company_two = create_company(test_db, "Company Two")

    create_user(
        test_db,
        "Super Admin",
        "super@test.com",
        "SUPER_ADMIN",
        company_one.id,
    )

    token = get_token(client, "super@test.com")

    response = client.post(
        "/api/v1/users/",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "full_name": "Other Company Admin",
            "email": "otheradmin@test.com",
            "password": "TestPassword123!",
            "role": "ADMIN",
            "company_id": company_two.id,
        },
    )

    assert response.status_code == 403


def test_super_admin_cannot_create_another_super_admin(client, test_db):
    company = create_company(test_db, "Company One")

    create_user(
        test_db,
        "Super Admin",
        "super@test.com",
        "SUPER_ADMIN",
        company.id,
    )

    token = get_token(client, "super@test.com")

    response = client.post(
        "/api/v1/users/",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "full_name": "Another Super Admin",
            "email": "another-super@test.com",
            "password": "TestPassword123!",
            "role": "SUPER_ADMIN",
            "company_id": company.id,
        },
    )

    assert response.status_code == 403


def test_admin_cannot_create_users(client, test_db):
    company = create_company(test_db, "Company One")

    create_user(
        test_db,
        "Admin",
        "admin@test.com",
        "ADMIN",
        company.id,
    )

    token = get_token(client, "admin@test.com")

    response = client.post(
        "/api/v1/users/",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "full_name": "New Admin",
            "email": "newadmin@test.com",
            "password": "TestPassword123!",
            "role": "ADMIN",
            "company_id": company.id,
        },
    )

    assert response.status_code == 403


def test_super_admin_can_only_list_own_company_admins(client, test_db):
    company_one = create_company(test_db, "Company One")
    company_two = create_company(test_db, "Company Two")

    create_user(
        test_db,
        "Super Admin",
        "super@test.com",
        "SUPER_ADMIN",
        company_one.id,
    )

    create_user(
        test_db,
        "Company One Admin",
        "admin1@test.com",
        "ADMIN",
        company_one.id,
    )

    create_user(
        test_db,
        "Company Two Admin",
        "admin2@test.com",
        "ADMIN",
        company_two.id,
    )

    token = get_token(client, "super@test.com")

    response = client.get(
        "/api/v1/users/",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200

    users = response.json()["data"]

    assert len(users) == 1
    assert users[0]["email"] == "admin1@test.com"


def test_super_admin_cannot_access_other_company_admin(client, test_db):
    company_one = create_company(test_db, "Company One")
    company_two = create_company(test_db, "Company Two")

    create_user(
        test_db,
        "Super Admin",
        "super@test.com",
        "SUPER_ADMIN",
        company_one.id,
    )

    other_admin = create_user(
        test_db,
        "Other Company Admin",
        "otheradmin@test.com",
        "ADMIN",
        company_two.id,
    )

    token = get_token(client, "super@test.com")

    response = client.get(
        f"/api/v1/users/{other_admin.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


def test_master_admin_can_list_users(client, test_db):
    company = create_company(test_db, "Company One")

    create_user(
        test_db,
        "Master Admin",
        "master@test.com",
        "MASTER_ADMIN",
    )

    create_user(
        test_db,
        "Company Admin",
        "admin@test.com",
        "ADMIN",
        company.id,
    )

    token = get_token(client, "master@test.com")

    response = client.get(
        "/api/v1/users/",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert len(response.json()["data"]) == 2
