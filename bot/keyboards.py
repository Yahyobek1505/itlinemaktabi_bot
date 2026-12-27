"""Ulangan ota-onaning doimiy menyusi."""
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

GRADES_BUTTON = "📊 Baholar"

PARENT_MENU = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=GRADES_BUTTON)]], resize_keyboard=True, is_persistent=True)
