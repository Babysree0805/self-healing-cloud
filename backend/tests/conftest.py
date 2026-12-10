import os
import pytest
from app.core.database import Base, engine, SessionLocal
from app.main import seed_database
from app.core.security import create_access_token
from app.models.user import User


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    # Ensure clean schema & reset service baselines for reproducible test runs
    Base.metadata.create_all(bind=engine)
    seed_database()
    from app.models.service import Service
    db = SessionLocal()
    try:
        for srv in db.query(Service).all():
            srv.status = "HEALTHY"
            srv.health = 100.0
            srv.cpu_usage = 18.0
            srv.memory_usage = 28.0
            srv.latency_ms = 42.0
            srv.error_rate = 0.0
        db.commit()
    finally:
        db.close()


@pytest.fixture(scope="session")
def sre_auth_headers():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "sre_lead").first()
        token = create_access_token(
            subject=user.user_id if user else "sre_lead",
            role="sre_engineer",
            username="sre_lead",
        )
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


@pytest.fixture(scope="session")
def admin_auth_headers():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "admin").first()
        token = create_access_token(
            subject=user.user_id if user else "admin",
            role="admin",
            username="admin",
        )
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


@pytest.fixture(scope="session")
def viewer_auth_headers():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "viewer_ops").first()
        token = create_access_token(
            subject=user.user_id if user else "viewer_ops",
            role="viewer",
            username="viewer_ops",
        )
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()
