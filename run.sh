#!/bin/bash
# ═══════════════════════════════════════════════════════════
#         🚀 سكريبت تشغيل بوت فلوحي على VPS
# ═══════════════════════════════════════════════════════════

# الألوان
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
echo -e "${GREEN}  🤖 بوت فلوحي – مشغل السيرفر${NC}"
echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"

# التحقق من Python
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}❌ Python3 غير مثبت!${NC}"
    exit 1
fi

echo -e "${GREEN}✅ Python3 موجود${NC}"

# إنشاء بيئة افتراضية إذا لم تكن موجودة
if [ ! -d "venv" ]; then
    echo -e "${YELLOW}📦 إنشاء البيئة الافتراضية...${NC}"
    python3 -m venv venv
fi

# تفعيل البيئة الافتراضية
echo -e "${YELLOW}🔄 تفعيل البيئة الافتراضية...${NC}"
source venv/bin/activate

# تثبيت المتطلبات
echo -e "${YELLOW}📥 تثبيت المتطلبات...${NC}"
pip install -q --upgrade pip
pip install -q -r requirements.txt

# التحقق من ملف .env
if [ ! -f ".env" ]; then
    echo -e "${RED}⚠️ ملف .env غير موجود!${NC}"
    echo -e "${YELLOW}📝 أنشئ ملف .env وضع فيه BOT_TOKEN الخاص بك${NC}"
    exit 1
fi

# تشغيل البوت
echo -e "${GREEN}🚀 تشغيل البوت...${NC}"
echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
python3 bot.py
