import io
from openpyxl import Workbook

from app.auth.security import hash_password
from app.models import Company, Job, User


def seed_company_job(db):
    company = Company(company_name="HireCo", status="ACTIVE")
    db.add(company)
    db.commit()
    db.refresh(company)

    admin = User(
        full_name="Recruiter",
        email="recruiter@hireco.com",
        password_hash=hash_password("TestPassword123!"),
        role="ADMIN",
        company_id=company.id,
        status="ACTIVE",
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)

    job = Job(
        company_id=company.id,
        created_by=admin.id,
        title="Python Developer",
        questions=[{"question": "Tell us about Python GIL.", "max_score": 10.0}],
        status="OPEN",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return company, admin, job


def auth_headers(client, email="recruiter@hireco.com"):
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "TestPassword123!"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['data']['access_token']}"}


def test_candidate_crud_and_duplicate_protection(client, test_db):
    _, _, job = seed_company_job(test_db)
    headers = auth_headers(client)

    create_res = client.post(
        "/api/v1/candidates/",
        headers=headers,
        json={
            "job_id": job.id,
            "full_name": "Jane Doe",
            "email": "Jane.Doe@Example.com",
            "phone": "9998887776",
            "experience_years": 4.5,
            "skills": ["Python", "FastAPI", "PostgreSQL"],
        },
    )
    assert create_res.status_code == 201
    candidate = create_res.json()["data"]
    assert candidate["email"] == "jane.doe@example.com"
    assert candidate["recruitment_status"] == "APPLIED"
    assert candidate["final_decision"] == "PENDING"

    # Duplicate email for same job
    dup_res = client.post(
        "/api/v1/candidates/",
        headers=headers,
        json={
            "job_id": job.id,
            "full_name": "Jane Duplicate",
            "email": "jane.doe@example.com",
        },
    )
    assert dup_res.status_code == 409

    # Update & status & final decision
    upd_res = client.put(
        f"/api/v1/candidates/{candidate['id']}",
        headers=headers,
        json={"phone": "1112223334"},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["data"]["phone"] == "1112223334"

    status_res = client.patch(
        f"/api/v1/candidates/{candidate['id']}/status",
        headers=headers,
        json={"recruitment_status": "SHORTLISTED"},
    )
    assert status_res.status_code == 200
    assert status_res.json()["data"]["recruitment_status"] == "SHORTLISTED"

    decision_res = client.patch(
        f"/api/v1/candidates/{candidate['id']}/decision",
        headers=headers,
        json={
            "final_decision": "SELECTED",
            "decision_notes": "Strong system design skills",
            "recruitment_status": "HIRED",
        },
    )
    assert decision_res.status_code == 200
    dec_data = decision_res.json()["data"]
    assert dec_data["final_decision"] == "SELECTED"
    assert dec_data["recruitment_status"] == "HIRED"
    assert dec_data["decided_by"] is not None
    assert dec_data["decided_at"] is not None


def test_bulk_upload_csv_with_partial_errors(client, test_db):
    _, _, job = seed_company_job(test_db)
    headers = auth_headers(client)

    csv_content = (
        "Full Name,Email,Phone,Experience Years,Skills\n"
        "Alice Smith,alice@example.com,1234567890,3.5,\"Python, SQL\"\n"
        "Bob Invalid,not-an-email,5555555555,2,\n"
        "Alice Dup,alice@example.com,1234567890,3.5,Python\n"
        "Charlie Brown,charlie@example.com,9876543210,5,FastAPI;Docker\n"
    ).encode("utf-8")

    res = client.post(
        "/api/v1/candidates/bulk-upload",
        headers=headers,
        data={"job_id": str(job.id)},
        files={"file": ("candidates.csv", io.BytesIO(csv_content), "text/csv")},
    )
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["total_rows"] == 4
    assert data["created_count"] == 2
    assert data["failed_count"] == 2
    assert data["created_candidates"][0]["source"] == "BULK_UPLOAD"
    assert data["created_candidates"][1]["skills"] == ["FastAPI", "Docker"]


def test_bulk_upload_xlsx(client, test_db):
    _, _, job = seed_company_job(test_db)
    headers = auth_headers(client)

    wb = Workbook()
    ws = wb.active
    ws.append(["full_name", "email", "experience_years", "skills"])
    ws.append(["Diana Prince", "diana@example.com", 6, "Python, Kubernetes"])
    ws.append(["Bad Row", "", 1, "Go"])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    res = client.post(
        "/api/v1/candidates/bulk-upload",
        headers=headers,
        data={"job_id": str(job.id)},
        files={
            "file": (
                "candidates.xlsx",
                buf,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["total_rows"] == 2
    assert data["created_count"] == 1
    assert data["failed_count"] == 1
    assert data["created_candidates"][0]["email"] == "diana@example.com"
