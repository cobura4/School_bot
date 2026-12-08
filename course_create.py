
from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.db import SessionLocal
from app.models import User, UserRole, Course

router = Router()


class CreateCourse(StatesGroup):
    title = State()
    description = State()
    duration = State()
    price = State()
    teacher = State()


def cancel_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отмена", callback_data="cancel_course")
    return kb.as_markup()


@router.callback_query(F.data == "create_course")
async def start_create_course(callback: CallbackQuery, state: FSMContext):
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = result.scalar_one_or_none()

        if user is None or user.role != UserRole.ADMIN or not user.is_active:
            await callback.answer("Нет доступа", show_alert=True)
            return

    await state.clear()
    await state.set_state(CreateCourse.title)
    await callback.message.answer(
        "➕ Создание курса\n\nВведите название курса:",
        reply_markup=cancel_keyboard()
    )
    await callback.answer()


@router.message(CreateCourse.title)
async def enter_title(message: Message, state: FSMContext):
    title = (message.text or "").strip()
    if not title or len(title) > 200:
        await message.answer("Название должно содержать от 1 до 200 символов.")
        return

    await state.update_data(title=title)
    await state.set_state(CreateCourse.description)
    await message.answer("Введите описание курса:")


@router.message(CreateCourse.description)
async def enter_description(message: Message, state: FSMContext):
    description = (message.text or "").strip()
    if len(description) > 4000:
        await message.answer("Описание слишком длинное. Максимум 4000 символов.")
        return

    await state.update_data(description=description)
    await state.set_state(CreateCourse.duration)
    await message.answer("Укажите длительность курса, например: 4 недели.")


@router.message(CreateCourse.duration)
async def enter_duration(message: Message, state: FSMContext):
    duration = (message.text or "").strip()
    if not duration or len(duration) > 100:
        await message.answer("Укажите длительность до 100 символов.")
        return

    await state.update_data(duration=duration)
    await state.set_state(CreateCourse.price)
    await message.answer("Укажите стоимость курса в Telegram Stars (целое число).")


@router.message(CreateCourse.price)
async def enter_price(message: Message, state: FSMContext):
    value = (message.text or "").strip()
    if not value.isdigit() or not (1 <= int(value) <= 100000):
        await message.answer("Введите целое число от 1 до 100000.")
        return

    await state.update_data(price_stars=int(value))
    await state.set_state(CreateCourse.teacher)

    kb = InlineKeyboardBuilder()
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.role == UserRole.TEACHER,
                User.is_active.is_(True)
            ).order_by(User.display_name)
        )
        teachers = result.scalars().all()

        for teacher in teachers:
            kb.button(
                text=teacher.display_name or str(teacher.telegram_id),
                callback_data=f"course_teacher:{teacher.id}"
            )

    if not teachers:
        await state.clear()
        await message.answer(
            "Пока нет активных преподавателей. Сначала назначьте преподавателя."
        )
        return

    kb.button(text="❌ Отмена", callback_data="cancel_course")
    kb.adjust(1)
    await message.answer("Выберите преподавателя:", reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("course_teacher:"))
async def choose_teacher(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != CreateCourse.teacher.state:
        await callback.answer("Создание курса не запущено.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        admin = result.scalar_one_or_none()

        if admin is None or admin.role != UserRole.ADMIN or not admin.is_active:
            await callback.answer("Нет доступа", show_alert=True)
            return

        try:
            teacher_id = int(callback.data.split(":", 1)[1])
        except (ValueError, AttributeError):
            await callback.answer("Некорректный преподаватель.", show_alert=True)
            return

        result = await session.execute(
            select(User).where(
                User.id == teacher_id,
                User.role == UserRole.TEACHER,
                User.is_active.is_(True)
            )
        )
        teacher = result.scalar_one_or_none()

        if teacher is None:
            await callback.answer("Преподаватель не найден.", show_alert=True)
            return

        data = await state.get_data()
        course = Course(
            title=data["title"],
            description=data["description"],
            duration=data["duration"],
            price_minor=data["price_stars"],
            currency="XTR",
            teacher_id=teacher.id,
            is_published=False,
        )
        session.add(course)
        await session.commit()

    await state.clear()

    kb = InlineKeyboardBuilder()
    kb.button(
        text="📚 К управлению курсами",
        callback_data="manage_courses"
    )
    kb.button(text="⬅️ Главное меню", callback_data="back_main")
    kb.adjust(1)

    await callback.message.edit_text(
        f"✅ Курс создан как черновик!\n\n"
        f"Название: {data['title']}\n"
        f"Длительность: {data['duration']}\n"
        f"Цена: {data['price_stars']} ⭐\n"
        f"Преподаватель: {teacher.display_name}",
        reply_markup=kb.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data == "cancel_course")
async def cancel_course(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("Создание курса отменено.")
    await callback.answer()