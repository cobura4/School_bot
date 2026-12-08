
from aiogram import Router, F
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload

from app.db import SessionLocal
from app.models import User, UserRole, Course, Enrollment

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


def parse_course_id(data: str) -> int | None:
    try:
        return int(data.split(":", 1)[1])
    except (ValueError, IndexError, AttributeError):
        return None


# Список курсов
@router.callback_query(F.data == "manage_courses")
async def manage_courses(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course)
            .order_by(Course.id.desc())
            .limit(30)
        )
        courses = result.scalars().all()

        kb = InlineKeyboardBuilder()

        for course in courses:
            status = "🟢" if course.is_published else "📝"
            kb.button(
                text=f"{status} {course.title[:35]}",
                callback_data=f"course_view:{course.id}"
            )

    if not courses:
        text = "📚 Курсов пока нет.\nСоздайте первый курс в панели администратора."
    else:
        text = (
            "📚 Управление курсами\n\n"
            "🟢 Опубликован\n"
            "📝 Черновик\n\n"
            "Выберите курс:"
        )

    kb.button(
        text="⬅️ В админ-панель",
        callback_data="admin_panel"
    )
    kb.adjust(1)

    await callback.message.edit_text(
        text,
        reply_markup=kb.as_markup()
    )
    await callback.answer()


# Подробная информация о курсе
@router.callback_query(F.data.startswith("course_view:"))
async def course_view(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    course_id = parse_course_id(callback.data)
    if course_id is None:
        await callback.answer("Некорректный ID курса.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course)
            .options(selectinload(Course.teacher))
            .where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()

        if course is None:
            await callback.answer("Курс не найден.", show_alert=True)
            return

        title = course.title
        description = course.description or "Не указано"
        duration = course.duration or "Не указана"
        price = course.price_minor
        teacher_name = (
            course.teacher.display_name
            or str(course.teacher.telegram_id)
        )
        published = course.is_published

        result = await session.execute(
            select(func.count(Enrollment.id)).where(
                Enrollment.course_id == course_id
            )
        )
        students_count = result.scalar_one()

    status = "🟢 Опубликован" if published else "📝 Черновик"

    kb = InlineKeyboardBuilder()

    if published:
        kb.button(
            text="📴 Снять с публикации",
            callback_data=f"course_toggle:{course_id}"
        )
    else:
        kb.button(
            text="📢 Опубликовать",
            callback_data=f"course_toggle:{course_id}"
        )

    kb.button(
        text="🗑 Удалить черновик",
        callback_data=f"course_delete:{course_id}"
    )
    kb.button(
        text="⬅️ К списку курсов",
        callback_data="manage_courses"
    )
    kb.adjust(1)

    await callback.message.edit_text(
        f"📚 {title}\n\n"
        f"Описание: {description}\n\n"
        f"Длительность: {duration}\n"
        f"Стоимость: {price} ⭐\n"
        f"Преподаватель: {teacher_name}\n"
        f"Ученики: {students_count}\n"
        f"Статус: {status}",
        reply_markup=kb.as_markup()
    )
    await callback.answer()


# Публикация или снятие с публикации
@router.callback_query(F.data.startswith("course_toggle:"))
async def course_toggle(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    course_id = parse_course_id(callback.data)
    if course_id is None:
        await callback.answer("Некорректный ID курса.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()

        if course is None:
            await callback.answer("Курс не найден.", show_alert=True)
            return

        course.is_published = not course.is_published
        new_status = course.is_published
        await session.commit()

    
    await course_view(callback)


# Запрос подтверждения удаления
@router.callback_query(F.data.startswith("course_delete:"))
async def course_delete(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    course_id = parse_course_id(callback.data)
    if course_id is None:
        await callback.answer("Некорректный ID курса.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()

        if course is None:
            await callback.answer("Курс не найден.", show_alert=True)
            return

        title = course.title

        result = await session.execute(
            select(func.count(Enrollment.id)).where(
                Enrollment.course_id == course_id
            )
        )
        students_count = result.scalar_one()

    if students_count > 0:
        await callback.answer(
            "У курса уже есть ученики. Снимите его с публикации вместо удаления.",
            show_alert=True
        )
        return

    kb = InlineKeyboardBuilder()
    kb.button(
        text="🗑 Да, удалить",
        callback_data=f"course_delete_yes:{course_id}"
    )
    kb.button(
        text="❌ Отмена",
        callback_data=f"course_view:{course_id}"
    )
    kb.adjust(1)

    await callback.message.edit_text(
        f"Вы действительно хотите удалить курс «{title}»?\n\n"
        "Это действие нельзя отменить.",
        reply_markup=kb.as_markup()
    )
    await callback.answer()


# Подтверждение удаления
@router.callback_query(F.data.startswith("course_delete_yes:"))
async def course_delete_yes(callback: CallbackQuery):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    course_id = parse_course_id(callback.data)
    if course_id is None:
        await callback.answer("Некорректный ID курса.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()

        if course is None:
            await callback.answer("Курс уже удалён.", show_alert=True)
            return

        result = await session.execute(
            select(func.count(Enrollment.id)).where(
                Enrollment.course_id == course_id
            )
        )
        students_count = result.scalar_one()

        if students_count > 0:
            await callback.answer(
                "У курса появились ученики. Удаление отменено.",
                show_alert=True
            )
            return

        await session.delete(course)
        await session.commit()

    kb = InlineKeyboardBuilder()
    kb.button(
        text="⬅️ К списку курсов",
        callback_data="manage_courses"
    )

    await callback.message.edit_text(
        "✅ Черновик курса удалён.",
        reply_markup=kb.as_markup()
    )
    await callback.answer("Удалено!")
