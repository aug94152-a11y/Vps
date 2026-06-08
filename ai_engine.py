#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════════════════════════════════
  🤖 محرك الذكاء الاصطناعي – بوت فلوحي
  ⚠️ لا يُعدل – يُحتفظ بالمنطق الأصلي
═══════════════════════════════════════════════════════════════════════════════════
"""

import re
import time
import random
import logging
import asyncio
from datetime import datetime

import httpx
import config
from database import db_execute

logger = logging.getLogger("Flo7iAI")

# ── المحاولات ──
try:
    import g4f
    G4F_AVAILABLE = True
except ImportError:
    G4F_AVAILABLE = False
    logger.info("g4f not available, using Gemma only")

# ── نماذج المستخدمين ──
user_models = {}
cooldowns = {}


async def ask_gemma(user_msg: str, user_name: str, history=None) -> str:
    """التواصل مع API Gemma باستخدام httpx غير المتزامن"""
    try:
        hour = datetime.now().hour
        if 5 <= hour < 12:
            time_context = "الآن الصباح."
        elif 12 <= hour < 17:
            time_context = "الآن الظهر/العصر."
        elif 17 <= hour < 21:
            time_context = "الآن المساء."
        else:
            time_context = "الآن الليل."

        system_prompt = (
            "أنت 'فلوحي'، بوت عراقي ذكي، لطيف، ومحترم. "
            "تتحدث باللهجة العراقية الأصيلة. "
            f"{time_context} "
            "جاوب بأسلوب عراقي أصيل وودود. "
            "استخدم تعبيرات عراقية مثل 'هلا والله'، 'عيني'، 'حبيبي'. "
            "كن مفيدا وذكيا في إجاباتك. "
            "خليك مختصر وواضح."
        )

        messages = [{"role": "system", "content": system_prompt}]
        if history:
            for h in history[-config.MAX_AI_HISTORY:]:
                messages.append(h)
        messages.append({"role": "user", "content": f"{user_name}: {user_msg}"})

        payload = {"model": "gemma-3-27b", "messages": messages}
        headers = {
            "User-Agent": random.choice([
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Mozilla/5.0 (Linux; Android 10)",
            ]),
            "Content-Type": "application/json"
        }

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                "https://gemma3.cc/api/chat",
                json=payload,
                headers=headers,
                timeout=15
            )
        if resp.status_code == 200:
            parts = re.findall(r'\d+:"([^"]*)"', resp.text)
            text = "".join(parts).replace('\n', '\n').replace('\\"', '"')
            result = re.sub(r'\s+', ' ', text).strip()
            if result and len(result) > 5:
                return result
        return None
    except Exception as e:
        logger.warning(f"Gemma error: {e}")
        return None


async def ask_gpt4(user_msg: str, user_name: str, history=None) -> str:
    """التواصل مع GPT-4 عبر g4f"""
    if not G4F_AVAILABLE:
        return None
    try:
        hour = datetime.now().hour
        if 5 <= hour < 12:
            time_context = "الآن الصباح."
        elif 12 <= hour < 17:
            time_context = "الآن الظهر/العصر."
        elif 17 <= hour < 21:
            time_context = "الآن المساء."
        else:
            time_context = "الآن الليل."

        system = (
            f"أنت 'فلوحي'، بوت عراقي ذكي ولطيف ومحترم. "
            f"{time_context} تحدث باللهجة العراقية الأصيلة. "
            f"كن مفيدا وودودا وخلوقا. خليك مختصر."
        )

        messages = [{"role": "system", "content": system}]
        if history:
            for h in history[-config.MAX_AI_HISTORY:]:
                messages.append(h)
        messages.append({"role": "user", "content": f"{user_name}: {user_msg}"})

        # g4f قد يكون متزامنًا، لذا نستخدم to_thread للحفاظ على التوافق
        resp = await asyncio.to_thread(
            g4f.ChatCompletion.create,
            model="gpt-4",
            messages=messages
        )
        return resp if resp and len(resp) > 5 else None
    except Exception as e:
        logger.warning(f"GPT-4 failed: {e}")
        return None


def save_ai_history(user_id: int, role: str, content: str):
    """حفظ سجل المحادثة"""
    try:
        db_execute(
            "INSERT INTO ai_history (user_id, role, content, timestamp) VALUES (?, ?, ?, ?)",
            (user_id, role, content[:1000], time.time())
        )
        # الاحتفاظ بأحدث 20 سجل فقط
        db_execute(
            """DELETE FROM ai_history WHERE user_id=? AND id NOT IN (
                SELECT id FROM ai_history WHERE user_id=? ORDER BY timestamp DESC LIMIT ?
            )""",
            (user_id, user_id, config.MAX_AI_HISTORY * 2)
        )
    except Exception as e:
        logger.debug(f"Save AI history error: {e}")


def get_ai_history(user_id: int):
    """جلب سجل المحادثة"""
    try:
        rows = db_execute(
            "SELECT role, content FROM ai_history WHERE user_id=? ORDER BY timestamp DESC LIMIT ?",
            (user_id, config.MAX_AI_HISTORY), fetch=True
        )
        return [{"role": r[0], "content": r[1]} for r in reversed(rows)]
    except Exception as e:
        logger.debug(f"Get AI history error: {e}")
        return []


async def smart_reply(user_msg: str, user_name: str, user_id: int) -> str:
    """الرد الذكي مع fallback بين النماذج"""
    history = get_ai_history(user_id)
    preferred = user_models.get(user_id, "gemma")

    if preferred == "gemma":
        reply = await ask_gemma(user_msg, user_name, history)
        if reply:
            save_ai_history(user_id, "user", f"{user_name}: {user_msg}")
            save_ai_history(user_id, "assistant", reply)
            return reply
        reply = await ask_gpt4(user_msg, user_name, history)
        if reply:
            save_ai_history(user_id, "user", f"{user_name}: {user_msg}")
            save_ai_history(user_id, "assistant", reply)
            return reply
    else:
        reply = await ask_gpt4(user_msg, user_name, history)
        if reply:
            save_ai_history(user_id, "user", f"{user_name}: {user_msg}")
            save_ai_history(user_id, "assistant", reply)
            return reply
        reply = await ask_gemma(user_msg, user_name, history)
        if reply:
            save_ai_history(user_id, "user", f"{user_name}: {user_msg}")
            save_ai_history(user_id, "assistant", reply)
            return reply

    return f"والله يا {user_name} تعطلت الموديلات... جرب بعد شوية 😅"