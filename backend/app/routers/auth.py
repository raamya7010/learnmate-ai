from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_user
from app.models import StudentProfile, User
from app.schemas import AuthResponse, LoginRequest, RegisterRequest, UserOut
from app.services.auth_service import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()


def _set_auth_cookie(response: Response, token: str) -> None:
    is_prod = settings.APP_ENV == "production"
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        secure=is_prod,
        samesite="none" if is_prod else "lax",
        max_age=settings.JWT_EXPIRE_MINUTES * 60,
        path="/",
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, response: Response, db: AsyncSession = Depends(get_db)):
    existing = await db.execute(select(User).where(User.email == payload.email.lower().strip()))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=payload.email.lower().strip(),
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
    )
    db.add(user)
    await db.flush()

    profile = StudentProfile(user_id=user.id, name=user.full_name)
    db.add(profile)
    await db.commit()

    res = await db.execute(
        select(User).options(selectinload(User.profile)).where(User.id == user.id)
    )
    created_user = res.scalar_one()
    token = create_access_token(created_user.id)
    _set_auth_cookie(response, token)
    return AuthResponse(access_token=token, user=UserOut.model_validate(created_user))


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    res = await db.execute(
        select(User)
        .options(selectinload(User.profile))
        .where(User.email == payload.email.lower().strip())
    )
    user = res.scalar_one_or_none()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user.id)
    _set_auth_cookie(response, token)
    return AuthResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/logout")
async def logout(response: Response):
    is_prod = settings.APP_ENV == "production"
    response.delete_cookie(
        key="access_token",
        path="/",
        samesite="none" if is_prod else "lax",
        secure=is_prod,
    )
    return {"message": "Logged out successfully."}


@router.get("/me", response_model=UserOut)
async def me(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(
        select(User).options(selectinload(User.profile)).where(User.id == current_user.id)
    )
    user = res.scalar_one()
    return UserOut.model_validate(user)
