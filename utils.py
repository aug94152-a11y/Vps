#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════════════════════════════════
  🧰 دوال مساعدة بوت فلوحي
═══════════════════════════════════════════════════════════════════════════════════
"""

import re
import html
import time
import random
import hashlib
import logging
from datetime import datetime

import config

logger = logging.getLogger("Flo7iUtils")


# ── تنظيف النص ──
def clean_text(text: str) -> str:
    """تنظيف النص من التشكيل والتكرار"""
    if not text:
        return ""
    text = re.sub(r'[ً-ٰٟـ]', '', text)
    text = re.sub(r'(.){2,}', r'\1\1', text)
    return text.strip()


def escape_md(text: str) -> str:
    """تجاوز رموز Markdown"""
    chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
    for ch in chars:
        text = text.replace(ch, f'\\{ch}')
    return text


def format_duration(minutes: int) -> str:
    """تنسيق المدة بالعربية"""
    if minutes < 60:
        return f"{minutes} دقيقة"
    elif minutes < 1440:
        h = minutes // 60
        m = minutes % 60
        return f"{h} ساعة{' و ' + str(m) + ' دقيقة' if m else ''}"
    else:
        d = minutes // 1440
        h = (minutes % 1440) // 60
        return f"{d} يوم{' و ' + str(h) + ' ساعة' if h else ''}"


def get_iraqi_greeting(name: str) -> str:
    """تحية عراقية حسب الوقت"""
    hour = datetime.now().hour
    greetings = {
        (5, 12): f"صباح الخير يا {name}! 🌅 هلا والله",
        (12, 14): f"هلا والله يا {name}! ☀️ الظهر عليكم",
        (14, 17): f"عصرية مسعورة يا {name}! 🌤️",
        (17, 21): f"مساء الخير يا {name}! 🌆 هلا بالغالي",
        (21, 24): f"عباله نومة حلوة يا {name}! 🌙",
        (0, 5): f"ماكو نوم يا {name}! 🌃 همسات الليل"
    }
    for (start, end), msg in greetings.items():
        if start <= hour < end:
            return msg
    return f"هلا والله يا {name}! 🤍"


def generate_captcha():
    """توليد سؤال CAPTCHA"""
    a, b = random.randint(1, 15), random.randint(1, 15)
    op = random.choice(['+', '-'])
    if op == '+':
        q = f"{a}+{b}"
        ans = a + b
    else:
        if a < b:
            a, b = b, a
        q = f"{a}-{b}"
        ans = a - b
    return q, ans


# ── أنظمة التتبع ──
SPAM_TRACK = {}
TEXT_SPAM_TRACK = {}
CAPTCHA_STATE = {}
JOIN_TRACK = {}
HEALTH_ERRORS = 0
sticker_spam_violations = {}


def _purge_dict_entries(data_dict, now, max_age):
    """تنظيف السجلات القديمة من القاموس"""
    cleaned = 0
    keys_to_remove = []
    for key in list(data_dict.keys()):
        if isinstance(data_dict[key], dict):
            sub_cleaned = _purge_dict_entries(data_dict[key], now, max_age)
            cleaned += sub_cleaned
            if not data_dict[key]:
                keys_to_remove.append(key)
        elif isinstance(data_dict[key], list):
            old_len = len(data_dict[key])
            if old_len > 0 and isinstance(data_dict[key][0], tuple) and len(data_dict[key][0]) == 2:
                data_dict[key] = [(t, ts) for t, ts in data_dict[key] if now - ts < max_age]
                cleaned += old_len - len(data_dict[key])
            if not data_dict[key]:
                keys_to_remove.append(key)
        elif isinstance(data_dict[key], (int, float)):
            if now - data_dict[key] > max_age:
                keys_to_remove.append(key)
                cleaned += 1

    for key in keys_to_remove:
        del data_dict[key]

    return cleaned


# ── قوائم الشتائم العراقية ──
SWEAR_WORDS = [
    "كس امك", "كس اختك", "كس ام", "كس اخت", "كس اخوك", "كس ابوك",
    "كس امكم", "كس اختكم", "كس اخوكم", "كس ابوكم",
    "كسمك", "كسختك", "كسمكم", "كسختكم",
    "نيج", "نيچ", "انيج", "بنيج", "بنيجك", "بنيجكم",
    "طيز", "طيزك", "طيزكم", "طيز امك", "طيز اختك",
    "زب", "زبي", "زبك", "زبكم", "لحس", "مص", "خول",
    "خولك", "خولكم", "لوطي", "لواط", "شرموط", "شرموطة",
    "شرموطتك", "شرموطتكم", "قحب", "قحبة", "قحبتك", "قحبتكم",
    "عاهر", "عاهرة", "عاهرتك", "عاهرتكم",
    "منيوك", "منيوچ", "منيك", "متناك", "متناكة", "متناكتك",
    "ديوث", "ديوثك", "ديوثكم", "ديوثين", "ديوثة",
    "كس", "كسك", "كسكم", "بكس", "بكسمك", "بكسختك",
    "انيك", "انيكك", "انيككم", "بنيك", "بنيكك",
    "فروخ", "فروخك", "فروخكم", "بنات شوارع",
    "عرص", "عرصك", "عرصكم", "وسخ", "وسخين",
    "ابن كلب", "ابن كحبة", "ابن شرموطة",
    "بن الكلب", "بن الكحبة", "بن الشرموطة",
    "خنيث", "خنيثة", "خنث", "مخنث",
    "كواد", "كوادة", "كوادين", "كوادات",
    "سكس", "ساحق", "سحاق", "سحاقية",
    "فشخ", "فشخت", "فشخك",
    "يلعن", "يلعنك", "يلعنكم", "لعن", "لعنة",
]


def contains_swear(text: str) -> tuple:
    """التحقق من وجود شتائم في النص"""
    text_clean = clean_text(text.lower())
    for word in SWEAR_WORDS:
        if word in text_clean:
            return True, word
    return False, None


# ── محرك NLP العراقي ──
class IraqiNLP:
    """معالجة نصوص عراقية ذكية"""
    _diacritics = re.compile(r'[\u064B-\u065F\u0670\u0640]')
    _extra_spaces = re.compile(r'\s+')
    _repeated = re.compile(r'(.)\u0001{2,}')

    _bad_words = {
        'كس', 'كسم', 'كسخت', 'كسام', 'كساخ', 'كساب', 'عير', 'طيز', 'قحبه', 'شرموطه',
        'ديوث', 'لوطي', 'منيوك', 'فشخ', 'خول', 'عاهرة', 'ساحق', 'وصخ', 'كلب',
        'حيوان', 'نجس', 'حقير', 'تافه', 'غبي', 'حمار', 'بغل', 'خنزير'
    }

    @classmethod
    def normalize(cls, text: str) -> str:
        if not text:
            return ""
        text = cls._diacritics.sub('', text)
        text = cls._extra_spaces.sub(' ', text)
        text = cls._repeated.sub(r'\1\1', text)
        return text.strip().lower()

    @classmethod
    def contains_bad_word(cls, text: str) -> tuple:
        normalized = cls.normalize(text)
        for word in normalized.split():
            clean = re.sub(r'[^\w]', '', word)
            if clean in cls._bad_words:
                return True, clean
            for bad in cls._bad_words:
                if bad in clean:
                    return True, bad
        return False, ""


# ── دوال مساعدة Telegram ──
async def is_user_admin(bot, chat_id, user_id) -> bool:
    """التحقق إذا كان المستخدم مشرفاً"""
    try:
        from telegram import ChatMember
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]
    except Exception as e:
        logger.debug(f"is_user_admin error: {e}")
        return False


async def is_group_owner(bot, chat_id, user_id) -> bool:
    """التحقق إذا كان المستخدم مالكاً"""
    try:
        from telegram import ChatMember
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status == ChatMember.OWNER
    except Exception as e:
        logger.debug(f"is_group_owner error: {e}")
        return False


async def can_bot_restrict(bot, chat_id) -> bool:
    """التحقق إذا كان البوت يستطيع تقييد الأعضاء"""
    try:
        from telegram import ChatMember
        me = await bot.get_chat_member(chat_id, bot.id)
        if me.status == ChatMember.OWNER:
            return True
        if me.status == ChatMember.ADMINISTRATOR:
            return getattr(me, 'can_restrict_members', False)
        return False
    except Exception as e:
        logger.debug(f"can_bot_restrict error: {e}")
        return False


async def get_target_user(update, context):
    """الحصول على المستخدم المستهدف من الرد أو اليوزر أو الآي دي"""
    msg = update.message
    if msg.reply_to_message and msg.reply_to_message.from_user:
        return msg.reply_to_message.from_user
    if context.args:
        arg = context.args[0]
        if arg.isdigit():
            try:
                member = await context.bot.get_chat_member(update.effective_chat.id, int(arg))
                return member.user
            except Exception as e:
                logger.debug(f"get_target_user by ID failed: {e}")
                return None
        if arg.startswith('@'):
            username = arg[1:].lower()
            try:
                admins = await context.bot.get_chat_administrators(update.effective_chat.id)
                for m in admins:
                    if m.user.username and m.user.username.lower() == username:
                        return m.user
                # البحث في الأعضاء
                async for member in context.bot.get_chat_members(update.effective_chat.id):
                    if member.user.username and member.user.username.lower() == username:
                        return member.user
            except Exception as e:
                logger.debug(f"get_target_user by username failed: {e}")
                return None
    return None
