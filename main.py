import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand

from app.config import get_settings
from app.db import init_db
from app.handlers.admin import router as admin_router
from app.handlers.users import router as users_router
from app.handlers.menu import router as menu_router
from app.handlers.course_create import router as course_create_router
from app.handlers.teacher_manage import router as teacher_manage_router
from app.handlers.course_manage import router as course_manage_router
from app.handlers.payment import router as payment_router
from app.handlers.lesson_manage import router as lesson_manage_router
from app.handlers.homework import router as homework_router
from app.handlers.broadcast import router as broadcast_router

logging.basicConfig(level=logging.INFO)
settings = get_settings()



async def main() -> None:
    print("1. Запуск приложения...")

    await init_db()
    print("2. Подключение к базе данных успешно!")

    bot = Bot(token=settings.bot_token)
    dp = Dispatcher()

    dp.include_router(admin_router)
    dp.include_router(users_router)
    dp.include_router(homework_router)
    dp.include_router(menu_router)
    dp.include_router(course_create_router)
    dp.include_router(teacher_manage_router)
    dp.include_router(course_manage_router)
    dp.include_router(payment_router)
    dp.include_router(lesson_manage_router)
    dp.include_router(broadcast_router)

    print("3. Проверяем Telegram-бота...")

    me = await bot.get_me()
    print(f"4. Бот подключён: @{me.username}")

    try:
        print("5. Бот запущен и ожидает сообщения!")
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
