from datetime import datetime, timedelta, timezone

from app.auth.security import hash_invitation_token, hash_password
from app.models import Candidate, Company, Interview, Job, User


def seed_recruitment_context(db):
    company = Company(company_name="ResultCorp", status="ACTIVE")
    db.add(company)
    db.commit()
    db.refresh(company)

    super_admin = User(
        full_name="Super Admin",
        email="super@resultcorp.com",
        password_hash=hash_password("TestPassword123!"),
        role="SUPER_ADMIN",
        company_id=company.id,
        status="ACTIVE",
    )
    db.add(super_admin)
    db.commit()
    db.refresh(super_admin)

    job = Job(
        company_id=company.id,
        created_by=super_admin.id,
        title="Backend Lead",
        department="Platform",
        questions=[
            {"question": "Explain database transactions.", "max_score": 10.0},
            {"question": "How do you scale APIs?", "max_score": 10.0},
        ],
        status="OPEN",
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    candidate = Candidate(
        company_id=company.id,
        job_id=job.id,
        created_by=super_admin.id,
        full_name="Sam Candidate",
        email="sam@candidate.com",
        skills=["Python", "PostgreSQL"],
        source="MANUAL",
        recruitment_status="APPLIED",
        final_decision="PENDING",
    )
    db.add(candidate)
    db.commit()
    db.refresh(candidate)

    return company, super_admin, job, candidate


def auth_headers(client, email="super@resultcorp.com"):
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "TestPassword123!"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['data']['access_token']}"}


def test_full_interview_session_evaluation_and_unified_results_flow(client, test_db):
    _, _, job, candidate = seed_recruitment_context(test_db)
    headers = auth_headers(client)

    scheduled_time = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    sched_res = client.post(
        "/api/v1/interviews/",
        headers=headers,
        json={
            "candidate_id": candidate.id,
            "scheduled_at": scheduled_time,
            "duration_minutes": 45,
            "interview_type": "TECHNICAL",
            "generate_invitation": True,
            "expires_in_hours": 48,
        },
    )
    assert sched_res.status_code == 201
    interview_data = sched_res.json()["data"]
    interview_id = interview_data["id"]
    first_token = interview_data["invitation"]["invitation_token"]

    # Raw token must be hashed in DB
    db_interview = test_db.query(Interview).filter(Interview.id == interview_id).first()
    assert db_interview.invitation_token_hash == hash_invitation_token(first_token)
    assert db_interview.invitation_token_hash != first_token

    # Rotate invitation link and ensure old token stops working
    rot_res = client.post(
        f"/api/v1/interviews/{interview_id}/invitation",
        headers=headers,
        json={"expires_in_hours": 24},
    )
    assert rot_res.status_code == 200
    token = rot_res.json()["data"]["invitation_token"]
    assert token != first_token
    assert client.get(f"/api/v1/interviews/session/{first_token}").status_code == 404

    # Public candidate session fetch
    sess_res = client.get(f"/api/v1/interviews/session/{token}")
    assert sess_res.status_code == 200
    assert len(sess_res.json()["data"]["job"]["questions"]) == 2

    # Start session
    start_res = client.post(f"/api/v1/interviews/session/{token}/start")
    assert start_res.status_code == 200
    assert start_res.json()["data"]["interview"]["status"] == "IN_PROGRESS"

    # Submit response for question 0, then update question 0 + submit question 1 and complete
    submit_1 = client.post(
        f"/api/v1/interviews/session/{token}/responses",
        json={
            "responses": [{"question_index": 0, "answer_text": "Initial answer"}],
            "complete_interview": False,
        },
    )
    assert submit_1.status_code == 200
    assert len(submit_1.json()["data"]["submitted_responses"]) == 1

    submit_2 = client.post(
        f"/api/v1/interviews/session/{token}/responses",
        json={
            "responses": [
                {"question_index": 0, "answer_text": "ACID guarantees reliability."},
                {"question_index": 1, "answer_text": "Horizontal scaling and caching."},
            ],
            "complete_interview": True,
        },
    )
    assert submit_2.status_code == 200
    assert submit_2.json()["data"]["interview"]["status"] == "COMPLETED"
    assert len(submit_2.json()["data"]["submitted_responses"]) == 2

    # Completed link cannot be reused
    assert client.get(f"/api/v1/interviews/session/{token}").status_code == 400

    # Admin evaluates interview responses
    eval_res = client.patch(
        f"/api/v1/interviews/{interview_id}/evaluate",
        headers=headers,
        json={
            "summary": "Solid backend fundamentals",
            "response_evaluations": [
                {"question_index": 0, "score": 9.0, "evaluation_notes": "Accurate"},
                {"question_index": 1, "score": 8.0, "evaluation_notes": "Good"},
            ],
        },
    )
    assert eval_res.status_code == 200
    assert eval_res.json()["data"]["overall_score"] == 8.5

    # Final hiring decision
    dec_res = client.patch(
        f"/api/v1/candidates/{candidate.id}/decision",
        headers=headers,
        json={"final_decision": "SELECTED", "decision_notes": "Move to offer"},
    )
    assert dec_res.status_code == 200
    assert dec_res.json()["data"]["recruitment_status"] == "SHORTLISTED"

    # Unified results list & candidate dossier
    results_res = client.get(f"/api/v1/results/?job_id={job.id}", headers=headers)
    assert results_res.status_code == 200
    summary = results_res.json()["data"]["summary"]
    items = results_res.json()["data"]["items"]
    assert summary["total_candidates"] == 1
    assert summary["completed_interviews"] == 1
    assert summary["average_score"] == 8.5
    assert items[0]["latest_interview"]["overall_score"] == 8.5
    assert items[0]["latest_interview"]["response_count"] == 2

    detail_res = client.get(f"/api/v1/results/candidates/{candidate.id}", headers=headers)
    assert detail_res.status_code == 200
    assert len(detail_res.json()["data"]["interviews"][0]["responses"]) == 2


def test_expired_and_cancelled_invitation_links(client, test_db):
    _, _, _, candidate = seed_recruitment_context(test_db)
    headers = auth_headers(client)

    sched_res = client.post(
        "/api/v1/interviews/",
        headers=headers,
        json={
            "candidate_id": candidate.id,
            "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            "generate_invitation": True,
        },
    )
    assert sched_res.status_code == 201
    interview_id = sched_res.json()["data"]["id"]
    token = sched_res.json()["data"]["invitation"]["invitation_token"]

    # Force expiry in DB
    db_interview = test_db.query(Interview).filter(Interview.id == interview_id).first()
    db_interview.invitation_expires_at = datetime.now(timezone.utc).replace(
        tzinfo=None
    ) - timedelta(minutes=5)
    test_db.commit()

    exp_res = client.get(f"/api/v1/interviews/session/{token}")
    assert exp_res.status_code == 410

    # Cancel interview invalidates invitation link
    sched_res_2 = client.post(
        "/api/v1/interviews/",
        headers=headers,
        json={
            "candidate_id": candidate.id,
            "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "generate_invitation": True,
        },
    )
    interview_id_2 = sched_res_2.json()["data"]["id"]
    token_2 = sched_res_2.json()["data"]["invitation"]["invitation_token"]

    cancel_res = client.patch(f"/api/v1/interviews/{interview_id_2}/cancel", headers=headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["data"]["status"] == "CANCELLED"
    assert client.get(f"/api/v1/interviews/session/{token_2}").status_code == 404
