
from app.models import User
from app.auth.security import hash_password


def create_master_admin(db):
    user = User(
        full_name="Test Master Admin",
        email="master@test.com",
        password_hash=hash_password("TestPassword123!"),
        role="MASTER_ADMIN",
        company_id=None,
        status="ACTIVE",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_token(client, email, password="TestPassword123!"):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["data"]["access_token"]


def test_master_admin_create_company(client, test_db):
    create_master_admin(test_db)
    token = get_token(client, "master@test.com")

    response = client.post(
        "/api/v1/companies/",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "company_name": "Test Technologies",
            "email": "company@test.com",
            "phone": "9876543210",
            "address": "Hyderabad",
        },
    )

    assert response.status_code == 201
    assert response.json()["success"] is True
    assert response.json()["data"]["company_name"] == "Test Technologies"


def test_master_admin_list_companies(client, test_db):
    create_master_admin(test_db)
    token = get_token(client, "master@test.com")

    client.post(
        "/api/v1/companies/",
        headers={"Authorization": f"Bearer {token}"},
        json={"company_name": "Company One"},
    )

    response = client.get(
        "/api/v1/companies/",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert len(response.json()["data"]) == 1


def test_master_admin_get_company(client, test_db):
    create_master_admin(test_db)
    token = get_token(client, "master@test.com")

    create_response = client.post(
        "/api/v1/companies/",
        headers={"Authorization": f"Bearer {token}"},
        json={"company_name": "Get Test Company"},
    )
    company_id = create_response.json()["data"]["id"]

    response = client.get(
        f"/api/v1/companies/{company_id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["data"]["company_name"] == "Get Test Company"


def test_master_admin_update_company(client, test_db):
    create_master_admin(test_db)
    token = get_token(client, "master@test.com")

    create_response = client.post(
        "/api/v1/companies/",
        headers={"Authorization": f"Bearer {token}"},
        json={"company_name": "Old Company Name"},
    )
    company_id = create_response.json()["data"]["id"]

    response = client.put(
        f"/api/v1/companies/{company_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"company_name": "Updated Company Name"},
    )

    assert response.status_code == 200
    assert response.json()["data"]["company_name"] == "Updated Company Name"


def test_master_admin_change_company_status(client, test_db):
    create_master_admin(test_db)
    token = get_token(client, "master@test.com")

    create_response = client.post(
        "/api/v1/companies/",
        headers={"Authorization": f"Bearer {token}"},
        json={"company_name": "Status Test Company"},
    )
    company_id = create_response.json()["data"]["id"]

    response = client.patch(
        f"/api/v1/companies/{company_id}/status",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": "INACTIVE"},
    )

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "INACTIVE"


def test_admin_cannot_create_company(client, test_db):
    from app.models import Company

    company = Company(company_name="Admin Test Company")
    test_db.add(company)
    test_db.commit()
    test_db.refresh(company)

    admin = User(
        full_name="Test Admin",
        email="admin@test.com",
        password_hash=hash_password("TestPassword123!"),
        role="ADMIN",
        company_id=company.id,
        status="ACTIVE",
    )
    test_db.add(admin)
    test_db.commit()

    token = get_token(client, "admin@test.com")

    response = client.post(
        "/api/v1/companies/",
        headers={"Authorization": f"Bearer {token}"},
        json={"company_name": "Unauthorized Company"},
    )

    assert response.status_code == 403


def test_duplicate_company_email(client, test_db):
    create_master_admin(test_db)
    token = get_token(client, "master@test.com")
    headers = {"Authorization": f"Bearer {token}"}

    payload = {
        "company_name": "First Company",
        "email": "duplicate@test.com",
    }

    first_response = client.post(
        "/api/v1/companies/", headers=headers, json=payload
    )
    assert first_response.status_code == 201

    second_response = client.post(
        "/api/v1/companies/",
        headers=headers,
        json={
            "company_name": "Second Company",
            "email": "duplicate@test.com",
        },
    )

    assert second_response.status_code == 409
