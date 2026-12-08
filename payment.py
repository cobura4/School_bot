
from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    Message,
    PreCheckoutQuery,
    LabeledPrice,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.exceptions import TelegramAPIError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.db import SessionLocal
from app.models import (
    User,
    UserRole,
    Course,
    Enrollment,
    Payment,
    RefundRequest,
)

router = Router()

class RefundStates(StatesGroup):
    waiting_reason = State()


def parse_payload(payload: str):
    try:
        parts = payload.split(":")
        if len(parts) != 6 or parts[0] != "course" or parts[2] != "student" or parts[4] != "amount":
            return None

        course_id = int(parts[1])
        telegram_id = int(parts[3])
        amount = int(parts[5])

        if course_id <= 0 or telegram_id <= 0 or amount <= 0:
            return None

        return course_id, telegram_id, amount
    except (ValueError, IndexError):
        return None


@router.callback_query(F.data.startswith("purchase_course:"))
async def purchase_course(callback: CallbackQuery, bot: Bot):
    try:
        course_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный курс.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.telegram_id == callback.from_user.id,
                User.is_active.is_(True)
            )
        )
        user = result.scalar_one_or_none()

        if user is None or user.role not in (
    UserRole.STUDENT,
    UserRole.ADMIN
):
            await callback.answer("Покупка недоступна.", show_alert=True)
            return

        result = await session.execute(
            select(Course).where(
                Course.id == course_id,
                Course.is_published.is_(True)
            )
        )
        course = result.scalar_one_or_none()

        if course is None:
            await callback.answer("Курс не найден.", show_alert=True)
            return

        result = await session.execute(
            select(Enrollment).where(
                Enrollment.student_id == user.id,
                Enrollment.course_id == course.id,
                Enrollment.active.is_(True)
            )
        )
        if result.scalar_one_or_none():
            await callback.answer(
                "Вы уже записаны на этот курс.",
                show_alert=True
            )
            return

        if course.currency != "XTR" or course.price_minor <= 0:
            await callback.answer(
                "Для этого курса пока недоступна оплата.",
                show_alert=True
            )
            return

        amount = course.price_minor
        title = course.title[:32]
        description = (course.description or course.title)[:255]
        payload = (
            f"course:{course.id}:student:"
            f"{callback.from_user.id}:amount:{amount}"
        )

    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=title,
        description=description,
        payload=payload,
        provider_token="",
        currency="XTR",
        prices=[
            LabeledPrice(
                label=title,
                amount=amount
            )
        ],
    )

    await callback.answer()


@router.pre_checkout_query()
async def process_pre_checkout(
    query: PreCheckoutQuery,
):
    parsed = parse_payload(query.invoice_payload)

    if parsed is None:
        await query.answer(
            ok=False,
            error_message="Некорректный счёт."
        )
        return

    course_id, telegram_id, amount = parsed

    if query.from_user.id != telegram_id:
        await query.answer(
            ok=False,
            error_message="Этот счёт создан для другого пользователя."
        )
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.telegram_id == telegram_id,
                User.is_active.is_(True),
                User.role.in_([UserRole.STUDENT, UserRole.ADMIN])
            )
        )
        user = result.scalar_one_or_none()

        result = await session.execute(
            select(Course).where(
                Course.id == course_id,
                Course.is_published.is_(True)
            )
        )
        course = result.scalar_one_or_none()

        if user is None or course is None:
            await query.answer(
                ok=False,
                error_message="Пользователь или курс недоступен."
            )
            return

        if (
            query.currency != "XTR"
            or query.total_amount != amount
            or course.currency != "XTR"
            or course.price_minor != amount
        ):
            await query.answer(
                ok=False,
                error_message="Сумма счёта изменилась. Создайте новый счёт."
            )
            return

        result = await session.execute(
            select(Enrollment).where(
                Enrollment.student_id == user.id,
                Enrollment.course_id == course.id,
                Enrollment.active.is_(True)
            )
        )

        if result.scalar_one_or_none():
            await query.answer(
                ok=False,
                error_message="Вы уже записаны на этот курс."
            )
            return

    await query.answer(ok=True)


@router.message(F.successful_payment)
async def successful_payment(message: Message):
    payment = message.successful_payment
    parsed = parse_payload(payment.invoice_payload)

    if parsed is None:
        await message.answer(
            "Платёж получен, но данные счёта не распознаны. "
            "Обратитесь к администратору."
        )
        return

    course_id, telegram_id, expected_amount = parsed

    if (
        message.from_user is None
        or message.from_user.id != telegram_id
        or payment.currency != "XTR"
        or payment.total_amount != expected_amount
    ):
        await message.answer(
            "Не удалось автоматически подтвердить данные платежа. "
            "Обратитесь к администратору."
        )
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(Payment).where(
                Payment.telegram_payment_charge_id
                == payment.telegram_payment_charge_id
            )
        )

        if result.scalar_one_or_none():
            await message.answer("Этот платёж уже обработан.")
            return

        result = await session.execute(
            select(User).where(
                User.telegram_id == telegram_id
            )
        )
        user = result.scalar_one_or_none()

        result = await session.execute(
            select(Course).where(Course.id == course_id)
        )
        course = result.scalar_one_or_none()

        if user is None or course is None:
            await message.answer(
                "Платёж получен. Не удалось найти курс или пользователя. "
                "Обратитесь к администратору."
            )
            return

        session.add(
            Payment(
                student_id=user.id,
                course_id=course.id,
                currency=payment.currency,
                total_amount=payment.total_amount,
                telegram_payment_charge_id=(
                    payment.telegram_payment_charge_id
                ),
                provider_payment_charge_id=(
                    payment.provider_payment_charge_id or ""
                ),
            )
        )

        result = await session.execute(
            select(Enrollment).where(
                Enrollment.student_id == user.id,
                Enrollment.course_id == course.id
            )
        )
        enrollment = result.scalar_one_or_none()

        if enrollment is None:
            session.add(
                Enrollment(
                    student_id=user.id,
                    course_id=course.id,
                    active=True
                )
            )
        else:
            enrollment.active = True

        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()

            result = await session.execute(
                select(Payment).where(
                    Payment.telegram_payment_charge_id
                    == payment.telegram_payment_charge_id
                )
            )

            if result.scalar_one_or_none():
                await message.answer("Этот платёж уже обработан.")
            else:
                await message.answer(
                    "Платёж получен, но сохранить его не удалось. "
                    "Не оплачивайте повторно. Обратитесь к администратору."
                )

            return

    await message.answer(
        f"✅ Оплата прошла успешно!\n\n"
        f"📘 Курс: {course.title}\n"
        f"⭐ Оплачено: {payment.total_amount} Stars\n\n"
        f"Курс добавлен в раздел «Мои курсы»."
    )




@router.callback_query(F.data == "refund_student_start")
async def refund_student_start(callback: CallbackQuery):
    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.telegram_id == callback.from_user.id,
                User.is_active.is_(True)
            )
        )
        user = result.scalar_one_or_none()

        if user is None or user.role != UserRole.STUDENT:
            await callback.answer("Доступ ограничен.", show_alert=True)
            return

        result = await session.execute(
            select(Payment, Course)
            .join(Course, Course.id == Payment.course_id)
            .where(
                Payment.student_id == user.id,
                Payment.refunded.is_(False)
            )
            .order_by(Payment.created_at.desc())
        )
        purchases = result.all()

    if not purchases:
        await callback.message.edit_text(
            "У вас пока нет покупок, для которых можно подать заявку."
        )
        await callback.answer()
        return

    builder = InlineKeyboardBuilder()

    for payment, course in purchases[:20]:
        builder.button(
            text=f"{course.title} — {payment.total_amount} ⭐",
            callback_data=f"refund_course:{payment.id}"
        )

    builder.button(
        text="⬅️ Главное меню",
        callback_data="back_main"
    )
    builder.adjust(1)

    await callback.message.edit_text(
        "💳 **Запрос возврата**\n\n"
        "Выберите покупку, по которой хотите обратиться "
        "к администрации:",
        reply_markup=builder.as_markup(),
        parse_mode="Markdown"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("refund_course:"))
async def refund_course(callback: CallbackQuery, state: FSMContext):
    try:
        payment_id = int(callback.data.split(":")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный запрос.", show_alert=True)
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.telegram_id == callback.from_user.id,
                User.is_active.is_(True)
            )
        )
        user = result.scalar_one_or_none()

        if user is None or user.role != UserRole.STUDENT:
            await callback.answer("Доступ ограничен.", show_alert=True)
            return

        result = await session.execute(
            select(Payment).where(
                Payment.id == payment_id,
                Payment.student_id == user.id,
                Payment.refunded.is_(False)
            )
        )
        payment = result.scalar_one_or_none()

        if payment is None:
            await callback.answer(
                "Покупка не найдена или недоступна.",
                show_alert=True
            )
            return

    await state.clear()
    await state.update_data(refund_payment_id=payment_id)
    await state.set_state(RefundStates.waiting_reason)

    await callback.message.edit_text(
        "📝 Напишите причину, по которой хотите запросить возврат.\n\n"
        "Заявка будет отправлена администрации на рассмотрение. "
        "Отправка заявки сама по себе не означает возврат денег."
    )
    await callback.answer()


@router.message(RefundStates.waiting_reason)
async def receive_refund_reason(message: Message, state: FSMContext):
    if message.from_user is None:
        return

    reason = (message.text or "").strip()

    if not reason:
        await message.answer("Пожалуйста, отправьте причину текстом.")
        return

    if len(reason) > 1000:
        await message.answer(
            "Причина слишком длинная. Напишите её короче — до 1000 символов."
        )
        return

    data = await state.get_data()
    payment_id = data.get("refund_payment_id")

    if not payment_id:
        await state.clear()
        await message.answer("Заявка не найдена. Начните заново из меню.")
        return

    async with SessionLocal() as session:
        result = await session.execute(
            select(User).where(
                User.telegram_id == message.from_user.id,
                User.is_active.is_(True)
            )
        )
        user = result.scalar_one_or_none()

        if user is None or user.role != UserRole.STUDENT:
            await state.clear()
            await message.answer("Доступ ограничен.")
            return

        result = await session.execute(
            select(Payment).where(
                Payment.id == payment_id,
                Payment.student_id == user.id,
                Payment.refunded.is_(False)
            )
        )
        payment = result.scalar_one_or_none()

        if payment is None:
            await state.clear()
            await message.answer("Покупка не найдена или недоступна.")
            return

        result = await session.execute(
            select(RefundRequest).where(
                RefundRequest.payment_id == payment_id,
                RefundRequest.status == "pending"
            )
        )
        existing_request = result.scalar_one_or_none()

        if existing_request:
            await state.clear()
            await message.answer(
                "По этой покупке уже есть заявка, ожидающая рассмотрения."
            )
            return

        result = await session.execute(
            select(Course).where(Course.id == payment.course_id)
        )
        course = result.scalar_one_or_none()

        course_title = course.title if course else "Курс не найден"
        student_name = user.display_name or "Без имени"
        student_telegram_id = user.telegram_id
        payment_amount = payment.total_amount

        result = await session.execute(
            select(User).where(
                User.role == UserRole.ADMIN,
                User.is_active.is_(True)
            )
        )
        admin_ids = [
            admin.telegram_id for admin in result.scalars().all()
        ]

        request = RefundRequest(
            student_id=user.id,
            payment_id=payment_id,
            reason=reason,
            status="pending"
        )
        session.add(request)
        await session.commit()

    await state.clear()

    await message.answer(
        "✅ Ваша заявка на возврат отправлена администрации.\n\n"
        "Она будет рассмотрена отдельно. Отправка заявки не означает, "
        "что деньги уже возвращены."
    )

    notification = (
        "💳 Новая заявка на возврат\n\n"
        f"Ученик: {student_name}\n"
        f"Telegram ID: {student_telegram_id}\n"
        f"Покупка №{payment_id}\n"
        f"Курс: {course_title}\n"
        f"Сумма: {payment_amount} Stars\n\n"
        f"Причина:\n{reason}"
    )

    for admin_id in admin_ids:
        try:
            await message.bot.send_message(
                admin_id,
                notification
            )
        except TelegramAPIError:
            continue