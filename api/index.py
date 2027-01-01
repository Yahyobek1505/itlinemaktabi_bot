"""Vercel Python runtime shu fayldagi `app` (ASGI) ni ishga tushiradi. Mantiq: bot/webhook.py

Vercel barcha so'rovlarni asl yo'li bilan shu ilovaga uzatadi (/api/webhook, /api/setup, /api/cron/...).
vercel.json'da rewrite qo'ymang: u yo'lni /api/index ga almashtirib yuboradi va hamma manzil "not found" bo'ladi.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot.webhook import app  # noqa: E402,F401
