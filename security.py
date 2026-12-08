from functools import wraps
from aiogram.types import Message

from app.config import get_settings


def is_admin(telegram_id: int) -> bool:
    return telegram_id in get_settings().admins


async def require_admin(message: Message) -> bool:
    # Не полагайтесь на скрытие кнопок: проверяйте права в каждом обработчике.
    if not message.from_user or not is_admin(message.from_user.id):
        await message.answer("Недостаточно прав.")
        return False
    return True
