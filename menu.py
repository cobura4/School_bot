from aiogram import Router, F
from aiogram.types import CallbackQuery
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.db import SessionLocal
from datetime import datetime
from app.models import (
    User,
    UserRole,
    Course,
    Enrollment,
    Lesson,
    LessonProgress,
)
from app.keyboards.menus import (
    main_menu,
    admin_menu,
    teacher_menu,
    back_menu,
)
from app.models import (
    User,
    UserRole,
    Course,
    Enrollment,
    Lesson,
    LessonProgress,
    Payment,
    RefundRequest,
    HomeworkSubmission,
)

router = Router()


async def get_callback_user(callback: CallbackQuery):
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.telegram_id == callback.from_user.id
            )
        )
        return result.scalar_one_or_none()


@router.callback_query(F.data == "back_main")
async def back_main(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active:
        await callback.answer("Доступ ограничен.", show_alert=True)
        return

    await callback.message.edit_text(
        "🎓 Главное меню онлайн-школы",
        reply_markup=main_menu(user.role)
    )
    await callback.answer()


@router.callback_query(F.data == "admin_panel")
async def open_admin_panel(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or user.role != UserRole.ADMIN:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    await callback.message.edit_text(
        "⚙️ Панель администратора\n\nВыберите действие:",
        reply_markup=admin_menu()
    )
    await callback.answer()

@router.callback_query(F.data == "manage_enrollments")
async def manage_enrollments(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if (
        user is None
        or not user.is_active
        or user.role != UserRole.ADMIN
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User)
            .where(
                User.role == UserRole.STUDENT,
                User.is_active.is_(True)
            )
            .order_by(User.display_name)
        )
        students = result.scalars().all()

    if not students:
        await callback.message.edit_text(
            "👥 Активных учеников пока нет.",
            reply_markup=back_menu()
        )
        await callback.answer()
        return

    builder = InlineKeyboardBuilder()

    for student in students:
        builder.button(
            text=student.display_name or str(student.telegram_id),
            callback_data=f"enrollment_student:{student.id}"
        )

    builder.button(
        text="⬅️ Назад",
        callback_data="admin_panel"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        "🔐 Выберите ученика для управления доступом:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()

@router.callback_query(F.data.startswith("enrollment_student:"))
async def enrollment_student(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if (
        user is None
        or not user.is_active
        or user.role != UserRole.ADMIN
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        student_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный ученик.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.id == student_id,
                User.role == UserRole.STUDENT
            )
        )
        student = result.scalar_one_or_none()

        if student is None:
            await callback.answer("Ученик не найден.", show_alert=True)
            return

        result = await session.execute(
            select(Enrollment, Course)
            .join(Course, Course.id == Enrollment.course_id)
            .where(Enrollment.student_id == student_id)
            .order_by(Course.title)
        )
        enrollments = result.all()

        student_name = student.display_name or str(student.telegram_id)

    builder = InlineKeyboardBuilder()

    for enrollment, course in enrollments:
        status = "🟢" if enrollment.active else "🔒"
        builder.button(
            text=f"{status} {course.title}",
            callback_data=f"enrollment_toggle:{enrollment.id}"
        )

    builder.button(
        text="⬅️ К списку учеников",
        callback_data="manage_enrollments"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        f"👤 Ученик: {student_name}\n\n"
        f"Выберите курс для изменения доступа:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()

async def enrollment_student_refresh(
    callback: CallbackQuery,
    student_id: int
):
    async with SessionLocal() as session:
        result = await session.execute(
            select(Enrollment, Course)
            .join(Course, Course.id == Enrollment.course_id)
            .where(Enrollment.student_id == student_id)
            .order_by(Course.title)
        )
        enrollments = result.all()

        result = await session.execute(
            select(User).where(User.id == student_id)
        )
        student = result.scalar_one_or_none()

    if student is None:
        await callback.message.edit_text(
            "Ученик не найден.",
            reply_markup=back_menu()
        )
        return

    builder = InlineKeyboardBuilder()

    for enrollment, course in enrollments:
        status = "🟢" if enrollment.active else "🔒"
        builder.button(
            text=f"{status} {course.title}",
            callback_data=f"enrollment_toggle:{enrollment.id}"
        )

    builder.button(
        text="⬅️ К списку учеников",
        callback_data="manage_enrollments"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        f"👤 Ученик: {student.display_name or student.telegram_id}\n\n"
        "Выберите курс для изменения доступа:",
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data.startswith("enrollment_toggle:"))
async def enrollment_toggle(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if (
        user is None
        or not user.is_active
        or user.role != UserRole.ADMIN
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        enrollment_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректная запись.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Enrollment).where(
                Enrollment.id == enrollment_id
            )
        )
        enrollment = result.scalar_one_or_none()

        if enrollment is None:
            await callback.answer(
                "Запись не найдена.",
                show_alert=True
            )
            return

        enrollment.active = not enrollment.active
        student_id = enrollment.student_id
        await session.commit()

    await callback.answer(
        "Доступ восстановлен." if enrollment.active
        else "Доступ отключён.",
        show_alert=True
    )

    await enrollment_student_refresh(
        callback,
        student_id
    )

@router.callback_query(F.data == "teacher_panel")
async def open_teacher_panel(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active or user.role not in (
    UserRole.TEACHER,
    UserRole.ADMIN
):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    await callback.message.edit_text(
        "👨‍🏫 Панель преподавателя\n\nВыберите действие:",
        reply_markup=teacher_menu()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("teacher_course_view:"))
async def teacher_course_view(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active or user.role not in (
        UserRole.TEACHER,
        UserRole.ADMIN
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        course_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный курс.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).where(
                Course.id == course_id,
                Course.teacher_id == user.id
            )
        )
        course = result.scalar_one_or_none()

        if course is None:
            await callback.answer(
                "Этот курс вам не назначен.",
                show_alert=True
            )
            return

        title = course.title
        description = course.description or "Не указано"
        duration = course.duration or "Не указана"
        price = course.price_minor
        published = course.is_published

        result = await session.execute(
            select(Enrollment).where(
                Enrollment.course_id == course_id,
                Enrollment.active.is_(True)
            )
        )
        students_count = len(result.scalars().all())

    await callback.message.edit_text(
        f"📚 {title}\n\n"
        f"Описание: {description}\n\n"
        f"Длительность: {duration}\n"
        f"Стоимость: {price} ⭐\n"
        f"Активных записей учеников: {students_count}\n"
        f"Статус: {'🟢 Опубликован' if published else '📝 Черновик'}",
        reply_markup=back_menu()
    )
    await callback.answer()

@router.callback_query(F.data == "profile")
async def open_profile(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None:
        await callback.answer("Пользователь не найден.")
        return

    await callback.message.edit_text(
        f"👤 Ваш профиль\n\n"
        f"Telegram ID: {user.telegram_id}\n"
        f"Роль: {user.role}\n"
        f"Статус: {'Активен' if user.is_active else 'Отключён'}",
        reply_markup=back_menu()
    )
    await callback.answer()

@router.callback_query(F.data == "teacher_courses")
async def teacher_courses(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active or user.role not in (
    UserRole.TEACHER,
    UserRole.ADMIN
):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course).where(
                Course.teacher_id == user.id
            ).order_by(Course.id)
        )
        courses = result.scalars().all()

    if not courses:
        await callback.message.edit_text(
            "📚 У вас пока нет назначенных курсов.",
            reply_markup=back_menu()
        )
        await callback.answer()
        return

    kb = InlineKeyboardBuilder()

    for course in courses:
        status = "🟢" if course.is_published else "🔒"
        kb.button(
            text=f"{status} {course.title}",
            callback_data=f"teacher_course_view:{course.id}"
        )

    kb.button(
        text="⬅️ Назад",
        callback_data="teacher_panel"
    )
    kb.adjust(1)

    await callback.message.edit_text(
        "📚 Ваши курсы:",
        reply_markup=kb.as_markup()
    )
    await callback.answer()

@router.callback_query(F.data == "catalog")
async def student_catalog(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active:
        await callback.answer("Доступ ограничен.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course)
            .where(Course.is_published.is_(True))
            .order_by(Course.id.desc())
        )
        courses = result.scalars().all()

    if not courses:
        await callback.message.edit_text(
            "📚 Каталог курсов\n\n"
            "Пока нет опубликованных курсов.",
            reply_markup=back_menu()
        )
        await callback.answer()
        return

    builder = InlineKeyboardBuilder()

    for course in courses:
        builder.button(
            text=f"📘 {course.title}",
            callback_data=f"catalog_course:{course.id}"
        )

    builder.button(text="⬅️ Назад", callback_data="back_main")
    builder.adjust(1)

    await callback.message.edit_text(
        "📚 Каталог курсов\n\nВыберите курс:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data == "my_courses")
async def student_my_courses(callback: CallbackQuery):
    user = await get_callback_user(callback)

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
            "🎓 Мои курсы\n\n"
            "У вас пока нет приобретённых курсов.",
            reply_markup=back_menu()
        )
        await callback.answer()
        return

    builder = InlineKeyboardBuilder()

    for course in courses:
        builder.button(
            text=f"📘 {course.title}",
            callback_data=f"my_course:{course.id}"
        )

    builder.button(
        text="⬅️ Назад",
        callback_data="back_main"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        "🎓 Мои курсы\n\nВыберите курс:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("my_course:"))
async def open_my_course(callback: CallbackQuery):
    user = await get_callback_user(callback)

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
            .options(selectinload(Course.teacher))
            .where(
                Course.id == course_id,
                Enrollment.student_id == user.id,
                Enrollment.active.is_(True)
            )
        )
        course = result.scalar_one_or_none()

        if course is None:
            await callback.answer(
                "У вас нет доступа к этому курсу.",
                show_alert=True
            )
            return

        result = await session.execute(
            select(Lesson)
            .where(
                Lesson.course_id == course_id,
                Lesson.is_published.is_(True)
            )
            .order_by(Lesson.position)
        )
        lessons = result.scalars().all()
        progress_result = await session.execute(
            select(LessonProgress.lesson_id).where(
                LessonProgress.student_id == user.id,
                LessonProgress.lesson_id.in_(
                    [lesson.id for lesson in lessons]
                )
            )
        )

        completed_ids = set(progress_result.scalars().all())

        completed_count = len(completed_ids)
        total_count = len(lessons)

        progress_percent = (
            round(completed_count / total_count * 100)
            if total_count else 0
        )

        teacher_name = (
            course.teacher.display_name
            if course.teacher and course.teacher.display_name
            else "Не указан"
        )

        course_title = course.title
        description = course.description or "Описание отсутствует"
        duration = course.duration or "Не указана"

    builder = InlineKeyboardBuilder()

    for lesson in lessons:
        mark = "✅" if lesson.id in completed_ids else "🎬"

        builder.button(
            text=f"{mark} {lesson.position}. {lesson.title}",
            callback_data=f"lesson_watch:{lesson.id}"
        )

    builder.button(
        text="⬅️ К моим курсам",
        callback_data="my_courses"
    )
    builder.adjust(1)

    await callback.message.answer(
        f"📘 {course_title}\n\n"
        f"📝 {description}\n\n"
        f"⏳ Продолжительность: {duration}\n"
        f"👨‍🏫 Преподаватель: {teacher_name}\n\n"
        f"🎬 Всего уроков: {total_count}\n"
        f"✅ Пройдено: {completed_count}\n"
        f"📊 Прогресс: {progress_percent}%\n\n"
        "Выберите урок:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()



@router.callback_query(F.data == "statistics")
async def admin_statistics(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if (
        user is None
        or not user.is_active
        or user.role != UserRole.ADMIN
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        # Ученики
        result = await session.execute(
            select(User).where(User.role == UserRole.STUDENT)
        )
        students = result.scalars().all()

        active_students = sum(
            1 for item in students if item.is_active
        )

        # Преподаватели
        result = await session.execute(
            select(User).where(User.role == UserRole.TEACHER)
        )
        teachers_count = len(result.scalars().all())

        # Курсы
        result = await session.execute(select(Course))
        courses_count = len(result.scalars().all())

        result = await session.execute(
            select(Course).where(Course.is_published.is_(True))
        )
        published_count = len(result.scalars().all())

        # Продажи
        result = await session.execute(select(Payment))
        payments = result.scalars().all()

        payments_count = len(payments)
        total_sales = sum(
            payment.total_amount for payment in payments
        )

        # Домашние задания
        result = await session.execute(
            select(HomeworkSubmission).where(
                HomeworkSubmission.status == "pending"
            )
        )
        pending_homework = len(result.scalars().all())

        result = await session.execute(
            select(HomeworkSubmission).where(
                HomeworkSubmission.status == "reviewed"
            )
        )
        reviewed_homework = len(result.scalars().all())

    text = (
        "📊 СТАТИСТИКА ШКОЛЫ\n\n"
        "👨‍🎓 УЧЕНИКИ\n"
        f"Всего: {len(students)}\n"
        f"Активных: {active_students}\n\n"
        "👨‍🏫 ПРЕПОДАВАТЕЛИ\n"
        f"Всего: {teachers_count}\n\n"
        "📚 КУРСЫ\n"
        f"Всего: {courses_count}\n"
        f"Опубликовано: {published_count}\n\n"
        "💰 ПРОДАЖИ\n"
        f"Количество оплат: {payments_count}\n"
        f"Общая сумма: {total_sales} ⭐\n\n"
        "📝 ДОМАШНИЕ ЗАДАНИЯ\n"
        f"Ожидают проверки: {pending_homework}\n"
        f"Проверено: {reviewed_homework}"
    )

    await callback.message.edit_text(
        text,
        reply_markup=back_menu()
    )

    await callback.answer()


@router.callback_query(F.data.startswith("catalog_course:"))
async def show_catalog_course(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active:
        await callback.answer("Доступ ограничен.", show_alert=True)
        return

    try:
        course_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный курс.")
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Course)
            .options(selectinload(Course.teacher))
            .where(
                Course.id == course_id,
                Course.is_published.is_(True)
            )
        )
        course = result.scalar_one_or_none()

        if course is None:
            await callback.answer(
                "Курс не найден или больше не опубликован.",
                show_alert=True
            )
            return

        teacher_name = (
            course.teacher.display_name
            if course.teacher and course.teacher.display_name
            else "Не указан"
        )

        text = (
            f"📘 {course.title}\n\n"
            f"📝 Описание: {course.description or 'Не указано'}\n\n"
            f"⏳ Продолжительность: {course.duration or 'Не указана'}\n"
            f"👨‍🏫 Преподаватель: {teacher_name}\n"
            f"⭐ Стоимость: {course.price_minor} Stars"
        )

    builder = InlineKeyboardBuilder()

    builder.button(
        text="⭐ Купить курс",
        callback_data=f"purchase_course:{course_id}"
    )
    builder.button(
        text="⬅️ Назад в каталог",
        callback_data="catalog"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        text,
        reply_markup=builder.as_markup()
    )
    await callback.answer()



@router.callback_query(F.data.startswith("lesson_watch:"))
async def watch_lesson(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active:
        await callback.answer("Доступ ограничен.", show_alert=True)
        return

    try:
        lesson_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный урок.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Lesson)
            .join(
                Enrollment,
                Enrollment.course_id == Lesson.course_id
            )
            .where(
                Lesson.id == lesson_id,
                Lesson.is_published.is_(True),
                Enrollment.student_id == user.id,
                Enrollment.active.is_(True)
            )
        )
        lesson = result.scalar_one_or_none()

        if lesson is None:
            await callback.answer(
                "Нет доступа к этому уроку.",
                show_alert=True
            )
            return

        video_file_id = lesson.video_asset_key
        lesson_title = lesson.title
        lesson_course_id = lesson.course_id
        progress_result = await session.execute(
            select(LessonProgress).where(
                LessonProgress.student_id == user.id,
                LessonProgress.lesson_id == lesson_id
            )
        )

        is_completed = progress_result.scalar_one_or_none() is not None

    if not video_file_id:
        await callback.answer(
            "Видео пока не загружено.",
            show_alert=True
        )
        return

    await callback.answer("Отправляю видео...")

    builder = InlineKeyboardBuilder()

    if is_completed:
        builder.button(
            text="✅ Уже пройден",
            callback_data="lesson_already_done"
        )
    else:
        builder.button(
            text="✅ Урок пройден",
            callback_data=f"lesson_done:{lesson_id}"
        )

    builder.button(
        text="⬅️ К курсу",
        callback_data=f"my_course:{lesson_course_id}"
    )

    builder.adjust(1)

    await callback.message.answer_video(
        video=video_file_id,
        caption=f"🎬 {lesson_title}",
        protect_content=True,
        reply_markup=builder.as_markup()
    )

@router.callback_query(F.data.startswith("lesson_done:"))
async def mark_lesson_done(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active:
        await callback.answer("Доступ ограничен.", show_alert=True)
        return

    try:
        lesson_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный урок.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Lesson)
            .join(
                Enrollment,
                Enrollment.course_id == Lesson.course_id
            )
            .where(
                Lesson.id == lesson_id,
                Lesson.is_published.is_(True),
                Enrollment.student_id == user.id,
                Enrollment.active.is_(True)
            )
        )

        lesson = result.scalar_one_or_none()

        if lesson is None:
            await callback.answer(
                "Нет доступа к этому уроку.",
                show_alert=True
            )
            return

        result = await session.execute(
            select(LessonProgress).where(
                LessonProgress.student_id == user.id,
                LessonProgress.lesson_id == lesson_id
            )
        )

        progress = result.scalar_one_or_none()

        already_completed = progress is not None

        if not already_completed:
            progress = LessonProgress(
                student_id=user.id,
                lesson_id=lesson_id,
                completed_at=datetime.utcnow()
            )
            session.add(progress)
            await session.commit()

    await callback.message.edit_reply_markup(reply_markup=None)

    if already_completed:
        await callback.answer("Этот урок уже пройден!")
    else:
        await callback.answer("✅ Урок успешно пройден!")

@router.callback_query(F.data == "lesson_already_done")
async def lesson_already_done(callback: CallbackQuery):
    print("НАЖАТА КНОПКА УЖЕ ПРОЙДЕН")
    await callback.answer(
        "Этот урок уже пройден! ✅",
        show_alert=True
    )


@router.callback_query(F.data == "users")
async def admin_users(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if (
        user is None
        or not user.is_active
        or user.role != UserRole.ADMIN
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).order_by(User.created_at.desc())
        )
        users = result.scalars().all()

    if not users:
        text = "👥 Пользователей пока нет."
    else:
        text = "👥 **Пользователи**\n\n"

        for item in users[:30]:
            role = {
                UserRole.ADMIN: "Администратор",
                UserRole.TEACHER: "Преподаватель",
                UserRole.STUDENT: "Ученик",
            }.get(item.role, str(item.role))

            status = "🟢 Активен" if item.is_active else "🔒 Заблокирован"

            text += (
                f"👤 {item.display_name or 'Без имени'}\n"
                f"ID: `{item.telegram_id}`\n"
                f"Роль: {role}\n"
                f"Статус: {status}\n\n"
            )

    builder = InlineKeyboardBuilder()
    builder.button(
        text="⬅️ В админ-панель",
        callback_data="admin_panel"
    )

    await callback.message.edit_text(
        text,
        reply_markup=builder.as_markup(),
        parse_mode="Markdown"
    )
    await callback.answer()



@router.callback_query(F.data == "sales")
async def admin_sales(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if (
        user is None
        or not user.is_active
        or user.role != UserRole.ADMIN
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Payment, User, Course)
            .join(User, User.id == Payment.student_id)
            .join(Course, Course.id == Payment.course_id)
            .order_by(Payment.created_at.desc())
        )
        sales = result.all()

    builder = InlineKeyboardBuilder()

    if not sales:
        text = "💰 Продажи\n\nПокупок пока нет."
    else:
        total = sum(
            payment.total_amount
            for payment, _, _ in sales
            if not payment.refunded
        )

        text = (
            "💰 **Продажи**\n\n"
            f"Количество оплат: {len(sales)}\n"
            f"Сумма без возвратов: {total} ⭐\n\n"
            "Выберите платёж:\n"
        )

        for payment, student, course in sales[:20]:
            status = "↩️ Возвращён" if payment.refunded else "✅ Оплачен"

            builder.button(
                text=(
                    f"{student.display_name or student.telegram_id} — "
                    f"{payment.total_amount} ⭐ ({status})"
                ),
                callback_data=f"payment_view:{payment.id}"
            )

    builder.button(
        text="⬅️ В админ-панель",
        callback_data="admin_panel"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        text,
        reply_markup=builder.as_markup(),
        parse_mode="Markdown"
    )
    await callback.answer()




@router.callback_query(F.data.startswith("payment_view:"))
async def payment_view(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if (
        user is None
        or not user.is_active
        or user.role != UserRole.ADMIN
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        payment_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный номер платежа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Payment, User, Course)
            .join(User, User.id == Payment.student_id)
            .join(Course, Course.id == Payment.course_id)
            .where(Payment.id == payment_id)
        )
        row = result.one_or_none()

        if row is None:
            await callback.answer("Платёж не найден.", show_alert=True)
            return

        payment, student, course = row

        refunded = payment.refunded

        status = (
            "↩️ Возврат отмечен"
            if refunded
            else "✅ Оплата получена"
        )

        text = (
            "💳 **Информация о платеже**\n\n"
            f"Номер: `{payment.id}`\n"
            f"Ученик: {student.display_name or student.telegram_id}\n"
            f"Курс: {course.title}\n"
            f"Сумма: {payment.total_amount} ⭐\n"
            f"Дата: {payment.created_at:%d.%m.%Y %H:%M}\n"
            f"Статус: {status}\n"
        )

    builder = InlineKeyboardBuilder()

    builder.button(
        text="⬅️ К продажам",
        callback_data="sales"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        text,
        reply_markup=builder.as_markup(),
        parse_mode="Markdown"
    )
    await callback.answer()



@router.callback_query(F.data.startswith("refund_request:"))
async def refund_request(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if (
        user is None
        or not user.is_active
        or user.role != UserRole.ADMIN
    ):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        payment_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный номер платежа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Payment).where(Payment.id == payment_id)
        )
        payment = result.scalar_one_or_none()

        if payment is None:
            await callback.answer("Платёж не найден.", show_alert=True)
            return

        if payment.refunded:
            await callback.answer(
                "Этот платёж уже отмечен как возвращённый.",
                show_alert=True
            )
            return

        amount = payment.total_amount

    builder = InlineKeyboardBuilder()
    builder.button(
        text="⬅️ Назад к платежу",
        callback_data=f"payment_view:{payment_id}"
    )
    builder.adjust(1)

    text = (
        "⚠️ **Подтверждение запроса возврата**\n\n"
        f"Платёж №{payment_id}\n"
        f"Сумма: {amount} ⭐\n\n"
        "Это только экран подготовки запроса.\n"
        "Деньги не возвращены, запись в базе не изменена, "
        "доступ ученика не менялся.\n\n"
        "Реальный возврат должен отдельно согласовать "
        "и выполнить взрослый владелец проекта."
    )

    await callback.message.edit_text(
        text,
        reply_markup=builder.as_markup(),
        parse_mode="Markdown"
    )
    await callback.answer()



@router.callback_query(F.data == "refund_requests")
async def admin_refund_requests(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active or user.role != UserRole.ADMIN:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(RefundRequest)
            .where(RefundRequest.status == "pending")
            .order_by(RefundRequest.created_at.desc())
        )
        requests = result.scalars().all()

        builder = InlineKeyboardBuilder()

        for request in requests:
            builder.button(
                text=f"Заявка №{request.id}",
                callback_data=f"refund_request_view:{request.id}"
            )

        builder.button(
            text="⬅️ В главное меню",
            callback_data="back_main"
        )
        builder.adjust(1)

        if requests:
            text = f"↩️ **Заявки на возврат**\n\nОжидают рассмотрения: {len(requests)}"
        else:
            text = "↩️ **Заявки на возврат**\n\nОжидающих заявок нет."

        await callback.message.edit_text(
            text,
            reply_markup=builder.as_markup(),
            parse_mode="Markdown"
        )

    await callback.answer()


@router.callback_query(F.data.startswith("refund_request_view:"))
async def admin_refund_request_view(callback: CallbackQuery):
    user = await get_callback_user(callback)

    if user is None or not user.is_active or user.role != UserRole.ADMIN:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        request_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный номер заявки.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(RefundRequest).where(
                RefundRequest.id == request_id
            )
        )
        request = result.scalar_one_or_none()

        if request is None or request.status != "pending":
            await callback.answer(
                "Заявка не найдена или уже рассмотрена.",
                show_alert=True
            )
            return

        result = await session.execute(
            select(User).where(User.id == request.student_id)
        )
        student = result.scalar_one_or_none()

        result = await session.execute(
            select(Payment).where(Payment.id == request.payment_id)
        )
        payment = result.scalar_one_or_none()

        if student is None or payment is None:
            await callback.answer("Данные заявки неполные.", show_alert=True)
            return

        result = await session.execute(
            select(Course).where(Course.id == payment.course_id)
        )
        course = result.scalar_one_or_none()

        builder = InlineKeyboardBuilder()
        builder.button(
            text="✅ Одобрить заявку",
            callback_data=f"refund_approve:{request.id}"
        )
        builder.button(
            text="❌ Отклонить заявку",
            callback_data=f"refund_reject:{request.id}"
        )
        builder.button(
            text="⬅️ К списку заявок",
            callback_data="refund_requests"
        )
        builder.adjust(1)

        text = (
            f"↩️ **Заявка №{request.id}**\n\n"
            f"Ученик: {student.display_name}\n"
            f"Telegram ID: {student.telegram_id}\n"
            f"Курс: {course.title if course else 'Не найден'}\n"
            f"Платёж №{payment.id}\n"
            f"Сумма: {payment.total_amount} ⭐\n"
            f"Дата: {request.created_at:%d.%m.%Y %H:%M}\n\n"
            f"**Причина:**\n{request.reason}\n\n"
            "Решение по заявке само по себе не возвращает Stars."
        )

        await callback.message.edit_text(
            text,
            reply_markup=builder.as_markup(),
            parse_mode="Markdown"
        )

    await callback.answer()


async def process_refund_request(
    callback: CallbackQuery,
    new_status: str,
    status_text: str,
):
    user = await get_callback_user(callback)

    if user is None or not user.is_active or user.role != UserRole.ADMIN:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        request_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный номер заявки.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(RefundRequest).where(
                RefundRequest.id == request_id
            )
        )
        request = result.scalar_one_or_none()

        if request is None or request.status != "pending":
            await callback.answer(
                "Заявка уже рассмотрена или не найдена.",
                show_alert=True
            )
            return

        result = await session.execute(
            select(User).where(User.id == request.student_id)
        )
        student = result.scalar_one_or_none()

        request.status = new_status
        await session.commit()

        if student is not None and student.is_active:
            try:
                await callback.bot.send_message(
                    student.telegram_id,
                    f"По вашей заявке №{request.id} принято решение: {status_text}.\n\n"
                    "Это решение по заявке, а не подтверждение фактического возврата Stars."
                )
            except Exception:
                pass

    await callback.message.edit_text(
        f"Заявка №{request_id}: {status_text}.\n\n"
        "Статус заявки сохранён. Платёж и доступ ученика не изменены.",
        reply_markup=InlineKeyboardBuilder().button(
            text="⬅️ К заявкам",
            callback_data="refund_requests"
        ).as_markup()
    )
    await callback.answer("Решение сохранено.")


@router.callback_query(F.data.startswith("refund_approve:"))
async def admin_refund_approve(callback: CallbackQuery):
    await process_refund_request(
        callback,
        "approved",
        "одобрена"
    )


@router.callback_query(F.data.startswith("refund_reject:"))
async def admin_refund_reject(callback: CallbackQuery):
    await process_refund_request(
        callback,
        "rejected",
        "отклонена"
    )