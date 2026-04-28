from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.security import create_access_token, verify_password
from app.db.deps import get_db
from app.db.models import User
from app.schemas import LoginRequest, MeResponse, TokenResponse
from app.core.auth import get_current_user


router = APIRouter()


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.query(User).filter(User.email == payload.email).one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        write_audit_log(
            db=db,
            request=request,
            actor_user_id=user.id if user else None,
            action="auth.login",
            outcome="denied",
            metadata={"email": payload.email},
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token = create_access_token(subject=user.email, role=user.role.name)
    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="auth.login",
        outcome="success",
    )
    return TokenResponse(access_token=token)


@router.get("/me", response_model=MeResponse)
def me(user: User = Depends(get_current_user)) -> MeResponse:
    return MeResponse(id=user.id, email=user.email, role=user.role.name)

