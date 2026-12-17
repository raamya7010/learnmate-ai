from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_user
from app.models import StudentProfile, User
from app.schemas import StudentProfileOut, StudentProfileUpdate

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=StudentProfileOut)
async def get_profile(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
    profile = res.scalar_one_or_none()
    if not profile:
        profile = StudentProfile(user_id=current_user.id, name=current_user.full_name)
        db.add(profile)
        await db.commit()
        await db.refresh(profile)
    return StudentProfileOut.model_validate(profile)


@router.put("", response_model=StudentProfileOut)
async def update_profile(
    payload: StudentProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(StudentProfile).where(StudentProfile.user_id == current_user.id))
    profile = res.scalar_one_or_none()
    if not profile:
        profile = StudentProfile(user_id=current_user.id, name=current_user.full_name)
        db.add(profile)

    for field, val in payload.model_dump(exclude_unset=True).items():
        if val is not None:
            setattr(profile, field, val.strip())

    await db.commit()
    await db.refresh(profile)
    return StudentProfileOut.model_validate(profile)
