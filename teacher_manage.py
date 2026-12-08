
from aiogram import Router, F
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.db import SessionLocal
from app.models import User, UserRole

router = Router()


async def is_admin(telegram_id: int) -> bool:
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == telegram_id)
        )
        user = result.scalar_one_or_none()

        return (
            user is not None
            and user.is_active
            and user.role == UserRole.ADMIN
        )


def navigation_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ В админ-панель", callback_data="admin_panel")
    return kb


# Главное меню управления преподавателями
@router.callback_query(F.data == "manage_teachers")
async def manage_teachers(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    kb = InlineKeyboardBuilder()
    kb.button(
        text="➕ Назначить преподавателя",
        callback_data="teacher_assign_list"
    )
    kb.button(
        text="➖ Снять преподавателя",
        callback_data="teacher_remove_list"
    )
    kb.button(
        text="⬅️ В админ-панель",
        callback_data="admin_panel"
    )
    kb.adjust(1)

    await callback.message.edit_text(
        "👨‍🏫 Управление преподавателями\n\n"
        "Выберите действие:",
        reply_markup=kb.as_markup()
    )
    await callback.answer()


# Список учеников для назначения
@router.callback_query(F.data == "teacher_assign_list")
async def teacher_assign_list(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.role == UserRole.STUDENT,
                User.is_active.is_(True),
                User.telegram_id != callback.bot.id
            ).order_by(User.created_at.desc()).limit(30)
        )
        students = result.scalars().all()

        kb = InlineKeyboardBuilder()

        for student in students:
            name = student.display_name or str(student.telegram_id)
            kb.button(
                text=f"👤 {name[:35]}",
                callback_data=f"teacher_assign:{student.id}"
            )

    if not students:
        text = "Нет пользователей, которых можно назначить преподавателями."
    else:
        text = "➕ Выберите пользователя для назначения преподавателем:"

    kb.button(text="⬅️ Назад", callback_data="manage_teachers")
    kb.adjust(1)

    await callback.message.edit_text(
        text,
        reply_markup=kb.as_markup()
    )
    await callback.answer()


# Назначение преподавателя
@router.callback_query(F.data.startswith("teacher_assign:"))
async def assign_teacher(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        user_id = int(callback.data.split(":", 1)[1])
    except (ValueError, AttributeError):
        await callback.answer("Некорректный пользователь.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()

        if (
            user is None
            or not user.is_active
            or user.telegram_id == callback.bot.id
            or user.role != UserRole.STUDENT
        ):
            await callback.answer(
                "Пользователь недоступен для назначения.",
                show_alert=True
            )
            return

        user.role = UserRole.TEACHER
        name = user.display_name or str(user.telegram_id)
        await session.commit()

    kb = InlineKeyboardBuilder()
    kb.button(
        text="⬅️ Управление преподавателями",
        callback_data="manage_teachers"
    )
    kb.adjust(1)

    await callback.message.edit_text(
        f"✅ Преподаватель назначен!\n\nИмя: {name}",
        reply_markup=kb.as_markup()
    )
    await callback.answer("Готово!")


# Список действующих преподавателей
@router.callback_query(F.data == "teacher_remove_list")
async def teacher_remove_list(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.role == UserRole.TEACHER,
                User.is_active.is_(True),
                User.telegram_id != callback.bot.id
            ).order_by(User.display_name)
        )
        teachers = result.scalars().all()

        kb = InlineKeyboardBuilder()

        for teacher in teachers:
            name = teacher.display_name or str(teacher.telegram_id)
            kb.button(
                text=f"➖ {name[:35]}",
                callback_data=f"teacher_remove:{teacher.id}"
            )

    if not teachers:
        text = "Сейчас нет назначенных преподавателей."
    else:
        text = "➖ Выберите преподавателя, которого нужно снять с должности:"

    kb.button(text="⬅️ Назад", callback_data="manage_teachers")
    kb.adjust(1)

    await callback.message.edit_text(
        text,
        reply_markup=kb.as_markup()
    )
    await callback.answer()


# Снятие преподавателя с должности
@router.callback_query(F.data.startswith("teacher_remove:"))
async def remove_teacher(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        user_id = int(callback.data.split(":", 1)[1])
    except (ValueError, AttributeError):
        await callback.answer("Некорректный пользователь.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(User.id == user_id)
        )
        user = result.scalar_one_or_none()

        if (
            user is None
            or not user.is_active
            or user.role != UserRole.TEACHER
        ):
            await callback.answer(
                "Преподаватель не найден.",
                show_alert=True
            )
            return

        user.role = UserRole.STUDENT
        name = user.display_name or str(user.telegram_id)
        await session.commit()

    kb = InlineKeyboardBuilder()
    kb.button(
        text="⬅️ Управление преподавателями",
        callback_data="manage_teachers"
    )
    kb.adjust(1)

    await callback.message.edit_text(
        f"✅ Преподаватель снят с должности.\n\n"
        f"Имя: {name}\n"
        f"Теперь роль пользователя — ученик.",
        reply_markup=kb.as_markup()
    )
    await callback.answer("Роль изменена!")

