from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.models import User, UserRole

router = Router()


async def get_or_create_user(message: Message) -> User | None:
    if message.from_user is None:
        return None

    settings = get_settings()
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one_or_none()

        if user is None:
            role = UserRole.ADMIN if message.from_user.id in settings.admins else UserRole.STUDENT
            user = User(
                telegram_id=message.from_user.id,
                role=role,
                display_name=(message.from_user.full_name or "")[:160],
            )
            session.add(user)
        else:
            # Администратор определяется только конфигурацией сервера.
            if message.from_user.id in settings.admins:
                user.role = UserRole.ADMIN
            user.display_name = (message.from_user.full_name or "")[:160]

        await session.commit()
        await session.refresh(user)
        return user



@router.message(CommandStart())
async def start(message: Message) -> None:
    user = await get_or_create_user(message)

    if user is None:
        return

    if not user.is_active:
        await message.answer("Ваш доступ временно ограничен.")
        return

    from app.keyboards.menus import main_menu

    await message.answer(
        "🎓 Добро пожаловать в онлайн-школу!\n\n"
        "Выберите нужный раздел:",
        reply_markup=main_menu(user.role)
    )


@router.message(Command("me"))
async def my_profile(message: Message) -> None:
    user = await get_or_create_user(message)
    if user is None:
        return
    await message.answer(
        f"Ваш Telegram ID: {user.telegram_id}\n"
        f"Роль: {user.role}\n"
        f"Статус: {'активен' if user.is_active else 'отключён'}"
    )
