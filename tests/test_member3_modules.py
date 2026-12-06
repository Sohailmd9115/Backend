from datetime import datetime, timedelta, timezone

from app.auth.security import hash_password
from app.models import (
    Candidate,
    Company,
    Interview,
    InterviewResponse,
    Job,
    User,
)


def _login_headers(client, email: str, password: str = "TestPassword123!") -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['access_token']}"}


def _seed_platform(db):
    master = User(
        full_name="Platform Master",
        email="master@hireiq.com",
        password_hash=hash_password("TestPassword123!"),
        role="MASTER_ADMIN",
        company_id=None,
        status="ACTIVE",
    )
    company_a = Company(company_name="AlphaCorp", email="alpha@alphacorp.com", status="ACTIVE")
    company_b = Company(company_name="BetaCorp", email="beta@betacorp.com", status="ACTIVE")
    db.add_all([master, company_a, company_b])
    db.commit()
    db.refresh(company_a)
    db.refresh(company_b)

    super_a = User(
        full_name="Alpha Super",
        email="super@alphacorp.com",
        password_hash=hash_password("TestPassword123!"),
        role="SUPER_ADMIN",
        company_id=company_a.id,
        status="ACTIVE",
    )
    admin_a = User(
        full_name="Alpha Admin",
        email="admin@alphacorp.com",
        password_hash=hash_password("TestPassword123!"),
        role="ADMIN",
        company_id=company_a.id,
        status="ACTIVE",
    )
    super_b = User(
        full_name="Beta Super",
        email="super@betacorp.com",
        password_hash=hash_password("TestPassword123!"),
        role="SUPER_ADMIN",
        company_id=company_b.id,
        status="ACTIVE",
    )
    db.add_all([super_a, admin_a, super_b])
    db.commit()
    db.refresh(super_a)
    db.refresh(admin_a)
    db.refresh(super_b)

    job_a = Job(
        company_id=company_a.id,
        created_by=admin_a.id,
        title="Senior Python Backend Engineer",
        department="Engineering",
        experience_level="Senior",
        description="Build scalable FastAPI microservices with PostgreSQL, transactions, and caching.",
        requirements="Python, FastAPI, PostgreSQL, SQLAlchemy, Docker",
        questions=[
            {"question": "Explain PostgreSQL ACID transactions and indexing.", "max_score": 10.0},
            {"question": "How do you scale a FastAPI service under high load?", "max_score": 10.0},
        ],
        status="OPEN",
    )
    db.add(job_a)
    db.commit()
    db.refresh(job_a)

    cand_a = Candidate(
        company_id=company_a.id,
        job_id=job_a.id,
        created_by=admin_a.id,
        full_name="Asha Rao",
        email="asha@candidate.com",
        experience_years=5.0,
        skills=["Python", "FastAPI", "PostgreSQL", "Docker"],
        notes="5 years building Python APIs and relational database schemas.",
        source="MANUAL",
        recruitment_status="COMPLETED",
        final_decision="PENDING",
    )
    db.add(cand_a)
    db.commit()
    db.refresh(cand_a)

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    completed_interview = Interview(
        company_id=company_a.id,
        job_id=job_a.id,
        candidate_id=cand_a.id,
        scheduled_by=admin_a.id,
        scheduled_at=now - timedelta(hours=2),
        completed_at=now - timedelta(hours=1),
        duration_minutes=45,
        interview_type="TECHNICAL",
        status="COMPLETED",
    )
    upcoming_interview = Interview(
        company_id=company_a.id,
        job_id=job_a.id,
        candidate_id=cand_a.id,
        scheduled_by=admin_a.id,
        scheduled_at=now + timedelta(hours=6),
        duration_minutes=30,
        interview_type="HR",
        status="SCHEDULED",
    )
    db.add_all([completed_interview, upcoming_interview])
    db.commit()
    db.refresh(completed_interview)
    db.refresh(upcoming_interview)

    db.add_all(
        [
            InterviewResponse(
                interview_id=completed_interview.id,
                question_index=0,
                question_text="Explain PostgreSQL ACID transactions and indexing.",
                answer_text=(
                    "PostgreSQL guarantees ACID properties using WAL logging and MVCC. "
                    "For example, B-tree indexes speed up lookups, while transactions support rollback on failure."
                ),
            ),
            InterviewResponse(
                interview_id=completed_interview.id,
                question_index=1,
                question_text="How do you scale a FastAPI service under high load?",
                answer_text=(
                    "Use async I/O, connection pooling, Redis cache for hot reads, and horizontal replicas "
                    "behind a load balancer while monitoring latency and throughput metrics."
                ),
            ),
        ]
    )
    db.commit()

    return {
        "master": master,
        "company_a": company_a,
        "company_b": company_b,
        "super_a": super_a,
        "admin_a": admin_a,
        "super_b": super_b,
        "job_a": job_a,
        "cand_a": cand_a,
        "completed_interview": completed_interview,
        "upcoming_interview": upcoming_interview,
    }


def test_role_specific_dashboards_and_rbac(client, test_db):
    ctx = _seed_platform(test_db)
    master_h = _login_headers(client, ctx["master"].email)
    super_h = _login_headers(client, ctx["super_a"].email)
    admin_h = _login_headers(client, ctx["admin_a"].email)

    # RBAC checks
    assert client.get("/api/v1/dashboard/master-admin", headers=super_h).status_code == 403
    assert client.get("/api/v1/dashboard/master-admin", headers=admin_h).status_code == 403
    assert client.get("/api/v1/dashboard/super-admin", headers=admin_h).status_code == 403
    assert client.get("/api/v1/dashboard/super-admin", headers=master_h).status_code == 403
    assert client.get("/api/v1/dashboard/admin", headers=super_h).status_code == 403

    # Master Admin dashboard
    m_res = client.get("/api/v1/dashboard/master-admin", headers=master_h)
    assert m_res.status_code == 200
    m_data = m_res.json()["data"]
    assert m_data["companies"]["total"] == 2
    assert m_data["recruitment"]["jobs"]["total"] == 1
    assert m_data["recruitment"]["candidates"]["total"] == 1

    # Super Admin dashboard
    s_res = client.get("/api/v1/dashboard/super-admin", headers=super_h)
    assert s_res.status_code == 200
    s_data = s_res.json()["data"]
    assert s_data["company"]["id"] == ctx["company_a"].id
    assert s_data["team"]["admin_count"] == 1
    assert s_data["credits"]["balance"] == 0

    # Admin dashboard
    a_res = client.get("/api/v1/dashboard/admin", headers=admin_h)
    assert a_res.status_code == 200
    a_data = a_res.json()["data"]
    assert a_data["jobs"]["created_by_me"] == 1
    assert a_data["interviews"]["pending_evaluation"] == 1
    assert len(a_data["interviews"]["upcoming"]) == 1

    # Shared overview endpoint still works
    ov_res = client.get("/api/v1/dashboard/overview", headers=admin_h)
    assert ov_res.status_code == 200


def test_subscription_payment_verification_activation_and_credits(client, test_db):
    ctx = _seed_platform(test_db)
    master_h = _login_headers(client, ctx["master"].email)
    super_a_h = _login_headers(client, ctx["super_a"].email)
    super_b_h = _login_headers(client, ctx["super_b"].email)

    # Create plan
    plan_res = client.post(
        "/api/v1/subscriptions/plans",
        headers=master_h,
        json={
            "code": "PRO_MONTHLY",
            "name": "Pro Monthly",
            "price": "4999.00",
            "billing_interval": "MONTHLY",
            "credits_per_cycle": 10,
            "max_users": 10,
            "max_jobs": 25,
        },
    )
    assert plan_res.status_code == 201
    plan_id = plan_res.json()["data"]["id"]

    # Create subscription for Company A
    sub_res = client.post(
        "/api/v1/subscriptions/",
        headers=super_a_h,
        json={"plan_id": plan_id},
    )
    assert sub_res.status_code == 201
    sub_id = sub_res.json()["data"]["id"]
    assert sub_res.json()["data"]["status"] == "PENDING_PAYMENT"

    # Create payment
    pay_res = client.post(
        "/api/v1/billing/payments",
        headers=super_a_h,
        json={"subscription_id": sub_id, "payment_method": "UPI"},
    )
    assert pay_res.status_code == 201
    pay_id = pay_res.json()["data"]["id"]

    # Cross-company isolation on verify
    assert (
        client.post(
            f"/api/v1/billing/payments/{pay_id}/verify",
            headers=super_b_h,
            json={"status": "SUCCESS"},
        ).status_code
        == 403
    )

    # Verify payment -> activates subscription, allocates 10 credits, issues invoice
    ver_res = client.post(
        f"/api/v1/billing/payments/{pay_id}/verify",
        headers=super_a_h,
        json={"status": "SUCCESS", "auto_generate_invoice": True},
    )
    assert ver_res.status_code == 200
    ver_data = ver_res.json()["data"]
    assert ver_data["payment"]["status"] == "SUCCESS"
    assert ver_data["subscription"]["status"] == "ACTIVE"
    assert ver_data["credit_account"]["balance"] == 10
    assert ver_data["invoice"] is not None

    # Re-verifying a successful payment is rejected
    assert (
        client.post(
            f"/api/v1/billing/payments/{pay_id}/verify",
            headers=super_a_h,
            json={"status": "SUCCESS"},
        ).status_code
        == 409
    )

    # Consume 6 credits -> balance 4 (also triggers low credit notification <= 5)
    consume_res = client.post(
        "/api/v1/billing/credits/consume",
        headers=super_a_h,
        json={"amount": 6, "description": "AI batch screening"},
    )
    assert consume_res.status_code == 200
    assert consume_res.json()["data"]["account"]["balance"] == 4

    # Insufficient credit check (402)
    fail_consume = client.post(
        "/api/v1/billing/credits/consume",
        headers=super_a_h,
        json={"amount": 10, "description": "Too many credits"},
    )
    assert fail_consume.status_code == 402

    # Master Admin top-up
    adj_res = client.post(
        "/api/v1/billing/credits/adjust",
        headers=master_h,
        json={
            "company_id": ctx["company_a"].id,
            "amount": 15,
            "transaction_type": "TOPUP",
            "description": "Bonus enterprise credits",
        },
    )
    assert adj_res.status_code == 200
    assert adj_res.json()["data"]["account"]["balance"] == 19

    # Balance & transaction history
    bal_res = client.get("/api/v1/billing/credits/balance", headers=super_a_h)
    assert bal_res.status_code == 200
    assert bal_res.json()["data"]["balance"] == 19

    tx_res = client.get("/api/v1/billing/credits/transactions", headers=super_a_h)
    assert tx_res.status_code == 200
    assert len(tx_res.json()["data"]) == 3


def test_ai_integration_evaluation_retrieval_and_results_sync(client, test_db):
    ctx = _seed_platform(test_db)
    super_a_h = _login_headers(client, ctx["super_a"].email)
    super_b_h = _login_headers(client, ctx["super_b"].email)
    master_h = _login_headers(client, ctx["master"].email)

    # Top up credits for company A so we can test AI + credit deduction together
    client.post(
        "/api/v1/billing/credits/adjust",
        headers=master_h,
        json={
            "company_id": ctx["company_a"].id,
            "amount": 5,
            "transaction_type": "TOPUP",
            "description": "AI test credits",
        },
    )

    status_res = client.get("/api/v1/ai/status", headers=super_a_h)
    assert status_res.status_code == 200
    assert status_res.json()["data"]["active_provider"] == "LOCAL_FALLBACK"

    # Evaluate interview with credit deduction
    eval_res = client.post(
        f"/api/v1/ai/evaluate-interview/{ctx['completed_interview'].id}",
        headers=super_a_h,
        json={"apply_to_interview": True, "consume_credits": True, "credit_cost": 1},
    )
    assert eval_res.status_code == 201
    ev_data = eval_res.json()["data"]
    assert ev_data["overall_score"] > 0
    assert ev_data["credits_used"] == 1
    assert len(ev_data["response_scores"]) == 2

    # Credit balance should now be 4
    bal = client.get("/api/v1/billing/credits/balance", headers=super_a_h).json()["data"]["balance"]
    assert bal == 4

    # Member 2 results endpoint reflects updated interview score
    m2_res = client.get(
        f"/api/v1/results/candidates/{ctx['cand_a'].id}",
        headers=super_a_h,
    )
    assert m2_res.status_code == 200
    matched_interview = next(
        i for i in m2_res.json()["data"]["interviews"]
        if i["id"] == ctx["completed_interview"].id
    )
    assert matched_interview["overall_score"] == ev_data["overall_score"]

    # Screen candidate
    scr_res = client.post(
        f"/api/v1/ai/screen-candidate/{ctx['cand_a'].id}",
        headers=super_a_h,
        json={"resume_text": "Python FastAPI PostgreSQL SQLAlchemy Docker microservices"},
    )
    assert scr_res.status_code == 201
    assert scr_res.json()["data"]["evaluation_type"] == "RESUME_SCREENING"

    # Generate questions
    q_res = client.post(
        "/api/v1/ai/generate-questions",
        headers=super_a_h,
        json={"job_id": ctx["job_a"].id, "count": 3},
    )
    assert q_res.status_code == 200
    assert len(q_res.json()["data"]["questions"]) == 3

    # AI Evaluation retrieval + cross-company isolation
    list_res = client.get("/api/v1/ai/evaluations", headers=super_a_h)
    assert list_res.status_code == 200
    assert len(list_res.json()["data"]) == 2

    assert (
        client.get(
            f"/api/v1/ai/evaluations/{ev_data['id']}",
            headers=super_b_h,
        ).status_code
        == 403
    )

    cand_eval_res = client.get(
        f"/api/v1/ai/candidates/{ctx['cand_a'].id}/evaluations",
        headers=super_a_h,
    )
    assert cand_eval_res.status_code == 200
    assert len(cand_eval_res.json()["data"]["ai_evaluations"]) == 2
    assert len(cand_eval_res.json()["data"]["interviews"]) == 2


def test_notifications_reminders_audit_logs_and_analytics(client, test_db):
    ctx = _seed_platform(test_db)
    super_a_h = _login_headers(client, ctx["super_a"].email)
    admin_a_h = _login_headers(client, ctx["admin_a"].email)
    super_b_h = _login_headers(client, ctx["super_b"].email)

    # Create notification
    n_res = client.post(
        "/api/v1/notifications/",
        headers=super_a_h,
        json={
            "user_id": ctx["admin_a"].id,
            "notification_type": "SYSTEM",
            "channel": "IN_APP",
            "title": "Review Pending Candidate",
            "message": "Please review Asha Rao's interview.",
        },
    )
    assert n_res.status_code == 201
    notif_id = n_res.json()["data"]["id"]

    # Generate reminders for upcoming interview (within 24h)
    rem_res = client.post(
        "/api/v1/notifications/reminders/generate",
        headers=admin_a_h,
        json={"hours_ahead": 24, "subscription_days_ahead": 7},
    )
    assert rem_res.status_code == 200
    assert rem_res.json()["data"]["generated_count"] == 1

    # Second call deduplicates
    rem_dup = client.post(
        "/api/v1/notifications/reminders/generate",
        headers=admin_a_h,
        json={"hours_ahead": 24, "subscription_days_ahead": 7},
    )
    assert rem_dup.json()["data"]["generated_count"] == 0

    # List & mark read & dismiss
    n_list = client.get("/api/v1/notifications/", headers=admin_a_h)
    assert n_list.status_code == 200
    assert n_list.json()["data"]["unread_count"] == 2

    assert (
        client.patch(
            f"/api/v1/notifications/{notif_id}/read",
            headers=admin_a_h,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/notifications/read-all",
            headers=admin_a_h,
        ).status_code
        == 200
    )

    due_res = client.get("/api/v1/notifications/reminders/due", headers=admin_a_h)
    assert due_res.status_code == 200
    assert len(due_res.json()["data"]) == 1
    rem_id = due_res.json()["data"][0]["id"]
    assert (
        client.patch(
            f"/api/v1/notifications/{rem_id}/dismiss",
            headers=admin_a_h,
        ).status_code
        == 200
    )

    # Audit logs & activity feed
    audit_res = client.get("/api/v1/audit/logs", headers=super_a_h)
    assert audit_res.status_code == 200
    assert audit_res.json()["data"]["total"] >= 2

    # Beta Corp sees 0 Alpha Corp logs
    beta_audit = client.get("/api/v1/audit/logs", headers=super_b_h)
    assert beta_audit.status_code == 200
    assert beta_audit.json()["data"]["total"] == 0

    feed_res = client.get("/api/v1/audit/activity-feed", headers=super_a_h)
    assert feed_res.status_code == 200
    assert len(feed_res.json()["data"]) >= 3

    # Analytics & reports
    rec_res = client.get("/api/v1/analytics/recruitment", headers=admin_a_h)
    assert rec_res.status_code == 200
    assert rec_res.json()["data"]["funnel"]["total_candidates"] == 1

    # Billing analytics restricted for ADMIN, allowed for SUPER_ADMIN
    assert client.get("/api/v1/analytics/billing", headers=admin_a_h).status_code == 403
    assert client.get("/api/v1/analytics/billing", headers=super_a_h).status_code == 200

    ai_analytics = client.get("/api/v1/analytics/ai-usage", headers=admin_a_h)
    assert ai_analytics.status_code == 200

    summary_res = client.get("/api/v1/analytics/reports/summary", headers=super_a_h)
    assert summary_res.status_code == 200

    csv_res = client.get(
        "/api/v1/analytics/reports/export?report_type=recruitment&format=csv",
        headers=super_a_h,
    )
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "Asha Rao" in csv_res.text

    json_res = client.get(
        "/api/v1/analytics/reports/export?report_type=recruitment&format=json",
        headers=super_a_h,
    )
    assert json_res.status_code == 200
    assert json_res.json()["data"]["count"] == 1
