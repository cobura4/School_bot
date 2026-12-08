from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from sqlalchemy import select

from app.db import SessionLocal
from app.models import User, UserRole
from app.security import require_admin

router = Router()


@router.message(Command("admin"))
async def admin_panel(message: Message) -> None:
    if not await require_admin(message):
        return
    async with SessionLocal() as session:
        users = (await session.execute(select(User))).scalars().all()
    counts = {role.value: 0 for role in UserRole}
    for user in users:
        counts[user.role] = counts.get(user.role, 0) + 1
    await message.answer(
        "Панель администратора\n"
        f"Всего пользователей: {len(users)}\n"
        f"Администраторов: {counts.get('admin', 0)}\n"
        f"Преподавателей: {counts.get('teacher', 0)}\n"
        f"Учеников: {counts.get('student', 0)}\n\n"
        "Назначить преподавателя: /grant_teacher TELEGRAM_ID"
    )


@router.message(Command("grant_teacher"))
async def grant_teacher(message: Message) -> None:
    if not await require_admin(message):
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /grant_teacher TELEGRAM_ID")
        return

    telegram_id = int(parts[1])
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == telegram_id)
        )
        user = result.scalar_one_or_none()
        if user is None:
            await message.answer("Пользователь ещё не запускал бота. Попросите его отправить /start.")
            return
        if user.role == UserRole.ADMIN:
            await message.answer("Нельзя менять роль администратора этой командой.")
            return
        user.role = UserRole.TEACHER
        await session.commit()

    await message.answer(f"Пользователь {telegram_id} назначен преподавателем.")
