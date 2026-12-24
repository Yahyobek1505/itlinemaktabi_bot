"""Vercel Python runtime shu fayldagi `app` (ASGI) ni ishga tushiradi. Mantiq: bot/webhook.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot.webhook import app  # noqa: E402,F401
