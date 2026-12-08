from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder



def main_menu(role: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()

    kb.button(text="📚 Каталог курсов", callback_data="catalog")
    kb.button(text="🎓 Мои курсы", callback_data="my_courses")
    kb.button(text="📝 Домашние задания", callback_data="homework")
    kb.button(text="👤 Мой профиль", callback_data="profile")

    if role == "student":
        kb.button(
            text="💳 Запросить возврат",
            callback_data="refund_student_start"
        )

    if role in ("teacher", "admin"):
        kb.button(
            text="👨‍🏫 Панель преподавателя",
            callback_data="teacher_panel"
        )

    if role == "admin":
        kb.button(
            text="⚙️ Панель администратора",
            callback_data="admin_panel"
        )

    kb.adjust(2)
    return kb.as_markup()




def admin_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()

    kb.button(text="➕ Создать курс", callback_data="create_course")
    kb.button(text="📚 Управление курсами", callback_data="manage_courses")
    kb.button(text="🎬 Управление уроками", callback_data="manage_lessons")
    kb.button(text="👥 Пользователи", callback_data="users")
    kb.button(
        text="🔐 Доступ учеников",
        callback_data="manage_enrollments"
    )
    kb.button(text="💰 Продажи", callback_data="sales")
    kb.button(text="↩️ Заявки на возврат", callback_data="refund_requests")
    kb.button(text="📊 Статистика", callback_data="statistics")
    kb.button(text="📨 Рассылка", callback_data="broadcast")
    kb.button(text="👨‍🏫 Назначить преподавателя", callback_data="manage_teachers")
    kb.button(text="⬅️ Главное меню", callback_data="back_main")

    kb.adjust(2)
    return kb.as_markup()


def teacher_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()

    kb.button(text="📚 Мои курсы", callback_data="teacher_courses")
    kb.button(text="📝 Работы на проверку", callback_data="teacher_homework")
    kb.button(text="⬅️ Главное меню", callback_data="back_main")

    kb.adjust(1)
    return kb.as_markup()


def back_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ Назад", callback_data="back_main")
    return kb.as_markup()