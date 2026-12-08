
from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, update
from datetime import datetime

from app.db import SessionLocal
from app.models import (
    User,
    UserRole,
    Course,
    Enrollment,
    HomeworkSubmission,
)
from datetime import timezone, timedelta

MSK = timezone(timedelta(hours=3))

router = Router()


class HomeworkStates(StatesGroup):
    waiting_submission = State()


async def get_user(telegram_id: int):
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.telegram_id == telegram_id
            )
        )
        return result.scalar_one_or_none()


@router.callback_query(F.data == "homework")
async def homework_courses(callback: CallbackQuery, state: FSMContext):
    await state.clear()

    user = await get_user(callback.from_user.id)

    if user is None or not user.is_active:
        await callback.answer("Доступ ограничен.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course)
            .join(Enrollment, Enrollment.course_id == Course.id)
            .where(
                Enrollment.student_id == user.id,
                Enrollment.active.is_(True)
            )
            .order_by(Course.id.desc())
        )
        courses = result.scalars().all()

    if not courses:
        await callback.message.edit_text(
            "📝 У вас пока нет курсов для отправки работ.",
            reply_markup=InlineKeyboardBuilder()
            .button(
                text="⬅️ Назад",
                callback_data="back_main"
            )
            .as_markup()
        )
        await callback.answer()
        return

    builder = InlineKeyboardBuilder()

    for course in courses:
        builder.button(
            text=f"📘 {course.title}",
            callback_data=f"homework_course:{course.id}"
        )

    builder.button(
        text="⬅️ Назад",
        callback_data="back_main"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        "📝 Домашние задания\n\nВыберите курс:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("homework_course:"))
async def select_homework_course(
    callback: CallbackQuery,
    state: FSMContext
):
    user = await get_user(callback.from_user.id)

    if user is None or not user.is_active:
        await callback.answer("Доступ ограничен.", show_alert=True)
        return

    try:
        course_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный курс.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course)
            .join(Enrollment, Enrollment.course_id == Course.id)
            .where(
                Course.id == course_id,
                Enrollment.student_id == user.id,
                Enrollment.active.is_(True)
            )
        )
        course = result.scalar_one_or_none()

    if course is None:
        await callback.answer("Нет доступа к курсу.", show_alert=True)
        return

    await state.clear()
    await state.update_data(course_id=course_id)
    await state.set_state(HomeworkStates.waiting_submission)

    builder = InlineKeyboardBuilder()
    builder.button(
        text="❌ Отмена",
        callback_data="homework_cancel"
    )

    await callback.message.edit_text(
        f"📝 Домашнее задание: {course.title}\n\n"
        "Отправьте выполненную работу одним сообщением.\n\n"
        "Можно отправить текст, документ, фотографию или видео.",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data == "homework_cancel")
async def cancel_homework(
    callback: CallbackQuery,
    state: FSMContext
):
    await state.clear()

    builder = InlineKeyboardBuilder()
    builder.button(
        text="⬅️ Главное меню",
        callback_data="back_main"
    )

    await callback.message.edit_text(
        "Отправка домашнего задания отменена.",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.message(HomeworkStates.waiting_submission)
async def receive_homework(message: Message, state: FSMContext):
    if message.from_user is None:
        return

    user = await get_user(message.from_user.id)

    if user is None or not user.is_active:
        await state.clear()
        await message.answer("Доступ ограничен.")
        return

    data = await state.get_data()
    course_id = data.get("course_id")

    if not course_id:
        await state.clear()
        await message.answer("Ошибка. Начните отправку заново.")
        return

    message_text = message.text or message.caption or ""
    file_id = None
    file_type = None

    if message.document:
        file_id = message.document.file_id
        file_type = "document"
    elif message.photo:
        file_id = message.photo[-1].file_id
        file_type = "photo"
    elif message.video:
        file_id = message.video.file_id
        file_type = "video"

    if not message_text.strip() and not file_id:
        await message.answer(
            "Отправьте текст, документ, фотографию или видео."
        )
        return

    teacher_telegram_id = None
    submission_id = None
    course_title = "Неизвестный курс"

    async with SessionLocal() as session:
        result = await session.execute(
            select(Enrollment).where(
                Enrollment.student_id == user.id,
                Enrollment.course_id == course_id,
                Enrollment.active.is_(True)
            )
        )
        enrollment = result.scalar_one_or_none()

        if enrollment is None:
            await state.clear()
            await message.answer("Нет доступа к этому курсу.")
            return

        result = await session.execute(
            select(Course, User)
            .join(User, User.id == Course.teacher_id)
            .where(Course.id == course_id)
        )
        teacher_row = result.one_or_none()

        if teacher_row is not None:
            course, teacher = teacher_row
            course_title = course.title

            if teacher.is_active:
                teacher_telegram_id = teacher.telegram_id

        submission = HomeworkSubmission(
            student_id=user.id,
            course_id=course_id,
            message_text=message_text,
            file_id=file_id,
            file_type=file_type,
            status="pending"
        )

        session.add(submission)
        await session.commit()
        submission_id = submission.id

    await state.clear()

    if teacher_telegram_id:
        try:
            await message.bot.send_message(
                teacher_telegram_id,
                f"🔔 Новое домашнее задание!\n\n"
                f"👤 Ученик: {user.display_name or user.telegram_id}\n"
                f"📘 Курс: {course_title}\n"
                f"📝 Номер работы: {submission_id}\n\n"
                f"📄 Ответ:\n{message_text or 'Текст не приложен'}"
            )

            if file_id:
                if file_type == "document":
                    await message.bot.send_document(
                        teacher_telegram_id,
                        file_id
                    )
                elif file_type == "photo":
                    await message.bot.send_photo(
                        teacher_telegram_id,
                        file_id
                    )
                elif file_type == "video":
                    await message.bot.send_video(
                        teacher_telegram_id,
                        file_id
                    )

        except Exception:
            import logging
            logging.exception(
                "Не удалось уведомить преподавателя о домашней работе"
            )

    await message.answer(
        "✅ Домашнее задание отправлено!\n\n"
        "После проверки преподавателем вы получите уведомление."
    )



async def can_review_submission(user, submission_id: int):
    if (
        user is None
        or not user.is_active
        or user.role not in (UserRole.TEACHER, UserRole.ADMIN)
    ):
        return None

    async with SessionLocal() as session:
        query = (
            select(HomeworkSubmission)
            .join(
                Course,
                Course.id == HomeworkSubmission.course_id
            )
            .where(HomeworkSubmission.id == submission_id)
        )

        if user.role == UserRole.TEACHER:
            query = query.where(Course.teacher_id == user.id)
        elif user.role != UserRole.ADMIN:
            return None

        result = await session.execute(query)
        return result.scalar_one_or_none()


@router.callback_query(F.data == "teacher_homework")
async def teacher_homework_list(callback: CallbackQuery):
    user = await get_user(callback.from_user.id)

    if (
        user is None
        or not user.is_active
        or user.role not in (UserRole.TEACHER, UserRole.ADMIN)
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        query = (
            select(HomeworkSubmission, Course, User)
            .join(
                Course,
                Course.id == HomeworkSubmission.course_id
            )
            .join(
                User,
                User.id == HomeworkSubmission.student_id
            )
            .where(HomeworkSubmission.status == "pending")
            .order_by(HomeworkSubmission.created_at.asc())
        )

        if user.role == UserRole.TEACHER:
            query = query.where(Course.teacher_id == user.id)

        result = await session.execute(query)
        submissions = result.all()

    if not submissions:
        builder = InlineKeyboardBuilder()
        builder.button(
            text="⬅️ Назад",
            callback_data="teacher_panel"
        )

        await callback.message.edit_text(
            "📝 Работ на проверку пока нет.",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    builder = InlineKeyboardBuilder()

    for submission, course, student in submissions:
        builder.button(
            text=f"📝 #{submission.id} — {student.display_name or student.telegram_id}",
            callback_data=f"hw_review:{submission.id}"
        )

    builder.button(
        text="⬅️ Назад",
        callback_data="teacher_panel"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        f"📝 Работы на проверку: {len(submissions)}\n\n"
        "Выберите работу:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("hw_review:"))
async def review_homework(callback: CallbackQuery):
    user = await get_user(callback.from_user.id)

    if (
        user is None
        or not user.is_active
        or user.role not in (UserRole.TEACHER, UserRole.ADMIN)
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        submission_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректная работа.", show_alert=True)
        return

    submission = await can_review_submission(user, submission_id)

    if submission is None:
        await callback.answer(
            "Работа не найдена или нет доступа.",
            show_alert=True
        )
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(HomeworkSubmission, Course, User)
            .join(Course, Course.id == HomeworkSubmission.course_id)
            .join(User, User.id == HomeworkSubmission.student_id)
            .where(HomeworkSubmission.id == submission_id)
        )
        row = result.one_or_none()

    if row is None:
        await callback.answer("Работа не найдена.", show_alert=True)
        return

    submission, course, student = row

    builder = InlineKeyboardBuilder()

    if submission.status == "pending":
        builder.button(
            text="✅ Проверить работу",
            callback_data=f"hw_grade:{submission.id}"
        )

    builder.button(
        text="⬅️ К списку работ",
        callback_data="teacher_homework"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        f"📝 Работа №{submission.id}\n\n"
        f"👤 Ученик: {student.display_name or student.telegram_id}\n"
        f"📘 Курс: {course.title}\n"
        f"📅 Отправлено: {(submission.created_at.replace(tzinfo=timezone.utc).astimezone(MSK)):%d.%m.%Y %H:%M} МСК\n"
        f"📄 Ответ:\n{submission.message_text or 'Текст не приложен'}\n\n"
        f"📎 Тип файла: {submission.file_type or 'Нет файла'}\n"
        f"Статус: {submission.status}",
        reply_markup=builder.as_markup()
    )

    if submission.file_id:
        if submission.file_type == "document":
            await callback.message.answer_document(submission.file_id)
        elif submission.file_type == "photo":
            await callback.message.answer_photo(submission.file_id)
        elif submission.file_type == "video":
            await callback.message.answer_video(submission.file_id)

    await callback.answer()


@router.callback_query(F.data.startswith("hw_grade:"))
async def start_homework_review(
    callback: CallbackQuery,
    state: FSMContext
):
    user = await get_user(callback.from_user.id)

    if (
        user is None
        or not user.is_active
        or user.role not in (UserRole.TEACHER, UserRole.ADMIN)
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        submission_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректная работа.", show_alert=True)
        return

    submission = await can_review_submission(user, submission_id)

    if submission is None or submission.status != "pending":
        await callback.answer(
            "Работа недоступна для проверки.",
            show_alert=True
        )
        return

    await state.clear()
    await state.update_data(submission_id=submission_id)
    await state.set_state(ReviewStates.waiting_grade)

    await callback.message.answer(
        "Введите оценку за работу.\n\n"
        "Например: 5, 4, 10/10 или «Зачёт»."
    )
    await callback.answer()


class ReviewStates(StatesGroup):
    waiting_grade = State()
    waiting_feedback = State()


@router.message(ReviewStates.waiting_grade)
async def receive_grade(message: Message, state: FSMContext):
    if message.from_user is None:
        return

    user = await get_user(message.from_user.id)

    if (
        user is None
        or not user.is_active
        or user.role not in (UserRole.TEACHER, UserRole.ADMIN)
    ):
        await state.clear()
        await message.answer("Нет доступа.")
        return

    grade = (message.text or "").strip()

    if not grade or len(grade) > 30:
        await message.answer("Введите оценку длиной до 30 символов.")
        return

    data = await state.get_data()
    submission_id = data.get("submission_id")

    submission = await can_review_submission(user, submission_id)

    if submission is None or submission.status != "pending":
        await state.clear()
        await message.answer("Работа больше недоступна для проверки.")
        return

    await state.update_data(grade=grade)
    await state.set_state(ReviewStates.waiting_feedback)

    await message.answer(
        "Оценка сохранена временно.\n\n"
        "Теперь напишите комментарий ученику.\n"
        "Если комментарий не нужен, отправьте символ -"
    )


@router.message(ReviewStates.waiting_feedback)
async def receive_feedback(message: Message, state: FSMContext):
    if message.from_user is None:
        return

    user = await get_user(message.from_user.id)

    if (
        user is None
        or not user.is_active
        or user.role not in (UserRole.TEACHER, UserRole.ADMIN)
    ):
        await state.clear()
        await message.answer("Нет доступа.")
        return

    feedback = (message.text or "").strip()

    if not feedback or len(feedback) > 3000:
        await message.answer(
            "Напишите комментарий до 3000 символов или отправьте -."
        )
        return

    if feedback == "-":
        feedback = ""

    data = await state.get_data()
    submission_id = data.get("submission_id")
    grade = data.get("grade")

    submission = await can_review_submission(user, submission_id)

    if submission is None or submission.status != "pending":
        await state.clear()
        await message.answer("Работа больше недоступна для проверки.")
        return

    conditions = [
        HomeworkSubmission.id == submission_id,
        HomeworkSubmission.status == "pending"
    ]

    if user.role == UserRole.TEACHER:
        conditions.append(
            HomeworkSubmission.course_id.in_(
                select(Course.id).where(
                    Course.teacher_id == user.id
                )
            )
        )

    async with SessionLocal() as session:
        result = await session.execute(
            update(HomeworkSubmission)
            .where(*conditions)
            .values(
                grade=grade,
                feedback=feedback,
                status="reviewed",
                reviewed_at=datetime.utcnow()
            )
            .returning(HomeworkSubmission.student_id)
        )

        student_id = result.scalar_one_or_none()

        if student_id is not None:
            student_result = await session.execute(
                select(User).where(User.id == student_id)
            )
            student = student_result.scalar_one_or_none()

            student_telegram_id = (
                student.telegram_id if student else None
            )
        else:
            student_telegram_id = None

        await session.commit()

    if student_id is None:
        await state.clear()
        await message.answer(
            "Работа уже проверена или у вас нет доступа."
        )
        return

    await state.clear()

    await message.answer(
        f"✅ Работа №{submission_id} проверена!\n"
        f"Оценка: {grade}"
    )

    if student_telegram_id:
        try:
            await message.bot.send_message(
                student_telegram_id,
                f"📝 Ваше домашнее задание проверено!\n\n"
                f"⭐ Оценка: {grade}\n\n"
                f"💬 Комментарий преподавателя:\n"
                f"{feedback or 'Без комментария'}"
            )
        except Exception:
            await message.answer(
                "Не удалось доставить уведомление ученику. "
                "Он должен открыть бота, чтобы получать сообщения."
            )
