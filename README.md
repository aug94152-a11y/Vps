# 🤖 بوت فلوحي – النسخة الاحترافية v7.0

بوت إدارة مجموعات تيليجرام متكامل مع حماية متقدمة وذكاء اصطناعي.

## ⚡️ المميزات

- 🛡️ **حماية متقدمة**: مكافحة سبام، فلتر شتائم، CAPTCHA، قفل محتوى
- 🤖 **ذكاء اصطناعي**: Gemma-3 + GPT-4
- ⚡️ **أداء عالي**: WAL Mode + Caching + Batch Updates
- 📊 **إحصائيات**: تتبع الرسائل والمستخدمين
- 🔒 **نظام قفل**: ملصقات، صور، فيديو، روابط، صوت، ملفات، توجيه
- 👮 **أوامر إدارة**: warn, mute, ban, kick, pin, clean, purge, slowmode
- 🌍 **حظر عالمي**: عبر جميع المجموعات
- 📦 **نسخ احتياطي**: تصدير قاعدة البيانات

## 🚀 التثبيت على VPS

### 1. استنساخ المستودع
```bash
cd /opt
git clone <repo-url> flo7i_bot
cd flo7i_bot
```

### 2. إعداد البيئة
```bash
chmod +x run.sh
nano .env  # ضع بياناتك
```

### 3. التشغيل
```bash
./run.sh
```

### 4. التشغيل كخدمة (systemd)
```bash
sudo nano /etc/systemd/system/flo7i.service
```

محتوى الملف:
```ini
[Unit]
Description=Flo7i Telegram Bot
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/flo7i_bot
ExecStart=/opt/flo7i_bot/venv/bin/python /opt/flo7i_bot/bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

تفعيل الخدمة:
```bash
sudo systemctl daemon-reload
sudo systemctl enable flo7i
sudo systemctl start flo7i
sudo systemctl status flo7i
```

## 📁 هيكل المشروع

```
flo7i_bot/
├── bot.py              # الملف الرئيسي
├── config.py           # الإعدادات
├── database.py         # قاعدة البيانات
├── handlers.py         # معالجات الأوامر
├── protection.py       # أنظمة الحماية
├── ai_engine.py        # الذكاء الاصطناعي
├── utils.py            # دوال مساعدة
├── requirements.txt    # المتطلبات
├── .env                # متغيرات البيئة
├── run.sh              # مشغل السيرفر
└── flo7i_data.db       # قاعدة البيانات
```

## 📋 الأوامر

### أوامر الإدارة
| الأمر | الوصف |
|-------|-------|
| /warn | تحذير عضو |
| /unwarn | إلغاء تحذير |
| /mute | كتم عضو |
| /unmute | إلغاء كتم |
| /ban | حظر عضو |
| /unban | إلغاء حظر |
| /kick | طرد عضو |
| /pin | تثبيت رسالة |
| /clean | حذف رسائل مستخدم |
| /purge | حذف رسائل |
| /slowmode | وضع بطيء |
| /lock | غلق محتوى |
| /unlock | فتح محتوى |

### أوامر المطور
| الأمر | الوصف |
|-------|-------|
| /broadcast | إذاعة |
| /gban | حظر عالمي |
| /ungban | إلغاء حظر عالمي |
| /chats | قائمة المجموعات |
| /backup | نسخ احتياطي |
