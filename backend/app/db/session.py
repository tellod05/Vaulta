from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.db import models  # noqa: F401


def _connect_args() -> dict:
    if settings.DATABASE_URL.startswith("sqlite"):
        return {"check_same_thread": False}
    return {}


engine = create_engine(settings.DATABASE_URL, connect_args=_connect_args())
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _seed_defaults()


def _seed_defaults() -> None:
    from app.core.security import hash_password
    from app.db.models import Role, User

    db = SessionLocal()
    try:
        admin_role = db.query(Role).filter(Role.name == "admin").one_or_none()
        employee_role = db.query(Role).filter(Role.name == "employee").one_or_none()
        manager_role = db.query(Role).filter(Role.name == "manager").one_or_none()
        auditor_role = db.query(Role).filter(Role.name == "auditor").one_or_none()

        if not admin_role:
            admin_role = Role(name="admin")
            db.add(admin_role)
        if not employee_role:
            employee_role = Role(name="employee")
            db.add(employee_role)
        if not manager_role:
            manager_role = Role(name="manager")
            db.add(manager_role)
        if not auditor_role:
            auditor_role = Role(name="auditor")
            db.add(auditor_role)

        db.flush()

        def ensure_user(email: str, password: str, role: Role) -> None:
            u = db.query(User).filter(User.email == email).one_or_none()
            if u:
                return
            db.add(
                User(
                    email=email,
                    password_hash=hash_password(password),
                    role_id=role.id,
                    is_active=True,
                )
            )

        ensure_user("admin@example.com", "admin123", admin_role)
        ensure_user("employee@example.com", "employee123", employee_role)
        ensure_user("manager@example.com", "manager123", manager_role)
        ensure_user("auditor@example.com", "auditor123", auditor_role)

        db.commit()
    finally:
        db.close()

