#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════════════════════════════════
  🤖 بوت فلوحي – النسخة الاحترافية v7.0 (Production Ready)
  ✅ خالي من الأخطاء – محسّن للـ VPS
  ⚡️ أداء عالي: WAL + Caching + Batch Updates
  🛡️ حماية متقدمة: Spam + Swear + CAPTCHA + Content Locks
  🤖 ذكاء اصطناعي: Gemma-3 + GPT-4
═══════════════════════════════════════════════════════════════════════════════════
"""

import os
import sys
import logging
import asyncio
import signal
from telegram import Update, BotCommand # أضف BotCommand هنا


# ── إصلاح الترميز ──
import codecs
try:
    if sys.stdout.encoding != 'utf-8':
        sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer)
    if sys.stderr.encoding != 'utf-8':
        sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer)
except:
    pass

from telegram import Update
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, filters
)

import config
from database import load_all_settings, cleanup_expired, flush_stats
from handlers import (
    # أوامر الإدارة
    warn_cmd, unwarn_cmd, warns_cmd,
    mute_cmd, unmute_cmd,
    ban_cmd, unban_cmd, kick_cmd,
    pin_cmd, unpin_cmd, unpinall_cmd,
    slowmode_cmd, clean_cmd, purge_cmd,
    lock_cmd, unlock_cmd,
    setwelcome_cmd, setrules_cmd, rules_cmd,
    openuser_cmd, admins_cmd, stats_cmd,
    info_cmd, settings_cmd, report_cmd,
    # أوامر المطور
    broadcast_cmd, gban_cmd, ungban_cmd,
    chats_cmd, backup_cmd,
    # أوامر عامة
    start_cmd, help_cmd, id_cmd, model_cmd,
    # أحداث
    new_member_handler, left_member_handler,
    handle_message,
    # معالجات
    callback_handler, error_handler
)
from protection import captcha_callback

# ── الإعدادات ──
logging.basicConfig(
    level=logging.INFO,
    format=config.LOG_FORMAT,
    datefmt=config.LOG_DATE_FORMAT
)
logger = logging.getLogger("Flo7iPro")


# ── معالج إشارات الإيقاف ──
def signal_handler(sig, frame):
    """معالج إشارات الإيقاف للإغلاق النظيف"""
    logger.info("🛑 Received shutdown signal, cleaning up...")
    sys.exit(0)


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


# ── التهيئة ──
async def post_init(app: Application):
    """تهيئة البوت بعد البدء"""
    logger.info("🚀 Initializing bot...")

    # تحميل الإعدادات إلى الذاكرة
    load_all_settings()

    # بدء المهام الخلفية
    asyncio.create_task(cleanup_expired())
    asyncio.create_task(flush_stats_periodically())

    # تعيين قائمة الأوامر
    commands = [
        BotCommand("start", "بدء البوت"),
        BotCommand("help", "المساعدة"),
        BotCommand("id", "معرفك"),
        BotCommand("model", "اختيار نموذج AI"),
        BotCommand("info", "معلومات المستخدم"),
        BotCommand("rules", "قوانين المجموعة"),
        BotCommand("report", "تقرير مخالفة"),
        BotCommand("warn", "تحذير عضو"),
        BotCommand("unwarn", "إلغاء تحذير"),
        BotCommand("warns", "عرض التحذيرات"),
        BotCommand("mute", "كتم عضو"),
        BotCommand("unmute", "إلغاء كتم"),
        BotCommand("ban", "حظر عضو"),
        BotCommand("unban", "إلغاء حظر"),
        BotCommand("kick", "طرد عضو"),
        BotCommand("pin", "تثبيت رسالة"),
        BotCommand("unpin", "إلغاء تثبيت"),
        BotCommand("unpinall", "إلغاء كل التثبيتات"),
        BotCommand("clean", "حذف رسائل مستخدم"),
        BotCommand("purge", "حذف رسائل بين رسالتين"),
        BotCommand("slowmode", "وضع بطيء"),
        BotCommand("lock", "غلق محتوى"),
        BotCommand("unlock", "فتح محتوى"),
        BotCommand("setwelcome", "تعيين ترحيب"),
        BotCommand("setrules", "تعيين قوانين"),
        BotCommand("openuser", "سماح لعضو جديد"),
        BotCommand("admins", "قائمة المشرفين"),
        BotCommand("stats", "إحصائيات المجموعة"),
        BotCommand("settings", "إعدادات المجموعة"),
        BotCommand("broadcast", "إذاعة (مطور)"),
        BotCommand("gban", "حظر عالمي (مطور)"),
        BotCommand("ungban", "إلغاء حظر عالمي (مطور)"),
        BotCommand("chats", "المجموعات (مطور)"),
        BotCommand("backup", "نسخ احتياطي (مطور)"),
    ]
    try:
        await app.bot.set_my_commands(commands)
        logger.info("✅ Commands menu set")
    except Exception as e:
        logger.warning(f"Failed to set commands: {e}")

    logger.info("✅ Bot initialized successfully")


async def flush_stats_periodically():
    """مزامنة الإحصائيات كل 60 ثانية"""
    while True:
        await asyncio.sleep(60)
        try:
            await flush_stats()
        except Exception as e:
            logger.error(f"Periodic flush error: {e}")


# ═══════════════════════════════════════════════════════════
#                         MAIN
# ═══════════════════════════════════════════════════════════

def main():
    # التحقق من التوكن
    if not config.BOT_TOKEN:
        logger.error("❌ BOT_TOKEN مفقود! ضع التوكن في ملف .env أو متغير البيئة.")
        print("\n" + "❌" * 30)
        print("  BOT_TOKEN غير موجود!")
        print("  أنشئ ملف .env وأضف: BOT_TOKEN=your_token_here")
        print("❌" * 30)
        sys.exit(1)

    # بناء التطبيق
    application = (
        Application.builder()
        .token(config.BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    # ══════ الأوامر الإدارية ══════
    application.add_handler(CommandHandler("warn", warn_cmd))
    application.add_handler(CommandHandler("unwarn", unwarn_cmd))
    application.add_handler(CommandHandler("warns", warns_cmd))
    application.add_handler(CommandHandler("mute", mute_cmd))
    application.add_handler(CommandHandler("unmute", unmute_cmd))
    application.add_handler(CommandHandler("ban", ban_cmd))
    application.add_handler(CommandHandler("unban", unban_cmd))
    application.add_handler(CommandHandler("kick", kick_cmd))
    application.add_handler(CommandHandler("pin", pin_cmd))
    application.add_handler(CommandHandler("unpin", unpin_cmd))
    application.add_handler(CommandHandler("unpinall", unpinall_cmd))
    application.add_handler(CommandHandler("clean", clean_cmd))
    application.add_handler(CommandHandler("purge", purge_cmd))
    application.add_handler(CommandHandler("slowmode", slowmode_cmd))
    application.add_handler(CommandHandler("lock", lock_cmd))
    application.add_handler(CommandHandler("unlock", unlock_cmd))
    application.add_handler(CommandHandler("setwelcome", setwelcome_cmd))
    application.add_handler(CommandHandler("setrules", setrules_cmd))
    application.add_handler(CommandHandler("openuser", openuser_cmd))
    application.add_handler(CommandHandler("admins", admins_cmd))
    application.add_handler(CommandHandler("stats", stats_cmd))
    application.add_handler(CommandHandler("settings", settings_cmd))

    # ══════ أوامر المطور ══════
    application.add_handler(CommandHandler("broadcast", broadcast_cmd))
    application.add_handler(CommandHandler("gban", gban_cmd))
    application.add_handler(CommandHandler("ungban", ungban_cmd))
    application.add_handler(CommandHandler("chats", chats_cmd))
    application.add_handler(CommandHandler("backup", backup_cmd))

    # ══════ أوامر عامة ══════
    application.add_handler(CommandHandler("start", start_cmd))
    application.add_handler(CommandHandler("help", help_cmd))
    application.add_handler(CommandHandler("id", id_cmd))
    application.add_handler(CommandHandler("model", model_cmd))
    application.add_handler(CommandHandler("info", info_cmd))
    application.add_handler(CommandHandler("rules", rules_cmd))
    application.add_handler(CommandHandler("report", report_cmd))

    # ══════ Callback handlers (الأزرار + CAPTCHA) ══════
    application.add_handler(CallbackQueryHandler(captcha_callback, pattern=r"^cap_"))
    application.add_handler(CallbackQueryHandler(callback_handler))

    # ══════ أحداث الأعضاء ══════
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, new_member_handler))
    application.add_handler(MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER, left_member_handler))

    # ══════ معالج الرسائل (الحماية + AI) ══════
    application.add_handler(
        MessageHandler(filters.ALL & ~filters.COMMAND, handle_message),
        group=1
    )

    # ══════ معالج الأخطاء ══════
    application.add_error_handler(error_handler)

    # ── بدء التشغيل ──
    logger.info("🤖 بوت فلوحي v7.0 يبدأ التشغيل...")
    print("\n" + "═" * 60)
    print("  🤖 بوت فلوحي – النسخة الاحترافية v7.0")
    print("  ✅ Production Ready | ⚡️ Performance Enhanced")
    print("  🛡️ Advanced Protection | 🤖 AI Powered")
    print(f"  👨‍💻 Developer: {config.OWNER_NAME} | @{config.OWNER_USERNAME}")
    print("═" * 60 + "\n")

    application.run_polling(
        drop_pending_updates=True,
        allowed_updates=Update.ALL_TYPES
    )


if __name__ == "__main__":
    main()
