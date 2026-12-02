from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..db import get_db
from ..models import MODULES, User
from ..security import current_user, hash_password, make_token, require_main_admin, verify_password

router = APIRouter(prefix="/api", tags=["login and users"])


@router.post("/auth/login", response_model=schemas.TokenOut)
def login(body: schemas.LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return {"token": make_token(user), "user": user}


@router.get("/auth/me", response_model=schemas.UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.post("/auth/change-password", status_code=204)
def change_password(
    body: schemas.PasswordChange, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is wrong")
    user = db.get(User, user.id)
    user.password_hash = hash_password(body.new_password)
    db.commit()


@router.get("/modules")
def modules(_: User = Depends(current_user)):
    return MODULES


@router.get("/users", response_model=list[schemas.UserOut])
def list_users(_: User = Depends(require_main_admin), db: Session = Depends(get_db)):
    return db.scalars(select(User).order_by(User.name)).all()


@router.post("/users", response_model=schemas.UserOut, status_code=201)
def create_user(
    body: schemas.UserCreate, _: User = Depends(require_main_admin), db: Session = Depends(get_db)
):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "A user with this email already exists")
    user = User(
        name=body.name,
        email=email,
        password_hash=hash_password(body.password),
        job_title=body.job_title,
        modules=body.modules,
        active=body.active,
    )
    db.add(user)
    db.commit()
    return user


@router.put("/users/{user_id}", response_model=schemas.UserOut)
def update_user(
    user_id: int,
    body: schemas.UserUpdate,
    admin: User = Depends(require_main_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    if user.is_main_admin and not body.active:
        raise HTTPException(400, "The main administrator cannot be deactivated")
    user.name = body.name
    user.job_title = body.job_title
    user.modules = body.modules
    user.active = body.active
    if body.password:
        user.password_hash = hash_password(body.password)
    db.commit()
    return user
