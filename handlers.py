#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════════════════════════════════
  📋 معالجات الأوامر – بوت فلوحي v7.0
  • أوامر الإدارة (warn, mute, ban, kick, pin, ...)
  • أوامر القفل والفتح
  • أوامر المعلومات
  • أوامر المطور
  • معالجات الأزرار التفاعلية
═══════════════════════════════════════════════════════════════════════════════════
"""

import html
import time
import logging
import asyncio

from telegram import (
    Update, ChatMember, ChatPermissions,
    InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
)
from telegram.ext import ContextTypes
from telegram.error import BadRequest, Forbidden
from telegram.constants import ChatType

import config
from database import db_execute, get_cached_setting, set_cached_setting, ensure_chat_settings, log_message
from utils import (
    is_user_admin, is_group_owner, can_bot_restrict, get_target_user,
    format_duration, get_iraqi_greeting, clean_text, contains_swear,
    IraqiNLP, generate_captcha, HEALTH_ERRORS
)
from protection import (
    check_content_locks, check_swearing, check_spam,
    check_text_spam, check_new_user, check_captcha_text,
    captcha_callback, LOCK_TYPES, LOCK_MAP
)
from ai_engine import smart_reply, user_models, save_ai_history, get_ai_history, cooldowns

logger = logging.getLogger("Flo7iHandlers")


# ── الديكوريتورات ──
def admin_only(func):
    """ديكوريتور للأوامر الإدارية"""
    from functools import wraps
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user = update.effective_user
        chat = update.effective_chat

        if not user or not chat:
            return

        # في الخاص - مسموح فقط للمطور
        if chat.type == ChatType.PRIVATE:
            if user.id == config.OWNER_ID:
                return await func(update, context, *args, **kwargs)
            else:
                if update.message:
                    await update.message.reply_text("🚫 هذا الأمر للمشرفين فقط!")
                return

        # التحقق أن البوت مشرف
        try:
            bot_member = await chat.get_member(context.bot.id)
            if bot_member.status not in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
                if update.message:
                    await update.message.reply_text(
                        "❌ <b>أنا لست مشرفا في هذه المجموعة!</b>\n"
                        "ارفعني مشرفا مع صلاحية تقييد الأعضاء لتفعيل الأوامر الإدارية.",
                        parse_mode='HTML'
                    )
                return
        except Exception as e:
            logger.warning(f"Bot admin check failed: {e}")
            if update.message:
                await update.message.reply_text("❌ تعذر التحقق من صلاحيات البوت.")
            return

        # التحقق من المستخدم
        try:
            member = await chat.get_member(user.id)
            if member.status in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
                return await func(update, context, *args, **kwargs)
            else:
                if update.message:
                    await update.message.reply_text(
                        "❌ <b>هذا الأمر للمشرفين فقط!</b>\n"
                        "يجب أن تكون مشرفا أو مالك المجموعة.",
                        parse_mode='HTML'
                    )
        except Exception as e:
            logger.warning(f"User admin check failed: {e}")
            if update.message:
                await update.message.reply_text("❌ تعذر التحقق من صلاحياتك.")
    return wrapper


def owner_only(func):
    """ديكوريتور لأوامر المطور فقط"""
    from functools import wraps
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user = update.effective_user
        if not user or user.id != config.OWNER_ID:
            if update.message:
                await update.message.reply_text("🚫 <b>هذا الأمر للمطور فقط!</b>", parse_mode='HTML')
            return
        return await func(update, context, *args, **kwargs)
    return wrapper


# ── معالج الأخطاء ──
async def handle_error(update, error, action_name=""):
    """معالج أخطاء مركزي"""
    logger.error(f"Error in {action_name}: {error}", exc_info=True)
    if update and update.effective_message:
        try:
            await update.effective_message.reply_text("❌ حدث خطأ داخلي، تم إبلاغ المطورين.")
        except:
            pass


# ═══════════════════════════════════════════════════════════
#                    أوامر الإدارة
# ═══════════════════════════════════════════════════════════

@admin_only
async def warn_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تحذير عضو"""
    chat = update.effective_chat
    user = update.effective_user
    target = await get_target_user(update, context)

    if not target:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/warn</code> بالرد أو @يوزر أو الآي دي",
            parse_mode='HTML'
        )
    if target.id == user.id:
        return await update.message.reply_text("🚫 ما تقدر تحذر نفسك!")
    if target.id == context.bot.id:
        return await update.message.reply_text("🚫 ما تقدر تحذرني أنا!")
    if await is_group_owner(context.bot, chat.id, target.id):
        return await update.message.reply_text("🚫 لا يمكن تحذير مالك المجموعة!")

    db_execute(
        "INSERT INTO warnings (user_id, chat_id, count) VALUES (?, ?, 1) "
        "ON CONFLICT(user_id, chat_id) DO UPDATE SET count = count + 1",
        (target.id, chat.id)
    )
    row = db_execute(
        "SELECT count FROM warnings WHERE user_id=? AND chat_id=?",
        (target.id, chat.id), fetchone=True
    )
    new_warns = row[0] if row else 1

    if new_warns >= 3:
        if not await can_bot_restrict(context.bot, chat.id):
            return await update.message.reply_text("❌ البوت لا يملك صلاحية تقييد الأعضاء!")
        try:
            perms = ChatPermissions(can_send_messages=False)
            await context.bot.restrict_chat_member(
                chat.id, target.id, permissions=perms,
                until_date=int(time.time() + config.MUTE_AFTER_3_WARNS_SECONDS)
            )
            db_execute("DELETE FROM warnings WHERE user_id=? AND chat_id=?", (target.id, chat.id))
            db_execute("DELETE FROM mutes WHERE user_id=? AND chat_id=?", (target.id, chat.id))
            db_execute(
                "INSERT INTO mutes (user_id, chat_id, until_date, muted_by) VALUES (?, ?, ?, ?)",
                (target.id, chat.id, time.time() + config.MUTE_AFTER_3_WARNS_SECONDS, user.id)
            )
            text = (
                f"🔇 <b>كتم تلقائي!</b>\n{'─' * 25}\n"
                f"👤 المستخدم: {html.escape(target.first_name)}\n"
                f"⚠️ السبب: 3 تحذيرات\n"
                f"⏰ المدة: ساعة\n"
                f"👮 من قبل: {html.escape(user.first_name)}"
            )
            await update.message.reply_text(text, parse_mode='HTML')
        except Exception as e:
            await handle_error(update, e, "warn auto-mute")
    else:
        warn_bar = "🔴" * new_warns + "⚪" * (3 - new_warns)
        text = (
            f"⚠️ <b>تحذير {new_warns}/3</b>\n{'─' * 25}\n"
            f"👤 المستخدم: {html.escape(target.first_name)}\n"
            f"📊 {warn_bar}\n"
            f"💡 باقي {3 - new_warns} تحذيرات ويكتم تلقائياً!"
        )
        await update.message.reply_text(text, parse_mode='HTML')

    try:
        await update.message.delete()
    except:
        pass


@admin_only
async def unwarn_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إلغاء تحذير"""
    target = await get_target_user(update, context)
    if not target:
        return await update.message.reply_text(
            "⚠️ استخدم: <code>/unwarn</code> بالرد أو @يوزر أو الآي دي",
            parse_mode='HTML'
        )

    row = db_execute(
        "SELECT count FROM warnings WHERE user_id=? AND chat_id=?",
        (target.id, update.effective_chat.id), fetchone=True
    )
    if not row or row[0] == 0:
        return await update.message.reply_text("✅ ما عدده تحذيرات من الأساس!")

    new_count = max(0, row[0] - 1)
    if new_count == 0:
        db_execute("DELETE FROM warnings WHERE user_id=? AND chat_id=?", (target.id, update.effective_chat.id))
    else:
        db_execute(
            "UPDATE warnings SET count=? WHERE user_id=? AND chat_id=?",
            (new_count, target.id, update.effective_chat.id)
        )

    warn_bar = "🔴" * new_count + "⚪" * (3 - new_count)
    text = (
        f"✅ تم إلغاء تحذير\n{'─' * 25}\n"
        f"👤 {html.escape(target.first_name)}\n"
        f"📊 {warn_bar} ({new_count}/3)"
    )
    await update.message.reply_text(text, parse_mode='HTML')
    try:
        await update.message.delete()
    except:
        pass


@admin_only
async def warns_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض التحذيرات"""
    target = await get_target_user(update, context) or update.effective_user
    row = db_execute(
        "SELECT count FROM warnings WHERE user_id=? AND chat_id=?",
        (target.id, update.effective_chat.id), fetchone=True
    )
    count = row[0] if row else 0
    warn_bar = "🔴" * count + "⚪" * (3 - count)
    text = (
        f"⚠️ <b>تحذيرات {html.escape(target.first_name)}</b>\n{'─' * 25}\n"
        f"{warn_bar}\nالعدد: ({count}/3)"
    )
    await update.message.reply_text(text, parse_mode='HTML')


@admin_only
async def mute_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """كتم عضو"""
    chat = update.effective_chat
    user = update.effective_user
    target = await get_target_user(update, context)

    if not target:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/mute 30</code> (بالرد أو يوزر)",
            parse_mode='HTML'
        )
    if target.id == context.bot.id:
        return await update.message.reply_text("🚫 ما تقدر تكتمني!")
    if await is_group_owner(context.bot, chat.id, target.id):
        return await update.message.reply_text("🚫 لا يمكن كتم مالك المجموعة!")
    if not await can_bot_restrict(context.bot, chat.id):
        return await update.message.reply_text("❌ البوت لا يملك صلاحية تقييد الأعضاء!")

    duration_minutes = 60
    if context.args:
        for arg in context.args:
            if arg.isdigit():
                duration_minutes = int(arg)
                break

    until_ts = time.time() + (duration_minutes * 60)
    try:
        perms = ChatPermissions(can_send_messages=False)
        await context.bot.restrict_chat_member(
            chat.id, target.id, permissions=perms, until_date=int(until_ts)
        )
        db_execute("DELETE FROM mutes WHERE user_id=? AND chat_id=?", (target.id, chat.id))
        db_execute(
            "INSERT INTO mutes (user_id, chat_id, until_date, muted_by) VALUES (?, ?, ?, ?)",
            (target.id, chat.id, until_ts, user.id)
        )
        db_execute(
            "INSERT INTO timed_mutes (user_id, chat_id, muted_by, duration_minutes, muted_at) VALUES (?, ?, ?, ?, ?)",
            (target.id, chat.id, user.id, duration_minutes, time.time())
        )
        text = (
            f"🔇 <b>تم الكتم!</b>\n{'─' * 25}\n"
            f"👤 المستخدم: {html.escape(target.first_name)}\n"
            f"⏰ المدة: {format_duration(duration_minutes)}\n"
            f"👮 من قبل: {html.escape(user.first_name)}"
        )
        await update.message.reply_text(text, parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "mute")

    try:
        await update.message.delete()
    except:
        pass


@admin_only
async def unmute_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إلغاء كتم عضو"""
    target = await get_target_user(update, context)
    if not target:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/unmute</code> بالرد أو @يوزر",
            parse_mode='HTML'
        )

    if not await can_bot_restrict(context.bot, update.effective_chat.id):
        return await update.message.reply_text("❌ البوت لا يملك صلاحية تقييد الأعضاء!")

    try:
        perms = ChatPermissions(
            can_send_messages=True,
            can_send_polls=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True,
            can_send_audios=True,
            can_send_documents=True,
            can_send_photos=True,
            can_send_videos=True,
            can_send_video_notes=True,
            can_send_voice_notes=True
        )
        await context.bot.restrict_chat_member(
            update.effective_chat.id, target.id, permissions=perms
        )
        db_execute(
            "DELETE FROM mutes WHERE user_id=? AND chat_id=?",
            (target.id, update.effective_chat.id)
        )
        text = f"🔊 <b>تم إلغاء الكتم!</b>\n{'─' * 25}\n👤 {html.escape(target.first_name)} ✅"
        await update.message.reply_text(text, parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "unmute")

    try:
        await update.message.delete()
    except:
        pass


@admin_only
async def ban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حظر عضو"""
    chat = update.effective_chat
    user = update.effective_user
    target = await get_target_user(update, context)

    if not target:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/ban</code> بالرد أو @يوزر",
            parse_mode='HTML'
        )
    if target.id == context.bot.id:
        return await update.message.reply_text("🚫 ما تقدر تحظرني!")
    if await is_group_owner(context.bot, chat.id, target.id):
        return await update.message.reply_text("🚫 لا يمكن حظر مالك المجموعة!")

    reason = " ".join(context.args[1:]) if len(context.args) > 1 else "مخالفة القوانين"

    try:
        await context.bot.ban_chat_member(chat.id, target.id)
        db_execute("DELETE FROM warnings WHERE user_id=? AND chat_id=?", (target.id, chat.id))
        db_execute("DELETE FROM mutes WHERE user_id=? AND chat_id=?", (target.id, chat.id))
        db_execute(
            "INSERT OR REPLACE INTO bans (user_id, chat_id, banned_by, reason) VALUES (?, ?, ?, ?)",
            (target.id, chat.id, user.id, reason)
        )
        text = (
            f"🚫 <b>تم الحظر!</b>\n{'─' * 25}\n"
            f"👤 المستخدم: {html.escape(target.first_name)}\n"
            f"📝 السبب: {html.escape(reason)}\n"
            f"👮 من قبل: {html.escape(user.first_name)}"
        )
        await update.message.reply_text(text, parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "ban")

    try:
        await update.message.delete()
    except:
        pass


@admin_only
async def unban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إلغاء حظر عضو"""
    chat = update.effective_chat
    target_id = None
    target_name = None

    if update.message.reply_to_message and update.message.reply_to_message.from_user:
        target_id = update.message.reply_to_message.from_user.id
        target_name = html.escape(update.message.reply_to_message.from_user.first_name)
    elif context.args:
        arg = context.args[0]
        if arg.isdigit():
            target_id = int(arg)
        elif arg.startswith('@'):
            username = arg[1:]
            bans = db_execute("SELECT user_id FROM bans WHERE chat_id=?", (chat.id,), fetch=True)
            for b in bans:
                try:
                    member = await context.bot.get_chat_member(chat.id, b[0])
                    if member.user.username and member.user.username.lower() == username.lower():
                        target_id = b[0]
                        target_name = html.escape(member.user.first_name)
                        break
                except:
                    continue

    if not target_id:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/unban 123456789</code> أو @username أو بالرد",
            parse_mode='HTML'
        )

    try:
        await context.bot.unban_chat_member(chat.id, target_id)
        db_execute("DELETE FROM bans WHERE user_id=? AND chat_id=?", (target_id, chat.id))
        display = target_name or f"<code>{target_id}</code>"
        await update.message.reply_text(f"✅ تم إلغاء الحظر عن {display}", parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "unban")

    try:
        await update.message.delete()
    except:
        pass


@admin_only
async def kick_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """طرد عضو"""
    chat = update.effective_chat
    target = await get_target_user(update, context)

    if not target:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/kick</code> بالرد أو @يوزر",
            parse_mode='HTML'
        )
    if target.id == context.bot.id:
        return await update.message.reply_text("🚫 ما تقدر تطردني!")
    if await is_group_owner(context.bot, chat.id, target.id):
        return await update.message.reply_text("🚫 لا يمكن طرد مالك المجموعة!")

    try:
        await context.bot.ban_chat_member(chat.id, target.id)
        await asyncio.sleep(0.5)
        await context.bot.unban_chat_member(chat.id, target.id)
        text = (
            f"👢 <b>تم الطرد!</b>\n{'─' * 25}\n"
            f"👤 المستخدم: {html.escape(target.first_name)}\n"
            f"💡 يقدر يرجع يدخل بالرابط."
        )
        await update.message.reply_text(text, parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "kick")

    try:
        await update.message.delete()
    except:
        pass


@admin_only
async def pin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تثبيت رسالة"""
    msg = update.message
    if not msg.reply_to_message:
        return await update.message.reply_text("⚠️ الاستخدام: <code>/pin</code> بالرد على رسالة", parse_mode='HTML')
    try:
        await context.bot.pin_chat_message(msg.chat.id, msg.reply_to_message.message_id)
        await update.message.reply_text("📌 <b>تم التثبيت!</b>", parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "pin")


@admin_only
async def unpin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إلغاء تثبيت"""
    try:
        await context.bot.unpin_chat_message(update.effective_chat.id)
        await update.message.reply_text("📌 <b>تم إلغاء التثبيت!</b>", parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "unpin")


@admin_only
async def unpinall_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إلغاء كل التثبيتات"""
    try:
        await context.bot.unpin_all_chat_messages(update.effective_chat.id)
        await update.message.reply_text("📌 <b>تم إلغاء تثبيت كل الرسائل!</b>", parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "unpinall")


@admin_only
async def slowmode_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تعيين الوضع البطيء"""
    chat = update.effective_chat
    if not context.args:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/slowmode 10</code> (ثواني) أو <code>/slowmode 0</code> لإلغاء",
            parse_mode='HTML'
        )
    try:
        seconds = int(context.args[0])
        seconds = max(0, min(seconds, 86400))
        await context.bot.set_chat_slow_mode_delay(chat.id, seconds)
        if seconds == 0:
            text = "✅ تم إلغاء الوضع البطيء!"
        else:
            text = f"🐢 تم تعيين الوضع البطيء: كل {seconds} ثانية."
        await update.message.reply_text(text, parse_mode='HTML')
    except ValueError:
        await update.message.reply_text("⚠️ أدخل رقماً صحيحاً.")
    except Exception as e:
        await handle_error(update, e, "slowmode")


# ═══════════════════════════════════════════════════════════
#               أوامر حذف الرسائل
# ═══════════════════════════════════════════════════════════

@admin_only
async def clean_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حذف رسائل مستخدم"""
    chat = update.effective_chat
    target = await get_target_user(update, context)

    if not target:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/clean @user</code> أو بالرد",
            parse_mode='HTML'
        )

    status = await update.message.reply_text(f"🧹 جاري حذف رسائل {html.escape(target.first_name)}...")
    deleted = 0

    try:
        rows = db_execute(
            "SELECT message_id FROM message_log WHERE chat_id=? AND user_id=? ORDER BY timestamp DESC LIMIT 100",
            (chat.id, target.id), fetch=True
        )
        for row in rows:
            try:
                await context.bot.delete_message(chat.id, row[0])
                deleted += 1
                await asyncio.sleep(0.1)
            except:
                pass

        await status.edit_text(f"✅ تم حذف {deleted} رسالة لـ {html.escape(target.first_name)}")
    except Exception as e:
        await handle_error(update, e, "clean")


@admin_only
async def purge_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حذف الرسائل بين رسالتين"""
    msg = update.message
    if not msg.reply_to_message:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/purge</code> بالرد على أول رسالة",
            parse_mode='HTML'
        )

    chat_id = chat.id if (chat := update.effective_chat) else None
    if not chat_id:
        return

    start_id = msg.reply_to_message.message_id
    end_id = msg.message_id
    deleted = 0

    status = await update.message.reply_text("🧹 جاري الحذف...")

    for msg_id in range(start_id, end_id + 1):
        try:
            await context.bot.delete_message(chat_id, msg_id)
            deleted += 1
            await asyncio.sleep(0.05)
        except:
            pass

    try:
        await status.edit_text(f"✅ تم حذف {deleted} رسالة")
    except:
        pass


# ═══════════════════════════════════════════════════════════
#               أوامر القفل والفتح
# ═══════════════════════════════════════════════════════════

@admin_only
async def lock_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """غلق نوع محتوى"""
    chat_id = update.effective_chat.id
    if not context.args:
        types_list = " | ".join(LOCK_TYPES.keys())
        return await update.message.reply_text(
            f"⚠️ الاستخدام: <code>/lock [النوع]</code>\nالأنواع: <code>{types_list}</code>",
            parse_mode='HTML'
        )

    lock_type = context.args[0].lower()
    lock_type = LOCK_MAP.get(lock_type, lock_type)

    if lock_type not in LOCK_TYPES:
        types_list = " | ".join(LOCK_TYPES.keys())
        return await update.message.reply_text(
            f"⚠️ الأنواع المتاحة: <code>{types_list}</code>",
            parse_mode='HTML'
        )

    col_name = f"{lock_type}_lock"
    db_execute(
        f"UPDATE chat_settings SET {col_name} = 1 WHERE chat_id = ?",
        (chat_id,)
    )
    # إذا لم يوجد صف، نقوم بالإدراج
    if True:  # دائما نتأكد من الإدراج
        db_execute(
            f"INSERT OR IGNORE INTO chat_settings (chat_id, {col_name}) VALUES (?, 1)",
            (chat_id,)
        )

    set_cached_setting(chat_id, lock_type, 1)
    await update.message.reply_text(
        f"🔒 تم غلق <b>{LOCK_TYPES[lock_type]['name']}</b>!",
        parse_mode='HTML'
    )


@admin_only
async def unlock_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """فتح نوع محتوى"""
    chat_id = update.effective_chat.id
    if not context.args:
        types_list = " | ".join(LOCK_TYPES.keys())
        return await update.message.reply_text(
            f"⚠️ الاستخدام: <code>/unlock [النوع]</code>\nالأنواع: <code>{types_list}</code>",
            parse_mode='HTML'
        )

    lock_type = context.args[0].lower()
    lock_type = LOCK_MAP.get(lock_type, lock_type)

    if lock_type not in LOCK_TYPES:
        types_list = " | ".join(LOCK_TYPES.keys())
        return await update.message.reply_text(
            f"⚠️ الأنواع المتاحة: <code>{types_list}</code>",
            parse_mode='HTML'
        )

    col_name = f"{lock_type}_lock"
    db_execute(
        f"UPDATE chat_settings SET {col_name} = 0 WHERE chat_id = ?",
        (chat_id,)
    )
    db_execute(
        f"INSERT OR IGNORE INTO chat_settings (chat_id, {col_name}) VALUES (?, 0)",
        (chat_id,)
    )

    set_cached_setting(chat_id, lock_type, 0)
    await update.message.reply_text(
        f"🔓 تم فتح <b>{LOCK_TYPES[lock_type]['name']}</b>!",
        parse_mode='HTML'
    )


# ═══════════════════════════════════════════════════════════
#               أوامر الترحيب والقوانين
# ═══════════════════════════════════════════════════════════

@admin_only
async def setwelcome_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تعيين رسالة ترحيب"""
    chat_id = update.effective_chat.id
    if not context.args and not update.message.reply_to_message:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/setwelcome</code> أهلا بك {name}\n"
            "المتغيرات: <code>{name}, {username}, {chat}, {count}</code>",
            parse_mode='HTML'
        )

    if update.message.reply_to_message:
        welcome_text = update.message.reply_to_message.text or ""
    else:
        welcome_text = " ".join(context.args)

    db_execute(
        "UPDATE chat_settings SET welcome_msg = ? WHERE chat_id = ?",
        (welcome_text, chat_id)
    )
    db_execute(
        "INSERT OR IGNORE INTO chat_settings (chat_id, welcome_msg) VALUES (?, ?)",
        (chat_id, welcome_text)
    )
    await update.message.reply_text("✅ تم حفظ رسالة الترحيب!")


@admin_only
async def setrules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """تعيين قوانين المجموعة"""
    chat_id = update.effective_chat.id
    if not context.args and not update.message.reply_to_message:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/setrules</code> النص أو بالرد على رسالة",
            parse_mode='HTML'
        )

    if update.message.reply_to_message:
        rules_text = update.message.reply_to_message.text or ""
    else:
        rules_text = " ".join(context.args).replace('\\n', '\n')

    db_execute(
        "UPDATE chat_settings SET rules = ? WHERE chat_id = ?",
        (rules_text, chat_id)
    )
    db_execute(
        "INSERT OR IGNORE INTO chat_settings (chat_id, rules) VALUES (?, ?)",
        (chat_id, rules_text)
    )
    await update.message.reply_text("✅ تم حفظ قوانين المجموعة!")


async def rules_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض قوانين المجموعة"""
    chat_id = update.effective_chat.id
    rules = get_cached_setting(chat_id, 'rules', '')
    if rules:
        await update.message.reply_text(
            f"📜 <b>قوانين المجموعة:</b>\n{html.escape(rules)}",
            parse_mode='HTML'
        )
    else:
        await update.message.reply_text("📜 لا توجد قوانين محددة. استخدم <code>/setrules</code>", parse_mode='HTML')


# ═══════════════════════════════════════════════════════════
#               أوامر إضافية
# ═══════════════════════════════════════════════════════════

@admin_only
async def openuser_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """السماح لعضو جديد بالإرسال"""
    target = await get_target_user(update, context)
    if not target:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/openuser</code> بالرد أو @يوزر",
            parse_mode='HTML'
        )

    db_execute(
        "UPDATE new_users SET can_send=1, verified=1 WHERE user_id=? AND chat_id=?",
        (target.id, update.effective_chat.id)
    )
    await update.message.reply_text(
        f"✅ {html.escape(target.first_name)} يمكنه الآن الإرسال.",
        parse_mode='HTML'
    )


@admin_only
async def admins_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض قائمة المشرفين"""
    try:
        admins = await context.bot.get_chat_administrators(update.effective_chat.id)
        text = f"👮 <b>المشرفون ({len(admins)}):</b>\n{'─' * 25}\n"
        for admin in admins:
            status = "👑" if admin.status == ChatMember.OWNER else "🛡️"
            name = html.escape(admin.user.first_name)
            username = f" @{html.escape(admin.user.username)}" if admin.user.username else ""
            text += f"{status} {name}{username}\n"
        await update.message.reply_text(text, parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "admins")


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إحصائيات المجموعة"""
    chat = update.effective_chat
    try:
        count = await context.bot.get_chat_member_count(chat.id)
        # عدد الرسائل
        total_msgs = db_execute(
            "SELECT SUM(message_count) FROM user_stats WHERE chat_id=?",
            (chat.id,), fetchone=True
        )
        total_msgs = total_msgs[0] or 0

        text = (
            f"📊 <b>إحصائيات المجموعة</b>\n{'─' * 25}\n"
            f"👥 الأعضاء: {count}\n"
            f"💬 إجمالي الرسائل: {total_msgs}\n"
        )
        await update.message.reply_text(text, parse_mode='HTML')
    except Exception as e:
        await handle_error(update, e, "stats")


async def info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معلومات المستخدم"""
    chat = update.effective_chat
    target = await get_target_user(update, context) or update.effective_user

    warns = db_execute(
        "SELECT count FROM warnings WHERE user_id=? AND chat_id=?",
        (target.id, chat.id), fetchone=True
    )
    mute = db_execute(
        "SELECT until_date FROM mutes WHERE user_id=? AND chat_id=?",
        (target.id, chat.id), fetchone=True
    )
    ban = db_execute(
        "SELECT reason FROM bans WHERE user_id=? AND chat_id=?",
        (target.id, chat.id), fetchone=True
    )
    stats = db_execute(
        "SELECT message_count FROM user_stats WHERE user_id=? AND chat_id=?",
        (target.id, chat.id), fetchone=True
    )

    w_count = warns[0] if warns else 0
    msg_count = stats[0] if stats else 0
    status = "✅ نشط"
    if mute and mute[0] > time.time():
        rem = int(mute[0] - time.time())
        status = f"🔇 مكتوم ({rem // 60}د)"
    if ban:
        status = "🚫 محظور"

    text = f"📋 <b>معلومات المستخدم</b>\n🆔 {target.id}\n👤 {html.escape(target.first_name)}"
    if target.username:
        text += f"\n📎 @{html.escape(target.username)}"
    text += f"\n⚠️ التحذيرات: {w_count}/3\n💬 الرسائل: {msg_count}\nالحالة: {status}"
    if ban:
        text += f"\n📝 سبب الحظر: {html.escape(ban[0])}"
    await update.message.reply_text(text, parse_mode='HTML')


async def report_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """الإبلاغ عن مخالفة"""
    chat = update.effective_chat
    user = update.effective_user

    if not update.message.reply_to_message:
        return await update.message.reply_text(
            "⚠️ الاستخدام: <code>/report</code> بالرد على رسالة المخالف",
            parse_mode='HTML'
        )

    reported = update.message.reply_to_message.from_user
    reason = " ".join(context.args) if context.args else "مخالفة"

    try:
        admins = await context.bot.get_chat_administrators(chat.id)
        admin_mentions = " ".join([f"@{a.user.username}" for a in admins if a.user.username])
        if admin_mentions:
            await update.message.reply_text(
                f"🚨 <b>بلاغ جديد!</b>\n"
                f"من: {user.mention_html()}\n"
                f"على: {reported.mention_html()}\n"
                f"السبب: {html.escape(reason)}\n"
                f"👮 {admin_mentions}",
                parse_mode='HTML'
            )
        else:
            await update.message.reply_text("✅ تم إرسال البلاغ.")
    except Exception as e:
        await handle_error(update, e, "report")


async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض إعدادات المجموعة"""
    chat_id = update.effective_chat.id
    ensure_chat_settings(chat_id)

    keys = ['stickers', 'gifs', 'forwards', 'photos', 'links', 'videos', 'voice', 'documents']
    labels = {
        'stickers': 'الملصقات', 'gifs': 'الصور المتحركة',
        'photos': 'الصور', 'links': 'الروابط',
        'videos': 'الفيديو', 'voice': 'الرسائل الصوتية',
        'documents': 'الملفات', 'forwards': 'التوجيه'
    }
    other_keys = ['swear_filter', 'new_user_restrict', 'text_spam_filter', 'captcha_enabled']
    other_labels = {
        'swear_filter': 'فلتر الشتائم',
        'new_user_restrict': 'حماية الأعضاء الجدد',
        'text_spam_filter': 'مضاد السبام النصي',
        'captcha_enabled': 'CAPTCHA'
    }

    text = "⚙️ <b>إعدادات المجموعة</b>\n" + "─" * 25 + "\n\n<b>🔒 القفل:</b>\n"
    for k in keys:
        val = get_cached_setting(chat_id, k, 0)
        icon = "🔒" if val else "🔓"
        text += f"{icon} {labels[k]}\n"

    text += "\n<b>🛡️ الحماية:</b>\n"
    for k in other_keys:
        val = get_cached_setting(chat_id, k, 1)
        icon = "✅" if val else "❌"
        text += f"{icon} {other_labels[k]}\n"

    await update.message.reply_text(text, parse_mode='HTML')


# ═══════════════════════════════════════════════════════════
#               أوامر المطور
# ═══════════════════════════════════════════════════════════

@owner_only
async def broadcast_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إذاعة للمجموعات"""
    if not context.args and not update.message.reply_to_message:
        return await update.message.reply_text("⚠️ <code>/broadcast</code> رسالتك", parse_mode='HTML')

    if update.message.reply_to_message:
        msg_text = update.message.reply_to_message.text or ""
    else:
        msg_text = " ".join(context.args)

    chats = db_execute("SELECT chat_id FROM chat_list", fetch=True)
    if not chats:
        return await update.message.reply_text("لا توجد مجموعات مسجلة!")

    status = await update.message.reply_text("📢 جاري الإذاعة...")
    sent = 0
    failed = 0
    for (cid,) in chats:
        try:
            await context.bot.send_message(
                cid,
                f"📢 <b>إذاعة من المطور:</b>\n{html.escape(msg_text)}",
                parse_mode='HTML'
            )
            sent += 1
            await asyncio.sleep(0.1)
        except:
            failed += 1

    await status.edit_text(f"✅ تم الإذاعة!\n{'─' * 25}\n📤 نجح: {sent}\n❌ فشل: {failed}")


@owner_only
async def gban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """حظر عالمي"""
    target = await get_target_user(update, context)
    if not target:
        return await update.message.reply_text("⚠️ <code>/gban</code> بالرد أو يوزر", parse_mode='HTML')

    reason = " ".join(context.args[1:]) if len(context.args) > 1 else "حظر عالمي"
    db_execute(
        "INSERT OR REPLACE INTO global_blacklist (user_id, reason, added_by, added_at) VALUES (?, ?, ?, ?)",
        (target.id, reason, config.OWNER_ID, time.time())
    )

    status = await update.message.reply_text("🌍 جاري الحظر العالمي...")
    chats = db_execute("SELECT chat_id FROM chat_list", fetch=True)
    banned = 0
    for (cid,) in chats:
        try:
            await context.bot.ban_chat_member(cid, target.id)
            banned += 1
        except:
            pass

    text = (
        f"🌍 <b>حظر عالمي!</b>\n"
        f"{'─' * 25}\n"
        f"👤 المستخدم: {target.mention_html()}\n"
        f"📝 السبب: {html.escape(reason)}\n"
        f"📊 تم من {banned} مجموعة"
    )
    await status.edit_text(text, parse_mode='HTML')


@owner_only
async def ungban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إلغاء حظر عالمي"""
    if not context.args or not context.args[0].isdigit():
        return await update.message.reply_text("⚠️ <code>/ungban 123456789</code>", parse_mode='HTML')

    target_id = int(context.args[0])
    db_execute("DELETE FROM global_blacklist WHERE user_id=?", (target_id,))

    status = await update.message.reply_text("🌍 جاري إلغاء الحظر العالمي...")
    chats = db_execute("SELECT chat_id FROM chat_list", fetch=True)
    unbanned = 0
    for (cid,) in chats:
        try:
            await context.bot.unban_chat_member(cid, target_id)
            unbanned += 1
        except:
            pass

    await status.edit_text(
        f"✅ تم إلغاء الحظر العالمي عن <code>{target_id}</code>\n📊 من {unbanned} مجموعة",
        parse_mode='HTML'
    )


@owner_only
async def chats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """قائمة المجموعات"""
    chats = db_execute(
        "SELECT chat_id, chat_title, member_count FROM chat_list",
        fetch=True
    )
    if not chats:
        return await update.message.reply_text("لا توجد مجموعات")

    text = f"📋 <b>المجموعات ({len(chats)}):</b>\n{'─' * 25}\n"
    for cid, title, count in chats:
        text += f"• {html.escape(title or 'بدون اسم')} ({count} عضو)\n  🆔 <code>{cid}</code>\n"

    await update.message.reply_text(text, parse_mode='HTML')


@owner_only
async def backup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """نسخة احتياطية لقاعدة البيانات"""
    try:
        with open(config.DB_PATH, 'rb') as f:
            from datetime import datetime
            await context.bot.send_document(
                update.effective_chat.id,
                f,
                filename=f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db",
                caption="📦 نسخة احتياطية من قاعدة البيانات"
            )
    except Exception as e:
        await update.message.reply_text(f"❌ خطأ: {e}")


# ═══════════════════════════════════════════════════════════
#               أوامر عامة
# ═══════════════════════════════════════════════════════════

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """أمر البدء"""
    user = update.effective_user
    chat = update.effective_chat

    if chat.type != ChatType.PRIVATE:
        db_execute(
            "INSERT OR REPLACE INTO chat_list (chat_id, chat_title, added_at) VALUES (?, ?, ?)",
            (chat.id, chat.title or "", time.time())
        )
        await update.message.reply_text(
            f"👋 أهلاً {html.escape(user.first_name)}!\n🤖 بوت فلوحي يعمل هنا!\n📌 استخدم <code>/help</code>",
            parse_mode='HTML'
        )
        return

    keyboard = [
        [InlineKeyboardButton("📚 عرض الأوامر", callback_data="help_menu"),
         InlineKeyboardButton("👨‍💻 المطور", url=f"https://t.me/{config.OWNER_USERNAME}")],
        [InlineKeyboardButton("➕ أضفني لمجموعتك", url=f"https://t.me/{context.bot.username}?startgroup=true")],
        [InlineKeyboardButton("🤖 تغيير نموذج الذكاء الاصطناعي", callback_data="model_menu")]
    ]

    text = (
        f"👋 <b>أهلاً وسهلاً يا {html.escape(user.first_name)}!</b>\n\n"
        f"🤖 <b>بوت فلوحي – النسخة الاحترافية v7.0</b>\n"
        f"{'─' * 30}\n"
        f"⚡️ <b>مميزات البوت:</b>\n"
        f"• 🛡️ حماية متقدمة من السبام والمخالفين\n"
        f"• 🤖 ذكاء اصطناعي (Gemma + GPT-4)\n"
        f"• 📊 إحصائيات وإدارة احترافية\n"
        f"• 🔒 نظام قفل المحتوى الذكي\n\n"
        f"👨‍💻 <b>المطور:</b> <a href='https://t.me/{config.OWNER_USERNAME}'>{config.OWNER_NAME}</a>\n"
        f"📌 <b>اليوزر:</b> @{config.OWNER_USERNAME}\n\n"
        f"استخدم الأزرار أدناه للتنقل 👇"
    )

    await update.message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='HTML',
        disable_web_page_preview=True
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """المساعدة"""
    keyboard = [
        [InlineKeyboardButton("👮 أوامر الإدارة", callback_data="help_admin"),
         InlineKeyboardButton("🔒 أوامر القفل", callback_data="help_lock")],
        [InlineKeyboardButton("⚙️ أوامر عامة", callback_data="help_general"),
         InlineKeyboardButton("🔐 أوامر المطور", callback_data="help_owner")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="back_to_start")]
    ]
    await update.message.reply_text(
        "📚 <b>مركز المساعدة</b>\nاختر القسم:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='HTML'
    )


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض المعرفات"""
    user = update.effective_user
    chat = update.effective_chat

    text = (
        f"🆔 <b>معرفاتك</b>\n"
        f"{'─' * 25}\n"
        f"👤 اسمك: {html.escape(user.first_name)}\n"
        f"🆔 آي ديك: <code>{user.id}</code>\n"
    )
    if user.username:
        text += f"📎 يوزرك: @{html.escape(user.username)}\n"
    if chat.type != ChatType.PRIVATE:
        text += f"\n👥 المجموعة: {html.escape(chat.title or '')}\n🆔 آي دي المجموعة: <code>{chat.id}</code>"

    await update.message.reply_text(text, parse_mode='HTML')


async def model_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """اختيار نموذج الذكاء الاصطناعي"""
    current = user_models.get(update.effective_user.id, "gemma")
    keyboard = [
        [InlineKeyboardButton(f"{'✅ ' if current == 'gemma' else ''}🧠 Gemma-3", callback_data="model_gemma"),
         InlineKeyboardButton(f"{'✅ ' if current == 'gpt4' else ''}🤖 GPT-4", callback_data="model_gpt4")]
    ]
    await update.message.reply_text(
        f"⚙️ <b>اختيار نموذج الذكاء الاصطناعي</b>\nالحالي: <code>{current}</code>\n\nاختر النموذج:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='HTML'
    )


# ═══════════════════════════════════════════════════════════
#               معالج الأزرار التفاعلية
# ═══════════════════════════════════════════════════════════

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج جميع الأزرار التفاعلية"""
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "back_to_start":
        keyboard = [
            [InlineKeyboardButton("📚 عرض الأوامر", callback_data="help_menu"),
             InlineKeyboardButton("👨‍💻 المطور", url=f"https://t.me/{config.OWNER_USERNAME}")],
            [InlineKeyboardButton("➕ أضفني لمجموعتك", url=f"https://t.me/{context.bot.username}?startgroup=true")],
            [InlineKeyboardButton("🤖 تغيير نموذج الذكاء الاصطناعي", callback_data="model_menu")]
        ]
        text = (
            f"👋 <b>أهلاً وسهلاً!</b>\n\n"
            f"🤖 <b>بوت فلوحي – النسخة الاحترافية v7.0</b>\n"
            f"{'─' * 30}\n"
            f"⚡️ <b>مميزات البوت:</b>\n"
            f"• 🛡️ حماية متقدمة من السبام والمخالفين\n"
            f"• 🤖 ذكاء اصطناعي (Gemma + GPT-4)\n"
            f"• 📊 إحصائيات وإدارة احترافية\n"
            f"• 🔒 نظام قفل المحتوى الذكي\n\n"
            f"👨‍💻 <b>المطور:</b> <a href='https://t.me/{config.OWNER_USERNAME}'>{config.OWNER_NAME}</a>\n"
            f"📌 <b>اليوزر:</b> @{config.OWNER_USERNAME}\n\n"
            f"استخدم الأزرار أدناه للتنقل 👇"
        )
        try:
            await query.edit_message_text(
                text,
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode='HTML',
                disable_web_page_preview=True
            )
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                logger.warning(f"back_to_start error: {e}")

    elif data == "help_menu":
        keyboard = [
            [InlineKeyboardButton("👮 أوامر الإدارة", callback_data="help_admin"),
             InlineKeyboardButton("🔒 أوامر القفل", callback_data="help_lock")],
            [InlineKeyboardButton("⚙️ أوامر عامة", callback_data="help_general"),
             InlineKeyboardButton("🔐 أوامر المطور", callback_data="help_owner")],
            [InlineKeyboardButton("🔙 رجوع", callback_data="back_to_start")]
        ]
        try:
            await query.edit_message_text(
                "📚 <b>مركز المساعدة</b>\nاختر القسم:",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode='HTML'
            )
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                raise

    elif data == "help_admin":
        text = (
            "👮 <b>أوامر الإدارة:</b>\n\n"
            "• <code>/warn</code> – تحذير عضو (بالرد)\n"
            "• <code>/unwarn</code> – إلغاء تحذير\n"
            "• <code>/warns</code> – عرض التحذيرات\n"
            "• <code>/mute [دقائق]</code> – كتم عضو\n"
            "• <code>/unmute</code> – إلغاء كتم\n"
            "• <code>/ban</code> – حظر عضو\n"
            "• <code>/unban</code> – إلغاء حظر\n"
            "• <code>/kick</code> – طرد عضو\n"
            "• <code>/pin</code> – تثبيت رسالة (بالرد)\n"
            "• <code>/unpin</code> – إلغاء تثبيت\n"
            "• <code>/unpinall</code> – إلغاء كل التثبيتات\n"
            "• <code>/clean @user</code> – حذف رسائل مستخدم\n"
            "• <code>/purge</code> – حذف رسائل بين رسالتين\n"
            "• <code>/slowmode [ثواني]</code> – وضع بطيء\n"
            "• <code>/openuser</code> – السماح لعضو جديد\n"
            "• <code>/admins</code> – قائمة المشرفين\n"
            "• <code>/stats</code> – إحصائيات المجموعة\n"
            "• <code>/settings</code> – إعدادات المجموعة\n"
            "• <code>/report</code> – الإبلاغ عن مخالفة"
        )
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data="help_menu")]]
        try:
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                raise

    elif data == "help_lock":
        text = (
            "🔒 <b>أوامر القفل والفتح:</b>\n\n"
            "• <code>/lock [النوع]</code> – غلق محتوى\n"
            "• <code>/unlock [النوع]</code> – فتح محتوى\n\n"
            "<b>الأنواع المتاحة:</b>\n"
            "• <code>stickers</code> – الملصقات\n"
            "• <code>gifs</code> – الصور المتحركة\n"
            "• <code>forwards</code> – التوجيه\n"
            "• <code>photos</code> – الصور\n"
            "• <code>links</code> – الروابط\n"
            "• <code>videos</code> – الفيديو\n"
            "• <code>voice</code> – الرسائل الصوتية\n"
            "• <code>documents</code> – الملفات\n\n"
            "• <code>/setwelcome</code> – تعيين ترحيب\n"
            "• <code>/setrules</code> – تعيين قوانين\n"
            "• <code>/rules</code> – عرض القوانين"
        )
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data="help_menu")]]
        try:
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                raise

    elif data == "help_general":
        text = (
            "⚙️ <b>أوامر عامة:</b>\n\n"
            "• <code>/start</code> – بدء البوت\n"
            "• <code>/help</code> – المساعدة\n"
            "• <code>/id</code> – معرفاتك\n"
            "• <code>/model</code> – اختيار نموذج AI\n"
            "• <code>/info</code> – معلومات المستخدم\n"
            "• <code>/rules</code> – قوانين المجموعة\n"
            "• <code>/report</code> – تقرير مخالفة"
        )
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data="help_menu")]]
        try:
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                raise

    elif data == "help_owner":
        text = (
            "🔐 <b>أوامر المطور:</b>\n\n"
            "• <code>/broadcast</code> – إذاعة للمجموعات\n"
            "• <code>/gban</code> – حظر عالمي\n"
            "• <code>/ungban</code> – إلغاء حظر عالمي\n"
            "• <code>/chats</code> – قائمة المجموعات\n"
            "• <code>/backup</code> – نسخ احتياطي لقاعدة البيانات"
        )
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data="help_menu")]]
        try:
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='HTML')
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                raise

    elif data == "model_menu":
        current = user_models.get(query.from_user.id, "gemma")
        keyboard = [
            [InlineKeyboardButton(f"{'✅ ' if current == 'gemma' else ''}🧠 Gemma-3", callback_data="model_gemma"),
             InlineKeyboardButton(f"{'✅ ' if current == 'gpt4' else ''}🤖 GPT-4", callback_data="model_gpt4")],
            [InlineKeyboardButton("🔙 رجوع", callback_data="back_to_start")]
        ]
        try:
            await query.edit_message_text(
                "🤖 <b>اختيار نموذج الذكاء الاصطناعي</b>\n\nاختر النموذج المفضل:",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode='HTML'
            )
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                raise

    elif data == "model_gemma":
        user_models[query.from_user.id] = "gemma"
        keyboard = [
            [InlineKeyboardButton("✅🧠 Gemma-3", callback_data="model_gemma"),
             InlineKeyboardButton("🤖 GPT-4", callback_data="model_gpt4")],
            [InlineKeyboardButton("🔙 رجوع", callback_data="back_to_start")]
        ]
        try:
            await query.edit_message_text(
                "✅ تم التبديل إلى <b>Gemma-3</b>\n\nجرب الآن!",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode='HTML'
            )
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                raise

    elif data == "model_gpt4":
        user_models[query.from_user.id] = "gpt4"
        keyboard = [
            [InlineKeyboardButton("🧠 Gemma-3", callback_data="model_gemma"),
             InlineKeyboardButton("✅🤖 GPT-4", callback_data="model_gpt4")],
            [InlineKeyboardButton("🔙 رجوع", callback_data="back_to_start")]
        ]
        try:
            await query.edit_message_text(
                "✅ تم التبديل إلى <b>GPT-4</b>\n\nجرب الآن!",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode='HTML'
            )
        except BadRequest as e:
            if "message is not modified" not in str(e).lower():
                raise


# ═══════════════════════════════════════════════════════════
#               أحداث الأعضاء
# ═══════════════════════════════════════════════════════════

async def new_member_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج انضمام أعضاء جدد"""
    from protection import check_join_flood
    await check_join_flood(update, context)


async def left_member_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج مغادرة الأعضاء"""
    if not update.message or not update.message.left_chat_member:
        return
    user = update.message.left_chat_member
    chat_id = update.message.chat.id
    db_execute("DELETE FROM new_users WHERE user_id=? AND chat_id=?", (user.id, chat_id))
    db_execute("DELETE FROM warnings WHERE user_id=? AND chat_id=?", (user.id, chat_id))
    db_execute("DELETE FROM mutes WHERE user_id=? AND chat_id=?", (user.id, chat_id))


# ═══════════════════════════════════════════════════════════
#               معالج الرسائل
# ═══════════════════════════════════════════════════════════

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """المعالج الرئيسي للرسائل"""
    import asyncio
    msg = update.message
    if not msg:
        return
    user = update.effective_user
    chat = update.effective_chat
    if not user or not chat:
        return

    # تسجيل الإحصائيات والرسائل
    if chat.type != ChatType.PRIVATE:
        from database import increment_stat, log_message
        await increment_stat(chat.id, user.id)

        content = msg.text or msg.caption or "[محتوى غير نصي]"
        log_message(msg.message_id, user.id, chat.id, msg.chat.type, content)

    # CAPTCHA عبر النص
    if chat.type != ChatType.PRIVATE:
        from protection import check_captcha_text
        if await check_captcha_text(update, context):
            return

    # أنظمة الحماية (بالترتيب)
    if chat.type != ChatType.PRIVATE:
        from protection import check_new_user, check_swearing, check_spam, check_text_spam, check_content_locks
        if await check_new_user(update, context):
            return
        if await check_swearing(update, context):
            return
        if await check_spam(update, context):
            return
        if await check_text_spam(update, context):
            return
        if await check_content_locks(update, context):
            return

    # الذكاء الاصطناعي
    if msg.text:
        text = msg.text.strip()
        text_lower = clean_text(text.lower())
        is_called = False
        query = ""
        for name in config.BOT_NAMES:
            if text_lower.startswith(clean_text(name.lower())):
                is_called = True
                query = text[len(name):].strip().lstrip('،,;: ')
                break

        if is_called:
            now = time.time()
            if user.id in cooldowns and now - cooldowns[user.id] < config.AI_COOLDOWN:
                await msg.reply_text(
                    f"⏳ استنى {int(config.AI_COOLDOWN - (now - cooldowns[user.id]))} ثواني"
                )
                return
            cooldowns[user.id] = now
            if not query:
                await msg.reply_text(get_iraqi_greeting(user.first_name), parse_mode='HTML')
                return
            try:
                await msg.chat.send_action(action="typing")
            except:
                pass
            response = await smart_reply(query, user.first_name, user.id)
            try:
                await msg.reply_text(response, parse_mode='HTML')
            except:
                await msg.reply_text(response)


# ═══════════════════════════════════════════════════════════
#               معالج الأخطاء العام
# ═══════════════════════════════════════════════════════════

async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالج الأخطاء العام"""
    logger.error(f"Error: {context.error}", exc_info=context.error)
    global HEALTH_ERRORS
    HEALTH_ERRORS += 1
    if update and update.effective_message:
        try:
            await update.effective_message.reply_text("❌ حدث خطأ غير متوقع. جرب مرة أخرى.")
        except:
            pass
