from app.auth.security import hash_password
from app.models import Company, User


def seed_company(db, name="Acme Corp"):
    company = Company(company_name=name, status="ACTIVE")
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


def seed_user(db, email, role, company_id=None):
    user = User(
        full_name=f"{role} User",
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


def auth_headers(client, email):
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "TestPassword123!"},
    )
    assert res.status_code == 200
    token = res.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_admin_create_and_list_jobs(client, test_db):
    company = seed_company(test_db, "TechOne")
    seed_user(test_db, "admin@techone.com", "ADMIN", company.id)
    headers = auth_headers(client, "admin@techone.com")

    create_res = client.post(
        "/api/v1/jobs/",
        headers=headers,
        json={
            "title": "Senior Backend Engineer",
            "department": "Engineering",
            "location": "Remote",
            "employment_type": "FULL_TIME",
            "questions": ["Explain FastAPI dependency injection.", "How do you index PostgreSQL?"],
        },
    )
    assert create_res.status_code == 201
    job = create_res.json()["data"]
    assert job["company_id"] == company.id
    assert job["status"] == "OPEN"
    assert len(job["questions"]) == 2
    assert job["questions"][0]["question"] == "Explain FastAPI dependency injection."

    list_res = client.get("/api/v1/jobs/?search=Backend", headers=headers)
    assert list_res.status_code == 200
    assert len(list_res.json()["data"]) == 1


def test_master_admin_requires_company_id_on_job_create(client, test_db):
    company = seed_company(test_db, "Global Co")
    seed_user(test_db, "master@hireiq.com", "MASTER_ADMIN", None)
    headers = auth_headers(client, "master@hireiq.com")

    missing_res = client.post(
        "/api/v1/jobs/",
        headers=headers,
        json={"title": "Data Analyst"},
    )
    assert missing_res.status_code == 422

    ok_res = client.post(
        "/api/v1/jobs/",
        headers=headers,
        json={"company_id": company.id, "title": "Data Analyst"},
    )
    assert ok_res.status_code == 201
    assert ok_res.json()["data"]["company_id"] == company.id


def test_cross_company_job_isolation_and_crud(client, test_db):
    company_one = seed_company(test_db, "Company One")
    company_two = seed_company(test_db, "Company Two")
    seed_user(test_db, "super1@c1.com", "SUPER_ADMIN", company_one.id)
    seed_user(test_db, "admin2@c2.com", "ADMIN", company_two.id)

    h1 = auth_headers(client, "super1@c1.com")
    h2 = auth_headers(client, "admin2@c2.com")

    res = client.post("/api/v1/jobs/", headers=h1, json={"title": "Platform Engineer"})
    assert res.status_code == 201
    job_id = res.json()["data"]["id"]

    # Company Two admin cannot view or modify Company One's job
    assert client.get(f"/api/v1/jobs/{job_id}", headers=h2).status_code == 403
    assert (
        client.put(f"/api/v1/jobs/{job_id}", headers=h2, json={"title": "Hacked"}).status_code
        == 403
    )

    # Update, status change, and delete by owning company
    upd = client.put(
        f"/api/v1/jobs/{job_id}",
        headers=h1,
        json={"location": "Bengaluru"},
    )
    assert upd.status_code == 200
    assert upd.json()["data"]["location"] == "Bengaluru"

    status_res = client.patch(
        f"/api/v1/jobs/{job_id}/status",
        headers=h1,
        json={"status": "ON_HOLD"},
    )
    assert status_res.status_code == 200
    assert status_res.json()["data"]["status"] == "ON_HOLD"

    del_res = client.delete(f"/api/v1/jobs/{job_id}", headers=h1)
    assert del_res.status_code == 200
    assert client.get(f"/api/v1/jobs/{job_id}", headers=h1).status_code == 404
