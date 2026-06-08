#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════════════════════════════════
  🛡️ أنظمة الحماية المتقدمة – بوت فلوحي
  • مكافحة السبام (ملصقات + نص)
  • فلتر الشتائم
  • قفل المحتوى
  • حماية الأعضاء الجدد
  • CAPTCHA تفاعلي
  • مكافحة انضمام جماعي
═══════════════════════════════════════════════════════════════════════════════════
"""

import html
import time
import hashlib
import logging
import random
from telegram import ChatPermissions
from telegram.error import BadRequest, Forbidden

import config
from database import (
    db_execute, get_cached_setting, set_cached_setting,
    ensure_chat_settings
)
from utils import (
    is_user_admin, can_bot_restrict, contains_swear,
    IraqiNLP, generate_captcha, SPAM_TRACK, TEXT_SPAM_TRACK,
    CAPTCHA_STATE, JOIN_TRACK, HEALTH_ERRORS
)

logger = logging.getLogger("Flo7iProtection")


# ── أنواع القفل ──
LOCK_TYPES = {
    "stickers": {"name": "الملصقات", "check": lambda m: m.sticker is not None},
    "gifs": {"name": "الصور المتحركة", "check": lambda m: m.animation is not None},
    "forwards": {"name": "التوجيه", "check": lambda m: m.forward_origin is not None},
    "photos": {"name": "الصور", "check": lambda m: m.photo is not None},
    "links": {"name": "الروابط", "check": lambda m: m.text and ("http://" in m.text or "https://" in m.text or "t.me/" in m.text or "www." in m.text)},
    "videos": {"name": "الفيديو", "check": lambda m: m.video is not None},
    "voice": {"name": "الرسائل الصوتية", "check": lambda m: m.voice is not None or m.audio is not None},
    "documents": {"name": "الملفات", "check": lambda m: m.document is not None},
}

LOCK_MAP = {
    "ملصقات": "stickers", "صورمتحركة": "gifs", "توجيه": "forwards",
    "صور": "photos", "روابط": "links", "فيديو": "videos",
    "صوت": "voice", "ملفات": "documents"
}


# ── فحص قفل المحتوى ──
async def check_content_locks(update, context):
    """فحص إذا كان نوع المحتوى مغلقاً"""
    msg = update.message
    chat = update.effective_chat
    user = update.effective_user

    if not msg or not chat or chat.type == 'private':
        return False
    if await is_user_admin(context.bot, chat.id, user.id):
        return False

    ensure_chat_settings(chat.id)

    for lock_key, lock_info in LOCK_TYPES.items():
        is_locked = get_cached_setting(chat.id, lock_key, 0)
        if is_locked and lock_info["check"](msg):
            try:
                await msg.delete()
                await context.bot.send_message(
                    chat.id,
                    f"🚫 {user.mention_html()} {lock_info['name']} مغلقة!",
                    parse_mode='HTML'
                )
                return True
            except (BadRequest, Forbidden) as e:
                logger.debug(f"Content lock delete error: {e}")
                return True
    return False


# ── فلتر الشتائم ──
async def check_swearing(update, context):
    """فحص وجود شتائم في الرسالة"""
    msg = update.message
    chat = update.effective_chat
    user = update.effective_user

    if not msg or not msg.text or not chat or chat.type == 'private':
        return False
    if await is_user_admin(context.bot, chat.id, user.id):
        return False

    ensure_chat_settings(chat.id)
    if not get_cached_setting(chat.id, 'swear_filter', 1):
        return False

    # استخدام الطريقتين للتحقق
    has_swear1, word1 = contains_swear(msg.text)
    has_swear2, word2 = IraqiNLP.contains_bad_word(msg.text)

    if not has_swear1 and not has_swear2:
        return False

    word = word1 or word2

    try:
        await msg.delete()
    except:
        pass

    # إضافة تحذير
    db_execute(
        "INSERT INTO warnings (user_id, chat_id, count) VALUES (?, ?, 1) "
        "ON CONFLICT(user_id, chat_id) DO UPDATE SET count = count + 1",
        (user.id, chat.id)
    )
    row = db_execute(
        "SELECT count FROM warnings WHERE user_id=? AND chat_id=?",
        (user.id, chat.id), fetchone=True
    )
    count = row[0] if row else 1

    if count >= 3:
        if await can_bot_restrict(context.bot, chat.id):
            try:
                perms = ChatPermissions(can_send_messages=False)
                until = int(time.time() + config.SWEAR_MUTE_SECONDS)
                await context.bot.restrict_chat_member(
                    chat.id, user.id, permissions=perms, until_date=until
                )
                db_execute("DELETE FROM warnings WHERE user_id=? AND chat_id=?", (user.id, chat.id))
                db_execute(
                    "INSERT INTO mutes (user_id, chat_id, until_date, muted_by) VALUES (?, ?, ?, ?)",
                    (user.id, chat.id, until, context.bot.id)
                )
                await context.bot.send_message(
                    chat.id,
                    f"🔇 {user.mention_html()} كتم تلقائي (شتيمة: {html.escape(word)}) ساعتين.",
                    parse_mode='HTML'
                )
            except (BadRequest, Forbidden) as e:
                global HEALTH_ERRORS
                HEALTH_ERRORS += 1
        return True

    warn_bar = "🔴" * count + "⚪" * (3 - count)
    await context.bot.send_message(
        chat.id,
        f"⚠️ {user.mention_html()} تحذير ({count}/3) بسبب لغة غير لائقة.\n{warn_bar}",
        parse_mode='HTML'
    )
    return True


# ── مكافحة سبام الملصقات/الصور المتحركة ──
async def check_spam(update, context):
    """فحص سبام الملصقات والصور المتحركة"""
    msg = update.message
    chat = update.effective_chat
    user = update.effective_user

    if not msg or not chat or chat.type == 'private':
        return False
    if await is_user_admin(context.bot, chat.id, user.id):
        return False
    if not (msg.sticker or msg.animation):
        return False

    chat_id = chat.id
    user_id = user.id
    now = time.time()

    if chat_id not in SPAM_TRACK:
        SPAM_TRACK[chat_id] = {}
    if user_id not in SPAM_TRACK[chat_id]:
        SPAM_TRACK[chat_id][user_id] = []

    SPAM_TRACK[chat_id][user_id].append(('sticker' if msg.sticker else 'gif', now))
    SPAM_TRACK[chat_id][user_id] = [
        (t, ts) for t, ts in SPAM_TRACK[chat_id][user_id]
        if now - ts < config.SPAM_WINDOW_SECONDS
    ]

    if len(SPAM_TRACK[chat_id][user_id]) >= config.SPAM_MAX_COUNT:
        try:
            await msg.delete()
        except:
            pass

        context.bot_data.setdefault('spam_violations', {}).setdefault(chat_id, {}).setdefault(user_id, 0)
        context.bot_data['spam_violations'][chat_id][user_id] += 1
        violations = context.bot_data['spam_violations'][chat_id][user_id]

        if violations >= 3:
            if await can_bot_restrict(context.bot, chat.id):
                try:
                    perms = ChatPermissions(can_send_messages=False)
                    await context.bot.restrict_chat_member(
                        chat.id, user.id, permissions=perms,
                        until_date=int(now + 3600)
                    )
                    context.bot_data['spam_violations'][chat_id][user_id] = 0
                    await context.bot.send_message(
                        chat.id,
                        f"🔇 {user.mention_html()} كتم ساعة لتكرار السبام السريع."
                    )
                except (BadRequest, Forbidden) as e:
                    global HEALTH_ERRORS
                    HEALTH_ERRORS += 1
            return True

        await context.bot.send_message(
            chat.id,
            f"⚠️ {user.mention_html()} سبام سريع! ({violations}/3)"
        )
        return True

    return False


# ── مكافحة تكرار النص ──
async def check_text_spam(update, context):
    """فحص تكرار نفس الرسالة النصية"""
    msg = update.message
    chat = update.effective_chat
    user = update.effective_user

    if not msg or not msg.text or not chat or chat.type == 'private':
        return False
    if await is_user_admin(context.bot, chat.id, user.id):
        return False

    ensure_chat_settings(chat.id)
    if not get_cached_setting(chat.id, 'text_spam_filter', 1):
        return False

    chat_id = chat.id
    user_id = user.id
    now = time.time()
    text_hash = hashlib.md5(msg.text.encode()).hexdigest()

    if chat_id not in TEXT_SPAM_TRACK:
        TEXT_SPAM_TRACK[chat_id] = {}
    if user_id not in TEXT_SPAM_TRACK[chat_id]:
        TEXT_SPAM_TRACK[chat_id][user_id] = []

    TEXT_SPAM_TRACK[chat_id][user_id].append((text_hash, now))
    TEXT_SPAM_TRACK[chat_id][user_id] = [
        (h, ts) for h, ts in TEXT_SPAM_TRACK[chat_id][user_id]
        if now - ts < config.TEXT_SPAM_WINDOW
    ]

    repeat_count = sum(1 for h, ts in TEXT_SPAM_TRACK[chat_id][user_id] if h == text_hash)
    if repeat_count >= config.TEXT_SPAM_MAX_COUNT:
        try:
            await msg.delete()
        except:
            pass
        await context.bot.send_message(
            chat.id,
            f"⚠️ {user.mention_html()} تكرار نفس الرسالة ممنوع."
        )
        return True

    return False


# ── حماية الأعضاء الجدد ──
async def check_new_user(update, context):
    """تقييد الأعضاء الجدد من إرسال وسائط"""
    msg = update.message
    chat = update.effective_chat
    user = update.effective_user

    if not msg or not chat or chat.type == 'private':
        return False
    if await is_user_admin(context.bot, chat.id, user.id):
        return False

    ensure_chat_settings(chat.id)
    if not get_cached_setting(chat.id, 'new_user_restrict', 1):
        return False

    row = db_execute(
        "SELECT joined_at, can_send FROM new_users WHERE user_id=? AND chat_id=?",
        (user.id, chat.id), fetchone=True
    )
    if not row:
        return False

    joined_at, can_send = row
    now = time.time()

    if can_send or (now - joined_at >= config.NEW_USER_RESTRICT_SECONDS):
        if not can_send:
            db_execute(
                "UPDATE new_users SET can_send=1, verified=1 WHERE user_id=? AND chat_id=?",
                (user.id, chat.id)
            )
        return False

    # التحقق من نوع الرسالة
    is_restricted = (
        msg.sticker or msg.animation or msg.photo or msg.video or
        msg.document or msg.voice or msg.audio or
        (msg.text and ("http" in msg.text or "t.me" in msg.text))
    )

    if is_restricted:
        try:
            await msg.delete()
        except:
            pass
        remaining = int(config.NEW_USER_RESTRICT_SECONDS - (now - joined_at))
        hours = remaining // 3600
        mins = (remaining % 3600) // 60
        await context.bot.send_message(
            chat.id,
            f"⏳ {user.mention_html()} عضو جديد. ممنوع الوسائط والروابط لمدة {hours} ساعة و {mins} دقيقة.",
            parse_mode='HTML'
        )
        return True

    return False


# ── فحص انضمام جماعي + CAPTCHA + ترحيب ──
async def check_join_flood(update, context):
    """معالجة انضمام الأعضاء الجدد"""
    msg = update.message
    chat = update.effective_chat

    if not msg or not msg.new_chat_members or not chat or chat.type == 'private':
        return False

    now = time.time()

    # تتبع الانضمامات
    if chat.id not in JOIN_TRACK:
        JOIN_TRACK[chat.id] = []
    JOIN_TRACK[chat.id].append(now)
    JOIN_TRACK[chat.id] = [ts for ts in JOIN_TRACK[chat.id] if now - ts < 60]
    is_flood = len(JOIN_TRACK[chat.id]) >= 10

    for member in msg.new_chat_members:
        # إذا انضم البوت نفسه
        if member.id == context.bot.id:
            ensure_chat_settings(chat.id)
            db_execute(
                "INSERT OR REPLACE INTO chat_list (chat_id, chat_title, added_at) VALUES (?, ?, ?)",
                (chat.id, chat.title or "", now)
            )
            continue

        # فحص القائمة السوداء العالمية
        row = db_execute(
            "SELECT reason FROM global_blacklist WHERE user_id=?",
            (member.id,), fetchone=True
        )
        if row:
            try:
                await context.bot.ban_chat_member(chat.id, member.id)
                await context.bot.send_message(
                    chat.id,
                    f"🚫 {member.mention_html()} محظور عالمياً.",
                    parse_mode='HTML'
                )
            except:
                pass
            continue

        # تسجيل العضو الجديد
        db_execute(
            "INSERT OR REPLACE INTO new_users (user_id, chat_id, joined_at, can_send, verified) VALUES (?, ?, ?, 0, 0)",
            (member.id, chat.id, now)
        )

        # CAPTCHA
        captcha_enabled = get_cached_setting(chat.id, 'captcha_enabled', 1)
        if captcha_enabled:
            q, ans = generate_captcha()
            CAPTCHA_STATE[member.id] = {
                "answer": ans,
                "attempts": 0,
                "chat_id": chat.id
            }
            from telegram import InlineKeyboardButton, InlineKeyboardMarkup
            keyboard = [
                [InlineKeyboardButton(str(ans), callback_data=f"cap_{ans}")],
                [InlineKeyboardButton(str(ans + random.randint(1, 5)), callback_data=f"cap_{ans + random.randint(1, 5)}")],
                [InlineKeyboardButton(str(max(1, ans - random.randint(1, 3))), callback_data=f"cap_{max(1, ans - random.randint(1, 3))}")]
            ]
            random.shuffle(keyboard)

            try:
                await context.bot.send_message(
                    chat.id,
                    f"👋 أهلاً {html.escape(member.first_name)}!\n"
                    f"للتحقق من أنك لست روبوت، اختر الإجابة الصحيحة:\n\n"
                    f"🧮 <b>{q} = ?</b>",
                    reply_markup=InlineKeyboardMarkup(keyboard),
                    parse_mode='HTML'
                )
            except Exception as e:
                logger.debug(f"Captcha send error: {e}")

        # رسالة ترحيب
        welcome = get_cached_setting(chat.id, 'welcome_msg', '')
        if welcome:
            try:
                w = welcome.replace("{name}", html.escape(member.first_name))
                w = w.replace("{username}", html.escape(member.username or ""))
                w = w.replace("{chat}", html.escape(chat.title or ""))
                member_count = await context.bot.get_chat_member_count(chat.id)
                w = w.replace("{count}", str(member_count))
                await context.bot.send_message(chat.id, w, parse_mode='HTML')
            except Exception as e:
                logger.debug(f"Welcome send error: {e}")

    if is_flood:
        try:
            await context.bot.send_message(chat.id, "🚨 انضمام جماعي! تم تشديد الإجراءات.")
        except:
            pass

    return False


# ── معالج CAPTCHA Callback ──
async def captcha_callback(update, context):
    """معالج إجابة CAPTCHA"""
    query = update.callback_query
    user = query.from_user
    data = query.data

    if user.id not in CAPTCHA_STATE:
        await query.answer("انتهت الجلسة.", show_alert=True)
        return

    correct = CAPTCHA_STATE[user.id]['answer']
    chat_id = CAPTCHA_STATE[user.id]['chat_id']

    if data == f"cap_{correct}":
        # إجابة صحيحة
        db_execute(
            "UPDATE new_users SET can_send=1, verified=1 WHERE user_id=? AND chat_id=?",
            (user.id, chat_id)
        )
        del CAPTCHA_STATE[user.id]
        try:
            await query.edit_message_text("✅ تم التحقق بنجاح! يمكنك الآن التحدث.")
        except:
            await query.answer("✅ تم التحقق!")
    else:
        CAPTCHA_STATE[user.id]['attempts'] += 1
        if CAPTCHA_STATE[user.id]['attempts'] >= config.CAPTCHA_MAX_ATTEMPTS:
            # فشل 3 مرات
            if await can_bot_restrict(context.bot, chat_id):
                try:
                    perms = ChatPermissions(can_send_messages=False)
                    await context.bot.restrict_chat_member(
                        chat_id, user.id, permissions=perms,
                        until_date=int(time.time() + config.CAPTCHA_FAIL_MUTE_SECONDS)
                    )
                except:
                    pass
            del CAPTCHA_STATE[user.id]
            try:
                await query.edit_message_text("❌ فشلت 3 مرات، تم كتمك 10 دقائق.")
            except:
                await query.answer("❌ فشلت 3 مرات!")
        else:
            await query.answer(f"❌ خطأ! محاولة {CAPTCHA_STATE[user.id]['attempts']}/3", show_alert=True)


# ── فحص CAPTCHA عبر النص ──
async def check_captcha_text(update, context):
    """التحقق من إجابة CAPTCHA عبر كتابة الرقم"""
    msg = update.message
    user = update.effective_user
    chat = update.effective_chat

    if not msg or not msg.text or not chat:
        return False
    if user.id not in CAPTCHA_STATE:
        return False

    captcha_data = CAPTCHA_STATE[user.id]
    if captcha_data.get("chat_id") != chat.id:
        return False

    if msg.text.strip().isdigit():
        if str(msg.text.strip()) == str(captcha_data["answer"]):
            db_execute(
                "UPDATE new_users SET can_send=1, verified=1 WHERE user_id=? AND chat_id=?",
                (user.id, chat.id)
            )
            del CAPTCHA_STATE[user.id]
            await msg.reply_text("✅ تم التحقق بنجاح! يمكنك الآن التحدث.")
            try:
                await msg.delete()
            except:
                pass
            return True
        else:
            CAPTCHA_STATE[user.id]["attempts"] += 1
            if CAPTCHA_STATE[user.id]["attempts"] >= config.CAPTCHA_MAX_ATTEMPTS:
                del CAPTCHA_STATE[user.id]
                if await can_bot_restrict(context.bot, chat.id):
                    try:
                        perms = ChatPermissions(can_send_messages=False)
                        await context.bot.restrict_chat_member(
                            chat.id, user.id, permissions=perms,
                            until_date=int(time.time() + config.CAPTCHA_FAIL_MUTE_SECONDS)
                        )
                        await msg.reply_text("❌ فشلت 3 مرات، تم كتمك 10 دقائق.")
                    except:
                        pass
                try:
                    await msg.delete()
                except:
                    pass
                return True
            else:
                await msg.reply_text(
                    f"❌ إجابة خاطئة! حاول مرة أخرى (محاولة {CAPTCHA_STATE[user.id]['attempts']}/3)"
                )
                try:
                    await msg.delete()
                except:
                    pass
                return True

    return False
