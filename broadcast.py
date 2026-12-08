
import asyncio

from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.exceptions import TelegramAPIError
from sqlalchemy import select

from app.db import SessionLocal
from app.models import User, UserRole, Course, Enrollment

router = Router()


class BroadcastStates(StatesGroup):
    waiting_audience = State()
    waiting_course = State()
    waiting_student = State()
    waiting_message = State()
    waiting_confirmation = State()

def audience_keyboard():
    kb = InlineKeyboardBuilder()

    kb.button(
        text="🎓 Всем ученикам",
        callback_data="broadcast_all"
    )
    kb.button(
        text="📚 Ученикам курса",
        callback_data="broadcast_course"
    )
    kb.button(
        text="👤 Одному ученику",
        callback_data="broadcast_student"
    )
    kb.button(
        text="❌ Отмена",
        callback_data="broadcast_cancel"
    )

    kb.adjust(1)
    return kb.as_markup()

def broadcast_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Отправить всем", callback_data="broadcast_confirm")
    kb.button(text="❌ Отмена", callback_data="broadcast_cancel")
    kb.adjust(1)
    return kb.as_markup()


async def is_admin(telegram_id: int) -> bool:
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.telegram_id == telegram_id,
                User.role == UserRole.ADMIN,
                User.is_active.is_(True)
            )
        )
        return result.scalar_one_or_none() is not None


@router.callback_query(F.data == "broadcast")
async def start_broadcast(callback: CallbackQuery, state: FSMContext):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    await state.clear()
    await state.set_state(BroadcastStates.waiting_audience)

    await callback.message.answer(
        "📨 Кому отправить сообщение?",
        reply_markup=audience_keyboard()
    )
    await callback.answer()

@router.callback_query(
    F.data == "broadcast_all",
    BroadcastStates.waiting_audience
)
async def broadcast_all_students(
    callback: CallbackQuery,
    state: FSMContext
):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User.telegram_id).where(
                User.role == UserRole.STUDENT,
                User.is_active.is_(True)
            )
        )
        student_ids = result.scalars().all()

    await state.update_data(
        recipient_ids=student_ids,
        audience_name="Все активные ученики"
    )
    await state.set_state(BroadcastStates.waiting_message)

    await callback.message.answer(
        "📨 Отправь сообщение для всех активных учеников.\n"
        "Можно отправить текст, фото или видео."
    )
    await callback.answer()

@router.callback_query(
    F.data == "broadcast_course",
    BroadcastStates.waiting_audience
)
async def broadcast_choose_course(
    callback: CallbackQuery,
    state: FSMContext
):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).where(
                Course.is_published.is_(True)
            ).order_by(Course.id)
        )
        courses = result.scalars().all()

    if not courses:
        await callback.message.answer("📚 Пока нет опубликованных курсов.")
        await callback.answer()
        return

    kb = InlineKeyboardBuilder()

    for course in courses:
        kb.button(
            text=course.title,
            callback_data=f"broadcast_course:{course.id}"
        )

    kb.button(
        text="❌ Отмена",
        callback_data="broadcast_cancel"
    )
    kb.adjust(1)

    await state.set_state(BroadcastStates.waiting_course)

    await callback.message.answer(
        "📚 Выбери курс для рассылки:",
        reply_markup=kb.as_markup()
    )
    await callback.answer()

@router.callback_query(
    F.data.startswith("broadcast_course:"),
    BroadcastStates.waiting_course
)
async def broadcast_course_students(
    callback: CallbackQuery,
    state: FSMContext
):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        course_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный курс.", show_alert=True)
        return

    async with SessionLocal() as session:
        course_result = await session.execute(
            select(Course).where(
                Course.id == course_id,
                Course.is_published.is_(True)
            )
        )
        course = course_result.scalar_one_or_none()

        if course is None:
            await callback.answer("Курс не найден.", show_alert=True)
            return

        students_result = await session.execute(
            select(User.telegram_id)
            .join(Enrollment, Enrollment.student_id == User.id)
            .where(
                Enrollment.course_id == course_id,
                Enrollment.active.is_(True),
                User.role == UserRole.STUDENT,
                User.is_active.is_(True)
            )
            .distinct()
        )
        student_ids = students_result.scalars().all()
        course_title = course.title

    await state.update_data(
        recipient_ids=student_ids,
        audience_name=f"Ученики курса «{course_title}»"
    )
    await state.set_state(BroadcastStates.waiting_message)

    await callback.message.answer(
        f"📨 Отправь сообщение ученикам курса «{course_title}».\n"
        f"👥 Получателей: {len(student_ids)}"
    )
    await callback.answer()

@router.callback_query(
    F.data == "broadcast_student",
    BroadcastStates.waiting_audience
)
async def broadcast_choose_student(
    callback: CallbackQuery,
    state: FSMContext
):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.role == UserRole.STUDENT,
                User.is_active.is_(True)
            ).order_by(User.id)
        )
        students = result.scalars().all()

    if not students:
        await callback.message.answer(
            "👤 Пока нет активных учеников."
        )
        await callback.answer()
        return

    kb = InlineKeyboardBuilder()

    for student in students:
        name = student.display_name or f"Ученик {student.id}"

        kb.button(
            text=name[:50],
            callback_data=f"broadcast_student:{student.id}"
        )

    kb.button(
        text="❌ Отмена",
        callback_data="broadcast_cancel"
    )
    kb.adjust(1)

    await state.set_state(BroadcastStates.waiting_student)

    await callback.message.answer(
        "👤 Выбери ученика:",
        reply_markup=kb.as_markup()
    )
    await callback.answer()

@router.callback_query(
    F.data.startswith("broadcast_student:"),
    BroadcastStates.waiting_student
)
async def broadcast_select_student(
    callback: CallbackQuery,
    state: FSMContext
):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        user_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный ученик.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.id == user_id,
                User.role == UserRole.STUDENT,
                User.is_active.is_(True)
            )
        )
        student = result.scalar_one_or_none()

        if student is None:
            await callback.answer("Ученик не найден.", show_alert=True)
            return

        telegram_id = student.telegram_id
        student_name = student.display_name or f"Ученик {student.id}"

    await state.update_data(
        recipient_ids=[telegram_id],
        audience_name=f"Ученик: {student_name}"
    )
    await state.set_state(BroadcastStates.waiting_message)

    await callback.message.answer(
        f"📨 Отправь сообщение для ученика: {student_name}.\n"
        "Можно отправить текст, фото или видео."
    )
    await callback.answer()

@router.message(BroadcastStates.waiting_message)
async def receive_broadcast(message: Message, state: FSMContext):
    if not await is_admin(message.from_user.id):
        await state.clear()
        return

    if message.text and message.text.startswith("/"):
        await message.answer(
            "Отправь обычное сообщение или нажми «Отмена»."
        )
        return

    data = await state.get_data()
    recipient_ids = data.get("recipient_ids", [])
    audience_name = data.get("audience_name", "Не выбрана")

    if not recipient_ids:
        await state.set_state(BroadcastStates.waiting_audience)
        await message.answer(
            "⚠️ В выбранной аудитории пока нет активных учеников.\n\n"
            "Выбери другую аудиторию:",
            reply_markup=audience_keyboard()
        )
        return

    await state.update_data(
        chat_id=message.chat.id,
        message_id=message.message_id
    )
    await state.set_state(BroadcastStates.waiting_confirmation)

    await message.answer(
        "📋 Проверь сообщение.\n\n"
        f"🎯 Аудитория: {audience_name}\n"
        f"👥 Получателей: {len(recipient_ids)}\n\n"
        "Если всё правильно, нажми «Отправить всем».",
        reply_markup=broadcast_keyboard()
    )


@router.callback_query(F.data == "broadcast_confirm")
async def confirm_broadcast(callback: CallbackQuery, state: FSMContext):
    if not await is_admin(callback.from_user.id):
        await state.clear()
        await callback.answer("Нет доступа.", show_alert=True)
        return

    if await state.get_state() != BroadcastStates.waiting_confirmation.state:
        await callback.answer(
            "Нет сообщения для рассылки.",
            show_alert=True
        )
        return

    data = await state.get_data()
    recipient_ids = data.get("recipient_ids", [])

    if not recipient_ids:
        await callback.answer(
            "Нет получателей для рассылки.",
            show_alert=True
        )
        return

    await state.clear()

    sent = 0
    failed = 0

    await callback.message.edit_text("📨 Рассылка началась...")

    for student_id in recipient_ids:
        try:
            await callback.bot.copy_message(
                chat_id=student_id,
                from_chat_id=data["chat_id"],
                message_id=data["message_id"]
            )
            sent += 1
        except TelegramAPIError:
            failed += 1

        await asyncio.sleep(0.1)

    await callback.message.answer(
        "✅ Рассылка завершена!\n\n"
        f"🎯 Аудитория: {data.get('audience_name', 'Не указана')}\n"
        f"📨 Успешно отправлено: {sent}\n"
        f"⚠️ Не удалось отправить: {failed}"
    )
    await callback.answer()


@router.callback_query(F.data == "broadcast_cancel")
async def cancel_broadcast(
    callback: CallbackQuery,
    state: FSMContext
):
    if not await is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    await state.clear()
    await callback.message.edit_text("❌ Рассылка отменена.")
    await callback.answer()
