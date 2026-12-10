import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.chaos.chaos_engine import chaos_engine
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_current_user_payload,
    get_password_hash,
    verify_password,
)
from app.governance.policy_guard import record_audit_event
from app.models.user import User
from app.schemas.schemas import TokenResponse, UserCreate, UserLogin, UserResponse

router = APIRouter(prefix="/auth", tags=["Auth Service"])


@router.post("/register", response_model=UserResponse)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    chaos_engine.enforce_chaos("auth-service")
    existing = (
        db.query(User)
        .filter((User.username == user_in.username) | (User.email == user_in.email))
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Username or email already registered")

    # Enforce least-privilege default for self-registration (never grant admin/sre_engineer via open signup)
    safe_role = user_in.role if user_in.role in {"rider", "viewer"} else "viewer"
    user = User(
        user_id=str(uuid.uuid4()),
        username=user_in.username,
        email=user_in.email,
        password=get_password_hash(user_in.password),
        role=safe_role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    record_audit_event(
        incident_id=None,
        actor=user.username,
        actor_role=user.role,
        event_type="AUTH",
        target_resource=f"user/{user.username}",
        action="REGISTER",
        decision="ALLOWED",
    )
    return user


@router.post("/login", response_model=TokenResponse)
def login(login_data: UserLogin, db: Session = Depends(get_db)):
    chaos_engine.enforce_chaos("auth-service")
    user = db.query(User).filter(User.username == login_data.username).first()

    if not user or not verify_password(login_data.password, user.password):
        record_audit_event(
            incident_id=None,
            actor=login_data.username,
            actor_role="anonymous",
            event_type="AUTH",
            target_resource=f"user/{login_data.username}",
            action="LOGIN_FAILED",
            decision="DENIED",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(subject=user.user_id, role=user.role, username=user.username)
    record_audit_event(
        incident_id=None,
        actor=user.username,
        actor_role=user.role,
        event_type="AUTH",
        target_resource=f"user/{user.username}",
        action="LOGIN_SUCCESS",
        decision="ALLOWED",
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
def get_current_user_info(
    payload: dict = Depends(get_current_user_payload),
    db: Session = Depends(get_db),
):
    chaos_engine.enforce_chaos("auth-service")
    user = db.query(User).filter(User.user_id == payload.get("sub")).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user
