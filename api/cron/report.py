"""Vercel funksiyasi: /api/cron/report. Har manzil alohida fayl — so'rov yo'li o'zgarmay kelishi uchun
(rewrites ishlatilsa Vercel yo'lni /api/index deb uzatadi). Mantiq: bot/webhook.py"""
import os
import sys

_root = os.path.abspath(__file__)
for _ in range(3):
    _root = os.path.dirname(_root)
sys.path.insert(0, _root)

from bot.webhook import app  # noqa: E402,F401
