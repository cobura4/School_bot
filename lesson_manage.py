
from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, func

from app.db import SessionLocal
from app.models import User, UserRole, Course, Lesson

router = Router()


class LessonCreation(StatesGroup):
    waiting_title = State()
    waiting_video = State()


async def is_admin_id(telegram_id: int) -> bool:
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.telegram_id == telegram_id,
                User.is_active.is_(True)
            )
        )
        user = result.scalar_one_or_none()
        return user is not None and user.role == UserRole.ADMIN


async def is_admin(callback: CallbackQuery) -> bool:
    return await is_admin_id(callback.from_user.id)


@router.callback_query(F.data == "manage_lessons")
async def manage_lessons(callback: CallbackQuery):
    if not await is_admin(callback):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).order_by(Course.id.desc())
        )
        courses = result.scalars().all()

    builder = InlineKeyboardBuilder()

    for course in courses:
        builder.button(
            text=f"📘 {course.title}",
            callback_data=f"lesson_course:{course.id}"
        )

    builder.button(
        text="⬅️ Назад",
        callback_data="admin_panel"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        "📚 Управление уроками\n\nВыберите курс:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("lesson_course:"))
async def lesson_course(callback: CallbackQuery, state: FSMContext):
    if not await is_admin(callback):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    await state.clear()

    try:
        course_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный курс.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()

        if course is None:
            await callback.answer("Курс не найден.", show_alert=True)
            return

        result = await session.execute(
            select(Lesson)
            .where(Lesson.course_id == course_id)
            .order_by(Lesson.position)
        )
        lessons = result.scalars().all()

    builder = InlineKeyboardBuilder()

    for lesson in lessons:
        status = "✅" if lesson.is_published else "📝"
        builder.button(
            text=f"{status} {lesson.position}. {lesson.title}",
            callback_data=f"lesson_view:{lesson.id}"
        )

    builder.button(
        text="➕ Добавить урок",
        callback_data=f"lesson_add:{course_id}"
    )
    builder.button(
        text="⬅️ К курсам",
        callback_data="manage_lessons"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        f"📘 {course.title}\n\n"
        f"Уроков: {len(lessons)}\n"
        "Выберите урок или добавьте новый:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("lesson_add:"))
async def lesson_add(callback: CallbackQuery, state: FSMContext):
    if not await is_admin(callback):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        course_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный курс.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()

    if course is None:
        await callback.answer("Курс не найден.", show_alert=True)
        return

    await state.clear()
    await state.update_data(course_id=course_id)
    await state.set_state(LessonCreation.waiting_title)

    await callback.message.edit_text(
        f"➕ Новый урок для курса «{course.title}»\n\n"
        "Отправьте название урока сообщением.",
        reply_markup=None
    )
    await callback.answer()


@router.message(LessonCreation.waiting_title)
async def lesson_title(message: Message, state: FSMContext):
    if message.from_user is None or not await is_admin_id(message.from_user.id):
        await state.clear()
        await message.answer("Нет доступа.")
        return

    title = (message.text or "").strip()

    if not title or len(title) > 200:
        await message.answer(
            "Название должно содержать от 1 до 200 символов. Попробуйте ещё раз."
        )
        return

    await state.update_data(lesson_title=title)
    await state.set_state(LessonCreation.waiting_video)

    await message.answer(
        "✅ Название сохранено.\n\n"
        "Теперь отправьте видео урока обычным видеофайлом Telegram."
    )


@router.message(LessonCreation.waiting_video, F.video)
async def lesson_video(message: Message, state: FSMContext):
    if message.from_user is None or not await is_admin_id(message.from_user.id):
        await state.clear()
        await message.answer("Нет доступа.")
        return

    data = await state.get_data()
    course_id = data.get("course_id")
    title = data.get("lesson_title")

    if not course_id or not title:
        await state.clear()
        await message.answer("Данные урока потеряны. Начните создание заново.")
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()

        if course is None:
            await state.clear()
            await message.answer("Курс не найден. Начните заново.")
            return

        result = await session.execute(
            select(func.max(Lesson.position)).where(
                Lesson.course_id == course_id
            )
        )
        last_position = result.scalar_one() or 0

        lesson = Lesson(
            course_id=course_id,
            title=title,
            position=last_position + 1,
            video_asset_key=message.video.file_id,
            is_published=False
        )

        session.add(lesson)
        await session.commit()

    await state.clear()

    builder = InlineKeyboardBuilder()
    builder.button(
        text="📚 К урокам курса",
        callback_data=f"lesson_course:{course_id}"
    )

    await message.answer(
        f"✅ Урок «{title}» сохранён!\n\n"
        "Видео загружено. Урок пока находится в черновиках.",
        reply_markup=builder.as_markup()
    )


@router.message(LessonCreation.waiting_video)
async def lesson_video_invalid(message: Message):
    await message.answer(
        "Пожалуйста, отправьте именно видео Telegram, а не ссылку или документ."
    )


@router.callback_query(F.data.startswith("lesson_view:"))
async def lesson_view(callback: CallbackQuery):
    if not await is_admin(callback):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        lesson_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный урок.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Lesson).where(Lesson.id == lesson_id)
        )
        lesson = result.scalar_one_or_none()

        if lesson is None:
            await callback.answer("Урок не найден.", show_alert=True)
            return

        course_id = lesson.course_id
        title = lesson.title
        position = lesson.position
        published = lesson.is_published
        has_video = bool(lesson.video_asset_key)

    builder = InlineKeyboardBuilder()

    if not published and has_video:
        builder.button(
            text="✅ Опубликовать урок",
            callback_data=f"lesson_publish:{lesson_id}"
        )

    builder.button(
        text="⬅️ К урокам курса",
        callback_data=f"lesson_course:{course_id}"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        f"🎬 Урок {position}: {title}\n\n"
        f"Видео: {'Загружено' if has_video else 'Нет видео'}\n"
        f"Статус: {'Опубликован' if published else 'Черновик'}",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("lesson_publish:"))
async def lesson_publish(callback: CallbackQuery):
    if not await is_admin(callback):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        lesson_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный урок.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Lesson).where(Lesson.id == lesson_id)
        )
        lesson = result.scalar_one_or_none()

        if lesson is None or not lesson.video_asset_key:
            await callback.answer(
                "Урок не найден или видео не загружено.",
                show_alert=True
            )
            return

        lesson.is_published = True
        course_id = lesson.course_id
        await session.commit()

    await callback.answer("Урок опубликован!")

    await callback.message.edit_text(
        "✅ Урок опубликован!",
        reply_markup=InlineKeyboardBuilder()
        .button(
            text="⬅️ К урокам курса",
            callback_data=f"lesson_course:{course_id}"
        )
        .as_markup()
    )

