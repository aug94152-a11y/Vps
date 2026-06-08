#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════════════════════════════════
  ⚙️ إعدادات بوت فلوحي – النسخة الاحترافية v7.0
═══════════════════════════════════════════════════════════════════════════════════
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Telegram Bot ──
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))

# ── Telethon API ──
API_ID = int(os.getenv("API_ID", "32678790"))
API_HASH = os.getenv("API_HASH", "fcddc084f2673710ac21e85ac301bdaf")
SESSION_NAME = "flo7i_session"

# ── Owner Info ──
OWNER_NAME = os.getenv("OWNER_NAME", "ابو فلاح")
OWNER_USERNAME = os.getenv("OWNER_USERNAME", "H_511asn")

# ── AI Settings ──
AI_COOLDOWN = 4
MAX_AI_HISTORY = 10

# ── Bot Identity ──
BOT_NAMES = ["فلوحي", "flo7i", "فلاحي", "فلوحة", "flo7a", "فلوحه"]

# ── Database ──
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flo7i_data.db")

# ── Protection ──
STICKER_SPAM_RESET = 3600
MAX_MESSAGE_LOG = 5000
SPAM_WINDOW_SECONDS = 3
SPAM_MAX_COUNT = 4
TEXT_SPAM_WINDOW = 10
TEXT_SPAM_MAX_COUNT = 4
NEW_USER_RESTRICT_SECONDS = 86400
MUTE_AFTER_3_WARNS_SECONDS = 3600
SWEAR_MUTE_SECONDS = 7200
CAPTCHA_FAIL_MUTE_SECONDS = 600
CAPTCHA_MAX_ATTEMPTS = 3

# ── Logging ──
LOG_FORMAT = '%(asctime)s | %(levelname)-8s | %(message)s'
LOG_DATE_FORMAT = '%Y-%m-%d %H:%M:%S'
