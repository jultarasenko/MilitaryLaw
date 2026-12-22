"""Unified reply keyboards for all commands."""

from __future__ import annotations

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

# Shown in the message input field, so the user sees whether to tap or type
PICK_BUTTON_PLACEHOLDER = "👇 Натисніть кнопку внизу"
TYPE_NUMBER_PLACEHOLDER = "⌨️ Напишіть число"

# Telegram chat for booking a consultation
CONSULTATION_URL = "https://t.me/Tarasenko_d_pomichnik"
CONSULTATION_BUTTON = "✍️ Записатися на індивідуальну консультацію"
# Sent just before a final message: it brings this result's reply keyboard, since the
# final message itself carries the inline consultation button (one message can't have both)
RESULT_READY_NOTE = "✅ Готово! Результат — нижче 👇"


def consultation_button() -> InlineKeyboardMarkup:
    """Inline button under a final message that opens the consultation chat in Telegram."""
    return InlineKeyboardMarkup([[InlineKeyboardButton(CONSULTATION_BUTTON, url=CONSULTATION_URL)]])


async def reply_final(message: Message, text: str, nav_keyboard=None, **kwargs) -> None:
    """Send a final message (ending with CLOSING_NOTE) with the consultation button.

    nav_keyboard, if given, goes with a short note sent first, so the reply keyboard
    is on screen while the final message keeps the inline button.
    """
    if nav_keyboard is not None:
        await message.reply_text(RESULT_READY_NOTE, reply_markup=nav_keyboard)
    await message.reply_text(
        text, reply_markup=consultation_button(), parse_mode="HTML", **kwargs
    )


def build_grid_keyboard(
    options: list[str], per_row: int, placeholder: str = PICK_BUTTON_PLACEHOLDER
) -> ReplyKeyboardMarkup:
    """Reply keyboard with options laid out per_row in a row, plus navigation buttons.

    The keyboard stays open (is_persistent) and the input field placeholder says
    whether to tap a button or type.
    """
    buttons = [
        [KeyboardButton(opt) for opt in options[i:i + per_row]]
        for i in range(0, len(options), per_row)
    ]
    buttons.append([KeyboardButton("← Назад"), KeyboardButton("↑ Меню")])
    return ReplyKeyboardMarkup(
        buttons,
        one_time_keyboard=False,
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder=placeholder,
    )


def build_options_keyboard(options: list[str]) -> ReplyKeyboardMarkup:
    """Build reply keyboard with one option per row and navigation buttons."""
    return build_grid_keyboard(options, per_row=1)


VIDSTROCHKA_BUTTON = "Відстрочка після звільнення у зв'язку із закінченням контракту"
# Earlier labels that may still be on users' persistent menu keyboards
VIDSTROCHKA_LEGACY_BUTTONS = ("Відстрочка", "Відстрочка після звільнення по закінченню контракту")
PRYDATNIST_BUTTON = "ВЛК"
PRYDATNIST_LEGACY_BUTTONS = ("Придатність",)


def build_main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Build main menu keyboard for command selection."""
    buttons = [
        [KeyboardButton(VIDSTROCHKA_BUTTON)],
        [KeyboardButton(PRYDATNIST_BUTTON)],
        [KeyboardButton("СЗЧ")],
    ]
    return ReplyKeyboardMarkup(
        buttons,
        one_time_keyboard=False,
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder=PICK_BUTTON_PLACEHOLDER,
    )


# Vidstrochka keyboards
def vidstrochka_gate_2022() -> ReplyKeyboardMarkup:
    return build_options_keyboard([
        "Так, до 24.02.2022 р.",
        "Ні, після 24.02.2022 р.",
        "Тільки планую укласти контракт",
    ])


def vidstrochka_contract_status() -> ReplyKeyboardMarkup:
    return build_options_keyboard([
        "Так, на певний строк",
        "Ні, до закінчення особливого періоду",
    ])


def vidstrochka_contract_extension() -> ReplyKeyboardMarkup:
    return build_options_keyboard([
        "Так, було",
        "Ні, не було",
    ])


def vidstrochka_contract_type() -> ReplyKeyboardMarkup:
    return build_options_keyboard([
        "Згідно Постанови КМУ №768 від 12.06.2026 р. (мотиваційний)",
        "Згідно Постанови КМУ №153 від 11.02.2025 р. (18-24)",
        "Інший (на загальних підставах)",
    ])


def vidstrochka_contract_term_768() -> ReplyKeyboardMarkup:
    return build_options_keyboard([
        "Від 6 міс.",
        "10 міс.",
        "12 міс.",
        "24 міс.",
    ])


def vidstrochka_age_at_signing() -> ReplyKeyboardMarkup:
    return build_options_keyboard([
        "18-25 років",
        "25 років та старше",
    ])


def vidstrochka_contract_term() -> ReplyKeyboardMarkup:
    return build_options_keyboard([
        "1 рік",
        "Більше 1 року",
    ])


def vidstrochka_discharged_before_768() -> ReplyKeyboardMarkup:
    return build_options_keyboard([
        "Так, до 16.06.2026 р.",
        "Ні, після 16.06.2026 р.",
    ])


def text_input_keyboard() -> ReplyKeyboardMarkup:
    """Keyboard for typing a number (back/menu only, no option buttons)."""
    return build_grid_keyboard([], per_row=1, placeholder=TYPE_NUMBER_PLACEHOLDER)


def result_actions() -> ReplyKeyboardMarkup:
    """Reply keyboard for result navigation (back and menu only)."""
    return build_grid_keyboard([], per_row=1)


def vidstrochka_registration_question() -> ReplyKeyboardMarkup:
    return build_options_keyboard(["Так", "Ні"])


def result_actions_with_contract() -> ReplyKeyboardMarkup:
    """Reply keyboard for planning contract result with option to select contract."""
    return build_grid_keyboard(["📋 Обрати контракт"], per_row=1)
