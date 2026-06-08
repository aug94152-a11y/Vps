#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════════════════════════════════
  🗄️ قاعدة بيانات بوت فلوحي – SQLite + WAL + Caching
═══════════════════════════════════════════════════════════════════════════════════
"""

import sqlite3
import time
import threading
import queue
import asyncio
import logging
from collections import defaultdict
from functools import wraps
from contextlib import contextmanager

import config

logger = logging.getLogger("Flo7iDB")

# ── قفل التزامن ──
db_lock = threading.Lock()
write_queue = queue.Queue()

# ── التخزين المؤقت ──
_chat_settings_cache = {}
_stats_buffer = defaultdict(lambda: defaultdict(lambda: {"count": 0, "last_activity": 0}))
_stats_lock = asyncio.Lock()


def _init_pragmas(conn):
    """تفعيل إعدادات الأداء"""
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA mmap_size=30000000")
    conn.execute("PRAGMA cache_size=-64000")
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("PRAGMA count_changes=OFF")
    conn.execute("PRAGMA auto_vacuum=INCREMENTAL")


@contextmanager
def get_db_connection(timeout=30):
    """سياق إدارة الاتصال بقاعدة البيانات"""
    conn = sqlite3.connect(config.DB_PATH, timeout=timeout, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_db():
    """تهيئة قاعدة البيانات وجميع الجداول"""
    with get_db_connection() as conn:
        _init_pragmas(conn)
        c = conn.cursor()

        c.execute("""
            CREATE TABLE IF NOT EXISTS warnings (
                user_id INTEGER, chat_id INTEGER, count INTEGER DEFAULT 0,
                PRIMARY KEY (user_id, chat_id)
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS mutes (
                user_id INTEGER, chat_id INTEGER, until_date REAL, muted_by INTEGER
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS bans (
                user_id INTEGER, chat_id INTEGER, banned_by INTEGER, reason TEXT
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS chat_settings (
                chat_id INTEGER PRIMARY KEY,
                stickers_lock INTEGER DEFAULT 0,
                gifs_lock INTEGER DEFAULT 0,
                forwards_lock INTEGER DEFAULT 0,
                photos_lock INTEGER DEFAULT 0,
                links_lock INTEGER DEFAULT 0,
                videos_lock INTEGER DEFAULT 0,
                voice_lock INTEGER DEFAULT 0,
                documents_lock INTEGER DEFAULT 0,
                ai_enabled INTEGER DEFAULT 1,
                swear_filter INTEGER DEFAULT 1,
                new_user_restrict INTEGER DEFAULT 1,
                text_spam_filter INTEGER DEFAULT 1,
                captcha_enabled INTEGER DEFAULT 1,
                welcome_msg TEXT DEFAULT '',
                rules TEXT DEFAULT ''
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS new_users (
                user_id INTEGER, chat_id INTEGER, joined_at REAL,
                can_send INTEGER DEFAULT 0, verified INTEGER DEFAULT 0,
                PRIMARY KEY (user_id, chat_id)
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS timed_mutes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER, chat_id INTEGER, muted_by INTEGER,
                duration_minutes INTEGER, muted_at REAL
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS message_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER, user_id INTEGER, chat_id INTEGER,
                message_type TEXT, content TEXT, timestamp REAL
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS chat_filters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER, word TEXT
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS global_blacklist (
                user_id INTEGER PRIMARY KEY, reason TEXT, added_by INTEGER, added_at REAL
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS user_stats (
                user_id INTEGER, chat_id INTEGER, message_count INTEGER DEFAULT 0,
                last_activity REAL, PRIMARY KEY (user_id, chat_id)
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS ai_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER, role TEXT, content TEXT, timestamp REAL
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS chat_list (
                chat_id INTEGER PRIMARY KEY, chat_title TEXT,
                added_at REAL, member_count INTEGER DEFAULT 0
            )
        """)

        # إنشاء فهارس لتحسين الأداء
        c.execute("CREATE INDEX IF NOT EXISTS idx_mutes_user_chat ON mutes(user_id, chat_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_mutes_until ON mutes(until_date)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_bans_user_chat ON bans(user_id, chat_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_new_users ON new_users(user_id, chat_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_msglog_chat ON message_log(chat_id, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_timed_mutes ON timed_mutes(user_id, chat_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_ai_history ON ai_history(user_id, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_stats_user_chat ON user_stats(user_id, chat_id)")

        conn.commit()
    logger.info("✅ Database initialized with WAL mode + indexes")


def db_execute(query, params=(), fetch=False, fetchone=False):
    """تنفيذ استعلام مع دعم المعاملات"""
    with db_lock:
        with get_db_connection() as conn:
            c = conn.cursor()
            try:
                c.execute(query, params)
                conn.commit()
                if fetchone:
                    return c.fetchone()
                if fetch:
                    return c.fetchall()
                return c.rowcount
            except sqlite3.OperationalError as e:
                logger.error(f"Database error: {e} | Query: {query[:50]}")
                raise


def db_executemany(query, params_list):
    """تنفيذ دفعة من الاستعلامات"""
    with db_lock:
        with get_db_connection() as conn:
            c = conn.cursor()
            try:
                c.executemany(query, params_list)
                conn.commit()
            except sqlite3.Error as e:
                logger.error(f"DB batch error: {e}")
                raise


# ── نظام الكتابة المؤجلة ──
def db_writer_worker():
    """عامل خلفي يقوم بكتابة التغييرات بدون إبطاء البوت"""
    while True:
        try:
            item = write_queue.get()
            if item is None:
                break
            chat_id, key, value = item
            col_name = f"{key}_lock" if key in ['stickers', 'gifs', 'forwards', 'photos', 'links', 'videos', 'voice', 'documents'] else key
            query = f"""
                INSERT INTO chat_settings (chat_id, {col_name})
                VALUES (?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET {col_name}=excluded.{col_name}
            """
            db_execute(query, (chat_id, value))
            write_queue.task_done()
        except Exception as e:
            logger.error(f"DB writer error: {e}")
            write_queue.task_done()


# تشغيل العامل
threading.Thread(target=db_writer_worker, daemon=True).start()


# ── نظام التخزين المؤقت ──
def get_cached_setting(chat_id, key, default=0):
    """الحصول على إعداد من الذاكرة أو القاعدة"""
    cache_key = chat_id in _chat_settings_cache and key in _chat_settings_cache[chat_id]
    if cache_key:
        return _chat_settings_cache[chat_id][key]

    col_name = f"{key}_lock" if key in ['stickers', 'gifs', 'forwards', 'photos', 'links', 'videos', 'voice', 'documents'] else key
    result = db_execute(f"SELECT {col_name} FROM chat_settings WHERE chat_id=?", (chat_id,), fetch=True)

    val = result[0][0] if result else default
    if chat_id not in _chat_settings_cache:
        _chat_settings_cache[chat_id] = {}
    _chat_settings_cache[chat_id][key] = val
    return val


def set_cached_setting(chat_id, key, value):
    """تحديث الإعداد في الذاكرة والقاعدة"""
    if chat_id not in _chat_settings_cache:
        _chat_settings_cache[chat_id] = {}
    _chat_settings_cache[chat_id][key] = value
    write_queue.put((chat_id, key, value))


def load_all_settings():
    """تحميل جميع الإعدادات إلى الذاكرة عند البدء"""
    global _chat_settings_cache
    rows = db_execute("SELECT * FROM chat_settings", fetch=True)
    for row in rows:
        settings = dict(row)
        _chat_settings_cache[settings['chat_id']] = settings
    logger.info(f"📊 Loaded settings for {len(_chat_settings_cache)} chats into cache")


def ensure_chat_settings(chat_id):
    """التأكد من وجود إعدادات للمجموعة"""
    if chat_id not in _chat_settings_cache:
        db_execute(
            "INSERT OR IGNORE INTO chat_settings (chat_id) VALUES (?)",
            (chat_id,)
        )
        _chat_settings_cache[chat_id] = {
            'chat_id': chat_id, 'stickers_lock': 0, 'gifs_lock': 0,
            'forwards_lock': 0, 'photos_lock': 0, 'links_lock': 0,
            'videos_lock': 0, 'voice_lock': 0, 'documents_lock': 0,
            'ai_enabled': 1, 'swear_filter': 1, 'new_user_restrict': 1,
            'text_spam_filter': 1, 'captcha_enabled': 1, 'welcome_msg': '', 'rules': ''
        }


# ── نظام الإحصائيات المتدرج ──
def chunker(seq, size):
    """تقسيم البيانات إلى دفعات"""
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


async def increment_stat(chat_id, user_id):
    """تسجيل إحصائية (في الذاكرة فقط)"""
    now = time.time()
    _stats_buffer[chat_id][user_id]["count"] += 1
    _stats_buffer[chat_id][user_id]["last_activity"] = now


async def flush_stats():
    """مزامنة الإحصائيات مع القاعدة"""
    global _stats_buffer
    async with _stats_lock:
        if not _stats_buffer:
            return
        buffer = _stats_buffer
        _stats_buffer = defaultdict(lambda: defaultdict(lambda: {"count": 0, "last_activity": 0}))

    batch_data = [
        (u_id, c_id, d["count"], d["last_activity"])
        for c_id, users in buffer.items()
        for u_id, d in users.items()
        if d["count"] > 0
    ]

    if not batch_data:
        return

    def sync_write():
        try:
            with get_db_connection() as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
                for chunk in chunker(batch_data, 500):
                    with conn:
                        conn.executemany("""
                            INSERT INTO user_stats (user_id, chat_id, message_count, last_activity)
                            VALUES (?, ?, ?, ?)
                            ON CONFLICT(user_id, chat_id)
                            DO UPDATE SET
                                message_count = message_count + excluded.message_count,
                                last_activity = excluded.last_activity
                        """, chunk)
                conn.commit()
        except sqlite3.Error as e:
            logger.error(f"Stats flush error: {e}")

    await asyncio.to_thread(sync_write)
    logger.info(f"📊 Flushed {len(batch_data)} stat records")


# ── التنظيف الدوري ──
async def cleanup_expired():
    """حذف السجلات منتهية الصلاحية"""
    while True:
        await asyncio.sleep(300)  # كل 5 دقائق
        now = time.time()
        try:
            db_execute("DELETE FROM mutes WHERE until_date <= ?", (now,))
            db_execute("DELETE FROM timed_mutes WHERE (muted_at + duration_minutes * 60) <= ?", (now,))
            # حذف سجل الرسائل القديم جداً
            db_execute("""
                DELETE FROM message_log
                WHERE id IN (
                    SELECT id FROM message_log
                    ORDER BY timestamp DESC LIMIT -1 OFFSET ?
                )
            """, (config.MAX_MESSAGE_LOG,))
            logger.debug("🧹 Cleanup completed")
        except Exception as e:
            logger.error(f"Cleanup error: {e}")


# ── تسجيل الرسائل ──
def log_message(message_id, user_id, chat_id, msg_type, content):
    """تسجيل رسالة في القاعدة"""
    try:
        db_execute(
            "INSERT INTO message_log (message_id, user_id, chat_id, message_type, content, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
            (message_id, user_id, chat_id, msg_type, content[:500], time.time())
        )
    except Exception as e:
        logger.debug(f"Message log error: {e}")


# ── التهيئة ──
init_db()
