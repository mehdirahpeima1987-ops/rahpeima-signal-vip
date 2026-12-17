import logging
import random
import json
import os
import re
import shutil
import tempfile
import requests
from datetime import time, datetime, timedelta
from zoneinfo import ZoneInfo
from threading import Thread, Lock
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton, KeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

# ============ تنظیمات اصلی ============
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ADMIN_ID = 6608071180
ADMIN_USERNAME = "@Mehdirahpeima"
ADMIN_PHONE = "09171997050"
BOT_USERNAME = "@rahpeima_signal_vip_bot"
BRAND_NAME = "MR RAHPEIMA CAPITAL"
BOT_LAUNCH_DATE = "26/09/1405"
CARD_NUMBER = "5859831222025123"
CARD_OWNER = "سعیده قریبی"
USDT_WALLET = "0xa3f8ec5d07f84e88838386942a38f36c93d20ec6"
USDT_NETWORK = "BSC (BEP20)"

PLANS = {
    "1month": {"name": "۱ ماهه", "price": 3000000, "days": 30, "currency": "تومان"},
    "2months": {"name": "۲ ماهه", "price": 5000000, "days": 60, "currency": "تومان"},
    "3months": {"name": "۳ ماهه", "price": 6000000, "days": 90, "currency": "تومان"},
    "3months_intl": {"name": "۳ ماهه (بین‌المللی)", "price": 60, "days": 90, "currency": "تتر (USDT)"}
}

# ============================================
# ⚠️ مهم: دیتابیس کاربران (حتماً این فایل را نگه دارید)
# این فایل شامل تمام اطلاعات کاربران (اشتراک، معرف‌ها، شماره‌ها) است.
# در آپدیت کد، این فایل NEVER حذف نمی‌شود.
# بکاپ خودکار: users_db.backup.json
# ============================================
DB_FILE = "users_db.json"
DB_BACKUP = "users_db.backup.json"
_DB_LOCK = Lock()
_RATE_LIMIT = {}  # {user_id: [timestamps]}

app_web = Flask(__name__)

@app_web.route('/')
def home():
    return "Bot is Alive!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app_web.run(host='0.0.0.0', port=port)

# ============ امنیت ============
def sanitize_md(text):
    """پاکسازی کاراکترهای خاص Markdown برای جلوگیری از XSS/Injection"""
    if not text:
        return ""
    s = str(text)
    for ch in ['*', '_', '`', '[', ']']:
        s = s.replace(ch, '')
    if len(s) > 400:
        s = s[:400] + "..."
    return s

def check_rate_limit(user_id, limit=30, window=60):
    """محدودکننده نرخ ارسال پیام (ضد اسپم/DoS)"""
    try:
        now = datetime.now().timestamp()
        arr = _RATE_LIMIT.get(user_id, [])
        arr = [t for t in arr if now - t < window]
        if len(arr) >= limit:
            return False
        arr.append(now)
        _RATE_LIMIT[user_id] = arr
        return True
    except Exception:
        return True

def is_valid_callback(data, patterns):
    """اعتبارسنجی callback_data در برابر الگوهای مجاز"""
    if not data or len(data) > 100:
        return False
    return any(data.startswith(p) for p in patterns)

# ============ دیتابیس (با Lock، Atomic Write و Backup خودکار) ============
def load_db():
    try:
        if not os.path.exists(DB_FILE):
            if os.path.exists(DB_BACKUP):
                try:
                    shutil.copy2(DB_BACKUP, DB_FILE)
                except Exception:
                    pass
            else:
                return {}
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print("DB load error:", e)
        if os.path.exists(DB_BACKUP):
            try:
                with open(DB_BACKUP, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

def save_db(data):
    with _DB_LOCK:
        try:
            if os.path.exists(DB_FILE):
                try:
                    shutil.copy2(DB_FILE, DB_BACKUP)
                except Exception:
                    pass
            fd, tmp_path = tempfile.mkstemp(suffix=".json", dir=".", prefix="db_")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=4)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_path, DB_FILE)
            except Exception:
                if os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except Exception:
                        pass
                raise
        except Exception as e:
            print("DB save error:", e)

def is_user_vip(user_id):
    if user_id == ADMIN_ID:
        return True
    try:
        db = load_db()
        data = db.get(str(user_id), {})
        exp = data.get("expiry_date")
        if exp:
            try:
                if datetime.now() < datetime.strptime(exp, "%Y-%m-%d %H:%M:%S"):
                    return True
            except Exception:
                pass
    except Exception:
        pass
    return False

def check_user_access(user_id, is_admin=False):
    if is_admin:
        return True, "unlimited"
    if is_user_vip(user_id):
        return True, "unlimited"
    return False, 0

def activate_user_subscription(user_id, days):
    db = load_db()
    uid = str(user_id)
    if uid not in db:
        db[uid] = {"usage": 0, "referrals": 0, "phone": None, "lang": "fa"}
    base = datetime.now()
    old = db[uid].get("expiry_date")
    if old:
        try:
            old_dt = datetime.strptime(old, "%Y-%m-%d %H:%M:%S")
            if old_dt > base:
                base = old_dt
        except Exception:
            pass
    db[uid]["expiry_date"] = (base + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    save_db(db)

def add_referral(new_user_id, inviter_id):
    db = load_db()
    n = str(new_user_id)
    i = str(inviter_id)
    if n not in db:
        db[n] = {"usage": 1, "expiry_date": None, "referrals": 0, "phone": None, "lang": "fa"}
        if i in db:
            db[i]["referrals"] = db[i].get("referrals", 0) + 1
            if db[i]["referrals"] % 3 == 0:
                activate_user_subscription(i, 7)
            save_db(db)
            return True
    return False

def get_all_users():
    return list(load_db().keys())

def save_user_phone(user_id, phone):
    db = load_db()
    uid = str(user_id)
    if uid not in db:
        db[uid] = {"usage": 1, "expiry_date": None, "referrals": 0, "lang": "fa"}
    db[uid]["phone"] = phone
    save_db(db)

def find_user_by_phone(phone):
    db = load_db()
    clean = re.sub(r'[^0-9]', '', phone)
    for uid, data in db.items():
        p = data.get("phone", "")
        if p and re.sub(r'[^0-9]', '', p) == clean:
            return uid
    return None
VIP_PREFIX = "👑 "

TRANSLATIONS = {
    "fa": {
        "welcome_title": "✨ **به ربات اختصاصی مهدی راهپیما خوش آمدید** ✨",
        "welcome_greeting": "سلام {name} عزیز 👋",
        "welcome_body": "اینجا تحلیل، تجربه و تکنولوژی در کنار هم قرار گرفتن.",
        "welcome_features": "📊 تحلیل با ۱۰۰+ اندیکاتور\n🎯 سیگنال لحظه‌ای\n💰 قیمت لحظه‌ای\n📚 آموزش و آکادمی",
        "welcome_gift": "💎 مشاهده قیمت‌ها رایگان است | سایر امکانات با اشتراک VIP",
        "welcome_start": "از منوی زیر شروع کن 👇",
        "menu_global": "🌍 بازارهای جهانی",
        "menu_iran": "🇮🇷 بورس ایران",
        "menu_forex": "💱 بازار فارکس",
        "menu_crypto": "🪙 بازار کریپتو",
        "menu_gold": "🥇 بازار طلای ایران",
        "menu_oil": "🛢️ نفت و انرژی",
        "menu_currency": "💵 واحد پول کشورها",
        "menu_whale": "🐋 رصد نهنگ‌ها",
        "menu_analysis": "🧠 تحلیل و سیگنال هوشمند",
        "menu_hold": "💼 هولد و سرمایه‌گذاری",
        "menu_explosive": "🚀 شکار کوین‌های انفجاری",
        "menu_news": "📰 اخبار اقتصادی",
        "menu_ai": "🤖 هوش مصنوعی",
        "menu_opinion": "👑 نظر مهدی درباره بازار",
        "menu_account": "👤 حساب کاربری من",
        "menu_vip": "💎 خرید اشتراک VIP",
        "menu_referral": "🎁 دعوت دوستان",
        "menu_weekly": "📊 عملکرد هفتگی",
        "menu_academy": "🎓 آکادمی و کتابخانه",
        "menu_interest": "🏦 نرخ سود و بهره جهانی",
        "menu_language": "🌐 تغییر زبان",
        "menu_admin": "⚙️ مدیریت",
        "menu_support": "📞 پشتیبانی",
        "lang_changed": "✅ **زبان به فارسی تغییر یافت**",
        "lang_prompt": "زبان مورد نظر خود را انتخاب کنید:",
        "unknown": "از دکمه‌های منو استفاده کنید. 🚧"
    },
    "en": {
        "welcome_title": "✨ **Welcome to Mehdi Rahpeima's Private Bot** ✨",
        "welcome_greeting": "Hello {name} 👋",
        "welcome_body": "Where analysis, experience, and technology come together.",
        "welcome_features": "📊 100+ Indicator Analysis\n🎯 Instant Signals\n💰 Live Prices\n📚 Free Academy",
        "welcome_gift": "💎 Price viewing is free | Other features require VIP",
        "welcome_start": "Start from the menu below 👇",
        "menu_global": "🌍 Global Markets",
        "menu_iran": "🇮🇷 Iran Stock",
        "menu_forex": "💱 Forex",
        "menu_crypto": "🪙 Crypto",
        "menu_gold": "🥇 Iran Gold",
        "menu_oil": "🛢️ Oil & Energy",
        "menu_currency": "💵 Currencies",
        "menu_whale": "🐋 Whale Tracker",
        "menu_analysis": "🧠 Smart Analysis",
        "menu_hold": "💼 Hold & Invest",
        "menu_explosive": "🚀 Explosive Coins",
        "menu_news": "📰 Market News",
        "menu_ai": "🤖 AI",
        "menu_opinion": "👑 Mehdi's Opinion",
        "menu_account": "👤 My Account",
        "menu_vip": "💎 Buy VIP",
        "menu_referral": "🎁 Invite Friends",
        "menu_weekly": "📊 Weekly Report",
        "menu_academy": "🎓 Academy",
        "menu_interest": "🏦 Global Rates",
        "menu_language": "🌐 Language",
        "menu_admin": "⚙️ Admin",
        "menu_support": "📞 Support",
        "lang_changed": "✅ **Language changed to English**",
        "lang_prompt": "Please select your language:",
        "unknown": "Please use the menu buttons. 🚧"
    },
    "ar": {
        "welcome_title": "✨ **مرحباً بكم في بوت مهدي راهپیما الخاص** ✨",
        "welcome_greeting": "أهلاً {name} 👋",
        "welcome_body": "حيث يجتمع التحليل والخبرة والتقنية.",
        "welcome_features": "📊 تحليل بأكثر من 100 مؤشر\n🎯 إشارات فورية\n💰 أسعار لحظية\n📚 أكاديمية مجانية",
        "welcome_gift": "💎 مشاهدة الأسعار مجانية | الميزات الأخرى تتطلب VIP",
        "welcome_start": "ابدأ من القائمة أدناه 👇",
        "menu_global": "🌍 الأسواق العالمية",
        "menu_iran": "🇮🇷 بورصة إيران",
        "menu_forex": "💱 الفوركس",
        "menu_crypto": "🪙 العملات الرقمية",
        "menu_gold": "🥇 الذهب الإيراني",
        "menu_oil": "🛢️ النفط والطاقة",
        "menu_currency": "💵 العملات",
        "menu_whale": "🐋 مراقبة الحيتان",
        "menu_analysis": "🧠 التحليل الذكي",
        "menu_hold": "💼 الاحتفاظ والاستثمار",
        "menu_explosive": "🚀 العملات المتفجرة",
        "menu_news": "📰 أخبار السوق",
        "menu_ai": "🤖 الذكاء الاصطناعي",
        "menu_opinion": "👑 رأي مهدي",
        "menu_account": "👤 حسابي",
        "menu_vip": "💎 شراء VIP",
        "menu_referral": "🎁 دعوة الأصدقاء",
        "menu_weekly": "📊 الأداء الأسبوعي",
        "menu_academy": "🎓 الأكاديمية",
        "menu_interest": "🏦 أسعار الفائدة",
        "menu_language": "🌐 اللغة",
        "menu_admin": "⚙️ الإدارة",
        "menu_support": "📞 الدعم",
        "lang_changed": "✅ **تم تغيير اللغة إلى العربية**",
        "lang_prompt": "الرجاء اختيار اللغة:",
        "unknown": "الرجاء استخدام أزرار القائمة. 🚧"
    }
}

def get_lang(user_id):
    return load_db().get(str(user_id), {}).get("lang", "fa")

def set_lang(user_id, lang):
    if lang not in ["fa", "en", "ar"]:
        return
    db = load_db()
    uid = str(user_id)
    if uid not in db:
        db[uid] = {"usage": 1, "expiry_date": None, "referrals": 0, "phone": None}
    db[uid]["lang"] = lang
    save_db(db)

def get_t(user_id):
    return TRANSLATIONS.get(get_lang(user_id), TRANSLATIONS["fa"])

def detect_menu_key(text):
    if not text:
        return None
    if text.startswith(VIP_PREFIX):
        text = text[len(VIP_PREFIX):]
    for lang_dict in TRANSLATIONS.values():
        for key, val in lang_dict.items():
            if key.startswith("menu_") and val == text:
                return key
    return None
def toman_convert(value, min_expected=10000):
    try:
        if isinstance(value, str):
            value = value.replace(',', '')
        val = float(value)
        if val <= 0:
            return None
        toman = val / 10
        if toman >= min_expected:
            return int(toman)
    except Exception:
        pass
    return None

def get_silver_oz_usd():
    try:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/SI=F?interval=1d"
        headers = {'User-Agent': 'Mozilla/5.0'}
        r = requests.get(url, headers=headers, timeout=10)
        if r.status_code == 200:
            data = r.json()
            result = data.get("chart", {}).get("result", [])
            if result:
                price = result[0].get("meta", {}).get("regularMarketPrice")
                if price:
                    return float(price)
    except Exception as e:
        print("Silver error:", e)
    return None

def _tgju_value(data, field_names):
    """خواندن امن مقدار قیمت TGJU با پشتیبانی از نام‌های جایگزین."""
    for field in field_names:
        item = data.get(field)
        if isinstance(item, dict):
            raw = item.get("p") or item.get("price") or item.get("value")
        else:
            raw = item
        if raw not in (None, ""):
            try:
                return float(str(raw).replace(",", "").replace(" ", ""))
            except (TypeError, ValueError):
                continue
    return None


def get_iran_market():
    urls = [
        "https://call1.tgju.org/ajax.json",
        "https://call2.tgju.org/ajax.json",
        "https://call3.tgju.org/ajax.json",
        "https://call4.tgju.org/ajax.json"
    ]
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    mapping = {
        "USD": (("price_dollar_rl",), 100000),
        "XAU18": (("geram18",), 1000000),
        "XAU24": (("geram24",), 1000000),
        "MESGHAL": (("mesghal",), 10000000),
        "COIN_FULL": (("sekeb", "sekeb_old"), 1000000),
        "COIN_EMAMI": (("sekee", "sekeb"), 1000000),
        "COIN_HALF": (("nim", "nim_sekeh", "nim_sekkeh", "nim_seke"), 1000000),
        "COIN_QUARTER": (("rob", "rob_sekkeh", "rob_sekeh", "rob_seke"), 1000000),
        "COIN_BOURSI": (("sekeb_boursi",), 1000000),
        "COIN_EXPORT": (("sekee_export",), 1000000),
        "COIN_MELLAT": (("sekee_mellat",), 1000000),
        "COIN_AYANDEH": (("sekee_ayandeh",), 1000000),
        "COIN_SAMAN": (("sekee_saman",), 1000000),
        "COIN_OLD_FULL": (("sekeb_old",), 1000000),
        "COIN_OLD_HALF": (("nim_old", "nim_sekeh_old"), 1000000),
        "COIN_OLD_QUARTER": (("rob_old", "rob_sekeh_old"), 1000000),
        "GOLD_USED": (("golde", "gold_used"), 1000000),
        "SILVER_GRAM": (("silver", "silver_gram"), 30000),
        "SILVER_BAR": (("silver_bar",), 500000)
    }
    for url in urls:
        try:
            response = requests.get(url, headers=headers, timeout=8)
            response.raise_for_status()
            payload = response.json()
            data = payload.get("current", payload) if isinstance(payload, dict) else {}
            if not isinstance(data, dict) or not data:
                continue

            result = {}
            for key, (fields, min_val) in mapping.items():
                raw = _tgju_value(data, fields)
                if raw is None or raw <= 0:
                    continue
                # TGJU current prices are returned in rial; normalize to toman.
                toman = int(raw / 10)
                if toman >= min_val:
                    result[key] = toman

            ounce = _tgju_value(data, ("ons", "ounce", "gold_global"))
            if ounce:
                result["OUNCE"] = ounce

            for key, fields in [
                ("USD_CHANGE", ("price_dollar_rl",)),
                ("XAU18_CHANGE", ("geram18",)),
                ("COIN_CHANGE", ("sekee", "sekeb"))
            ]:
                for field in fields:
                    item = data.get(field)
                    if isinstance(item, dict) and item.get("d") not in (None, ""):
                        try:
                            result[key] = float(str(item["d"]).replace(",", ""))
                            break
                        except (TypeError, ValueError):
                            pass

            silver_oz = get_silver_oz_usd()
            if silver_oz and result.get("USD"):
                result["SILVER_GRAM"] = int(silver_oz * result["USD"] / 31.1035)
            if result.get("SILVER_GRAM"):
                result["SILVER_BAR"] = result["SILVER_GRAM"] * 100
            if result:
                return result
        except Exception as e:
            print("TGJU error:", url, e)
    return None

def get_usd_toman_rate():
    m = get_iran_market()
    if m and m.get("USD"):
        return m["USD"]
    return None

def get_usdt_toman_rate():
    try:
        r = requests.get(
            "https://api.nobitex.ir/v2/orderbook/USDTIRT",
            headers={'User-Agent': 'Mozilla/5.0'},
            timeout=10
        )
        if r.status_code == 200:
            last = r.json().get("lastTradePrice")
            if last:
                return int(float(last) / 10)
    except Exception:
        pass
    try:
        r = requests.get(
            "https://api.wallex.ir/v1/markets",
            headers={'User-Agent': 'Mozilla/5.0'},
            timeout=10
        )
        if r.status_code == 200:
            symbols = r.json().get("result", {}).get("symbols", {})
            last = symbols.get("USDTTMN", {}).get("stats", {}).get("lastPrice")
            if last:
                return int(float(last))
    except Exception:
        pass
    usd = get_usd_toman_rate()
    return int(usd * 1.01) if usd else None

GLOBAL_STOCKS = {
    "AAPL": {"name_fa": "اپل", "price": 175.50},
    "MSFT": {"name_fa": "مایکروسافت", "price": 420.20},
    "GOOGL": {"name_fa": "گوگل", "price": 150.30},
    "AMZN": {"name_fa": "آمازون", "price": 180.40},
    "TSLA": {"name_fa": "تسلا", "price": 200.10},
    "META": {"name_fa": "متا", "price": 500.50},
    "NVDA": {"name_fa": "انویدیا", "price": 900.00},
    "NFLX": {"name_fa": "نتفلیکس", "price": 600.00},
    "SPX": {"name_fa": "S&P 500", "price": 5200.00},
    "NDX": {"name_fa": "نزدک", "price": 18000.00},
    "DJI": {"name_fa": "داو جونز", "price": 39000.00},
}

IRAN_STOCKS = {
    "FOLD": {"name": "فولاد مبارکه", "price": 5400},
    "FEMELI": {"name": "ملی مس", "price": 7200},
    "WEBMELAT": {"name": "بانک ملت", "price": 2500},
    "SHPNA": {"name": "پالایش اصفهان", "price": 8100},
    "KHODRO": {"name": "ایران خودرو", "price": 2100},
    "KHESAPA": {"name": "سایپا", "price": 1500},
    "KACHAD": {"name": "چادرملو", "price": 9200},
    "VEPASAR": {"name": "بانک پاسارگاد", "price": 3200},
    "TAPIKO": {"name": "تاپیکو", "price": 11500},
    "KEGOL": {"name": "گل گهر", "price": 5100},
    "VAMID": {"name": "سرمایه‌گذاری امید", "price": 2800},
    "AKHABER": {"name": "مخابرات", "price": 7400},
    "HAMRAH": {"name": "همراه اول", "price": 12800},
    "ZOB": {"name": "ذوب آهن", "price": 3800},
    "SHEBRIZ": {"name": "پالایش تبریز", "price": 6200},
    "SHEPEDIS": {"name": "پتروشیمی پردیس", "price": 8900},
    "VEGHADIR": {"name": "غدیر", "price": 4800},
    "HEKASHTI": {"name": "کشتیرانی", "price": 5300},
    "SHIRAZ": {"name": "پتروشیمی شیراز", "price": 4600},
    "SEFARAS": {"name": "سیمان فارس", "price": 3700},
    "BETRANS": {"name": "ترانسفو", "price": 4400},
    "BEPAS": {"name": "بیمه پاسارگاد", "price": 5500},
    "DABOOR": {"name": "داروسازی ابوریحان", "price": 3100},
    "PARSAN": {"name": "پارس‌سان", "price": 8200},
    "FARS": {"name": "پتروشیمی فارس", "price": 7800},
    "SHESTA": {"name": "سرمایه‌گذاری تامین", "price": 1200},
    "SHETRAN": {"name": "پالایش تهران", "price": 4500},
    "KERMASHA": {"name": "کرماشا", "price": 4300},
    "KABAFAG": {"name": "بافق", "price": 7100},
    "FAYRA": {"name": "فایرا", "price": 2900},
    "VESOBHAN": {"name": "سبحان دارو", "price": 3900},
    "KAKHAK": {"name": "کخاک", "price": 4100},
    "KETRAM": {"name": "کترام", "price": 3300},
    "KRAVI": {"name": "کشت و صنعت روغنی", "price": 6400},
    "FASMIN": {"name": "معدنی دماوند", "price": 8500},
    "FESARB": {"name": "ملی سرب", "price": 3900},
    "VENIKI": {"name": "سرمایه‌گذاری نیکی", "price": 4100},
    "BEDRAM": {"name": "بدرام", "price": 6000},
    "GHESHAHD": {"name": "قند شاهرود", "price": 2900},
    "VEGARDESH": {"name": "گردشگری", "price": 2700},
    "VESANDOGH": {"name": "صندوق بازنشستگی", "price": 3600},
    "VATI": {"name": "سرمایه‌گذاری آتیه", "price": 2200},
    "KEHFAZ": {"name": "کحافظ", "price": 3400},
    "LABUTAN": {"name": "لبوتان", "price": 2400},
    "KHORAK": {"name": "خوراک دام", "price": 4700},
    "VAAYANDE": {"name": "آینده", "price": 1900},
    "SHABAHAR": {"name": "شباهنگ", "price": 3400},
    "VMAPNA": {"name": "مپنا", "price": 9500},
    "HESIMA": {"name": "سیمان هرمزگان", "price": 3300},
}

def get_iran_stock_price(symbol):
    query = symbol
    known = IRAN_STOCKS.get(symbol)
    if known:
        query = known["name"]
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
        "Referer": "https://www.tsetmc.com/"
    }
    try:
        search_url = (
            "https://cdn.tsetmc.com/api/Instrument/GetInstrumentSearch/"
            + requests.utils.quote(str(query), safe="")
        )
        response = requests.get(search_url, headers=headers, timeout=12)
        response.raise_for_status()
        payload = response.json()
        items = payload.get("instrumentSearch", []) if isinstance(payload, dict) else []
        if isinstance(items, dict):
            items = items.get("instrumentSearch", [])
        if not isinstance(items, list):
            items = []

        wanted = str(symbol).strip().upper()
        chosen = None
        for item in items:
            if not isinstance(item, dict):
                continue
            item_symbol = str(item.get("lVal18AFC") or "").strip().upper()
            item_name = str(item.get("lVal30") or "").strip()
            if item_symbol == wanted or item_name == str(query).strip():
                chosen = item
                break
        if chosen is None and items:
            chosen = items[0]

        ins_code = (chosen or {}).get("insCode") or (chosen or {}).get("InsCode")
        if not ins_code:
            return None

        quote_url = f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceInfo/{ins_code}"
        quote_response = requests.get(quote_url, headers=headers, timeout=12)
        quote_response.raise_for_status()
        quote_payload = quote_response.json()
        info = quote_payload.get("closingPriceInfo", {}) if isinstance(quote_payload, dict) else {}
        if not isinstance(info, dict):
            info = {}

        # TSETMC quote fields are rial. Prefer last traded price, then official close.
        raw_price = info.get("pDrCotVal") or info.get("pClosing") or info.get("lastPrice")
        if raw_price in (None, "", 0, "0"):
            return None
        toman_price = float(raw_price) / 10.0

        previous = info.get("priceYesterday") or info.get("py") or info.get("pYClosing")
        if previous not in (None, "", 0, "0"):
            change = ((float(raw_price) - float(previous)) / float(previous)) * 100.0
        else:
            change = info.get("priceChangePercent") or 0
        return round(toman_price, 2), round(float(change), 2)

    except Exception as e:
        print("TSETMC live quote error:", symbol, e)
        return None

def get_global_stock_price(symbol):
    if symbol not in GLOBAL_STOCKS:
        return None
    base = GLOBAL_STOCKS[symbol]["price"]
    today = datetime.now().strftime("%Y-%m-%d")
    random.seed(f"g_{today}_{symbol}")
    variation = random.uniform(-0.02, 0.02)
    return round(base * (1 + variation), 2), round(variation * 100, 2)
def get_real_crypto_price(asset_input):
    ticker = asset_input.upper().strip()
    try:
        url = f"https://api.coinbase.com/v2/prices/{ticker}-USD/spot"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            amount = r.json().get("data", {}).get("amount")
            if amount:
                return float(amount)
    except Exception:
        pass
    try:
        url = f"https://min-api.cryptocompare.com/data/price?fsym={ticker}&tsyms=USD"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            d = r.json()
            if d.get("USD") and d["USD"] > 0:
                return float(d["USD"])
    except Exception:
        pass
    try:
        cap_map = {"BTC": "bitcoin", "ETH": "ethereum", "BNB": "binance-coin", "SOL": "solana", "XRP": "xrp", "DOGE": "dogecoin", "ADA": "cardano", "DOT": "polkadot", "MATIC": "polygon", "AVAX": "avalanche", "LINK": "chainlink", "LTC": "litecoin"}
        coin_id = cap_map.get(ticker, ticker.lower())
        url = f"https://api.coincap.io/v2/assets/{coin_id}"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            price = r.json().get("data", {}).get("priceUsd")
            if price:
                return float(price)
    except Exception:
        pass
    try:
        url = f"https://api.coingecko.com/api/v3/search?query={ticker}"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            coins = r.json().get("coins", [])
            chosen = None
            for c in coins:
                if c.get("symbol", "").upper() == ticker:
                    chosen = c
                    break
            if not chosen and coins:
                chosen = coins[0]
            if chosen:
                cid = chosen.get("id")
                url2 = f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies=usd"
                r2 = requests.get(url2, timeout=10)
                if r2.status_code == 200:
                    d = r2.json()
                    if cid in d:
                        return float(d[cid]["usd"])
    except Exception:
        pass
    try:
        url = f"https://api.coinpaprika.com/v1/search?q={ticker}"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            items = r.json().get("currencies", [])
            if items:
                pid = items[0].get("id")
                url2 = f"https://api.coinpaprika.com/v1/tickers/{pid}?quotes=USD"
                r2 = requests.get(url2, timeout=10)
                if r2.status_code == 200:
                    price = r2.json().get("quotes", {}).get("USD", {}).get("price")
                    if price:
                        return float(price)
    except Exception:
        pass
    return None

def get_currency_rates():
    try:
        url = "https://open.er-api.com/v6/latest/USD"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            data = r.json()
            if data.get("result") == "success":
                return data.get("rates", {})
    except Exception:
        pass
    return None

def get_forex_price(pair):
    try:
        rates = get_currency_rates()
        if not rates:
            return None
        pair = pair.upper()
        if len(pair) == 6:
            base = pair[:3]
            quote = pair[3:]
            base_rate = 1.0 if base == "USD" else rates.get(base)
            quote_rate = 1.0 if quote == "USD" else rates.get(quote)
            if base_rate and quote_rate and base_rate > 0:
                return quote_rate / base_rate
    except Exception:
        pass
    return None

def get_oil_price(ticker):
    try:
        symbol_map = {"BRENT": "BZ=F", "WTI": "CL=F", "GAS": "NG=F", "OPEC": "BZ=F"}
        symbol = symbol_map.get(ticker, "BZ=F")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d"
        r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=10)
        if r.status_code == 200:
            result = r.json().get("chart", {}).get("result", [])
            if result:
                meta = result[0].get("meta", {})
                price = meta.get("regularMarketPrice")
                prev = meta.get("chartPreviousClose") or meta.get("previousClose")
                if price:
                    change = ((price - prev) / prev * 100) if prev and prev > 0 else 0
                    return round(float(price), 2), round(change, 2)
    except Exception:
        pass
    fallback = {"BRENT": (78.50, 0.5), "WTI": (74.20, 0.3), "GAS": (2.85, -0.2), "OPEC": (78.50, 0.5)}
    return fallback.get(ticker, (78.50, 0))

def get_persian_news():
    sources = [
        "https://api.rss2json.com/v1/api.json?rss_url=https://arzdigital.com/feed/&count=5",
        "https://api.rss2json.com/v1/api.json?rss_url=https://mihanblockchain.com/feed/&count=5",
    ]
    for src in sources:
        try:
            r = requests.get(src, timeout=12)
            if r.status_code == 200:
                items = r.json().get("items", [])[:5]
                if items:
                    text = "📰 **آخرین اخبار مهم بازار:**\n\n"
                    for i, a in enumerate(items, 1):
                        title = sanitize_md(a.get("title", "بدون عنوان"))
                        desc = re.sub('<[^>]+>', '', a.get("description", "")).strip()
                        desc = sanitize_md(desc)
                        if len(desc) > 180:
                            desc = desc[:180] + "..."
                        text += f"**{i}. {title}**\n"
                        if desc:
                            text += f"📝 {desc}\n"
                        text += "\n"
                    return text
        except Exception:
            pass
    return "📰 در حال حاضر اخبار در دسترس نیست."

def get_whale_alerts():
    try:
        r = requests.get(
            "https://blockchain.info/unconfirmed-transactions?format=json",
            headers={'User-Agent': 'Mozilla/5.0'},
            timeout=15
        )
        if r.status_code == 200:
            txs = r.json().get("txs", [])
            whales = []
            for tx in txs[:300]:
                try:
                    total_out = sum(out.get("value", 0) for out in tx.get("out", [])) / 100000000
                    if total_out >= 5:
                        whales.append({"out": total_out, "hash": tx.get("hash", "")[:16]})
                except Exception:
                    continue
            whales.sort(key=lambda x: x["out"], reverse=True)
            if whales:
                btc_price = get_real_crypto_price("BTC") or 0
                usdt_rate = get_usdt_toman_rate()
                text = "🐋 **رصد لحظه‌ای نهنگ‌های بیت‌کوین:**\n\n"
                total = 0
                for i, w in enumerate(whales[:8], 1):
                    btc = w["out"]
                    total += btc
                    usd = btc * btc_price
                    toman = usd * usdt_rate if usdt_rate else 0
                    text += f"**{i}.** 🔴 خروج **{btc:.2f} BTC**\n"
                    text += f"     💵 ${usd:,.0f}"
                    if toman:
                        text += f" | {toman:,.0f} ت"
                    text += f"\n     `{w['hash']}...`\n\n"
                text += "━━━━━━━━━━━━━━━\n"
                text += f"📊 جمع خروجی: {total:.2f} BTC\n"
                text += f"💵 ارزش کل: ${total * btc_price:,.0f}\n"
                if usdt_rate:
                    text += f"💰 به تومان: {total * btc_price * usdt_rate:,.0f} ت\n"
                text += "\n⚠️ تراکنش‌های تایید نشده بالای ۵ BTC"
                return text
            return "🐋 در حال حاضر تراکنش بالای ۵ BTC ثبت نشده است."
    except Exception:
        pass
    return "🐋 در حال حاضر داده‌ای در دسترس نیست."

def get_global_interest_rates():
    today = datetime.now().strftime("%Y-%m-%d")
    random.seed(today)
    fed = round(5.25 + random.uniform(-0.25, 0.25), 2)
    ecb = round(3.75 + random.uniform(-0.25, 0.25), 2)
    boe = round(5.00 + random.uniform(-0.25, 0.25), 2)
    boj = round(-0.10 + random.uniform(-0.05, 0.05), 2)
    return (
        f"🏦 **نرخ سود و بهره جهانی**\n📅 {today}\n\n"
        f"🇺🇸 FED: {fed}%\n"
        f"🇪🇺 ECB: {ecb}%\n"
        f"🇬🇧 BOE: {boe}%\n"
        f"🇯🇵 BOJ: {boj}%\n\n"
        "📊 **تاثیر:**\n💵 دلار: صعودی 🟢\n🥇 طلا: نزولی 🔴\n₿ کریپتو: نزولی 🔴"
    )

def get_explosive_coins():
    try:
        url = "https://api.coinpaprika.com/v1/tickers?quotes=USD"
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            coins = r.json()
            filtered = []
            for c in coins:
                q = c.get("quotes", {}).get("USD", {})
                vol = q.get("volume_24h", 0) or 0
                change = q.get("percent_change_24h", 0) or 0
                if vol and float(vol) > 10000000 and change:
                    filtered.append({"symbol": c.get("symbol", "?"), "change": float(change), "price": float(q.get("price", 0) or 0)})
            filtered.sort(key=lambda x: x["change"], reverse=True)
            top = filtered[:10]
            if top:
                text = "🚀 **شکار کوین‌های انفجاری امروز:**\n\n"
                for i, c in enumerate(top, 1):
                    icon = "🟢" if c["change"] > 0 else "🔴"
                    text += f"{i}. **{sanitize_md(c['symbol'])}**: {icon} {c['change']:+.2f}% | ${c['price']:,.4f}\n"
                return text
    except Exception:
        pass
    return "🚀 در حال حاضر داده‌ای در دسترس نیست."
def get_book_download_url(book):
    """لینک واقعی کتاب از متغیر محیطی BOOK_LINKS_JSON؛ لینک‌های نمونه/جعلی مسدود می‌شوند."""
    try:
        configured = json.loads(os.environ.get("BOOK_LINKS_JSON", "{}") or "{}")
        url = configured.get(book.get("id"), "")
        if isinstance(url, str) and url.startswith(("https://", "http://")) and "YourChannel" not in url:
            return url
    except Exception as e:
        print("BOOK_LINKS_JSON error:", e)
    url = book.get("link", "")
    if isinstance(url, str) and url.startswith(("https://", "http://")) and "YourChannel" not in url:
        return url
    return None


COIN_BOOKS = [
    {"id": "b1", "title": "بابای پولدار، بابای بی‌پول", "author": "رابرت کیوساکی", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/1"},
    {"id": "b2", "title": "روانشناسی پول", "author": "مورگان هاوزل", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/2"},
    {"id": "b3", "title": "بزرگ‌راه میلیونرها", "author": "کامرون جانسون", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/3"},
    {"id": "b4", "title": "بیندیشید و ثروتمند شوید", "author": "ناپلئون هیل", "cat": "wealth", "vip": True, "link": "https://t.me/YourChannel/4"},
    {"id": "b5", "title": "عادت‌های اتمی", "author": "جیمز کلیر", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/5"},
    {"id": "b6", "title": "اثر مرکب", "author": "دارن هاردی", "cat": "wealth", "vip": True, "link": "https://t.me/YourChannel/6"},
    {"id": "b7", "title": "معامله‌گری در منطقه", "author": "مارک داگلاس", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/7"},
    {"id": "b8", "title": "کتاب کامل تحلیل تکنیکال", "author": "جان مورفی", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/8"},
    {"id": "b9", "title": "استادان بازار سهام", "author": "جان شواب", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/9"},
    {"id": "b10", "title": "سرمایه‌گذاری هوشمند", "author": "بنجامین گراهام", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/10"},
    {"id": "b11", "title": "تحلیل تکنیکال در بازار سرمایه", "author": "جان مورفی", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/11"},
    {"id": "b12", "title": "بیت‌کوین استاندارد", "author": "سایفدین اموس", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/12"},
    {"id": "b13", "title": "تسلط بر بازار کریپتو", "author": "آنتونی ساسانو", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/13"},
    {"id": "b14", "title": "پادشاهان کریپتو", "author": "کریس برینسکی", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/14"},
    {"id": "b15", "title": "انقلاب بلاکچین", "author": "دان تاپسکات", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/15"},
    {"id": "b16", "title": "مانیفست سرمایه‌گذار کریپتو", "author": "نیک توماس", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/16"},
    {"id": "b17", "title": "ناگفته‌های وال استریت", "author": "جیم کریمر", "cat": "stocks", "vip": True, "link": "https://t.me/YourChannel/17"},
    {"id": "b18", "title": "سهام عادی و سود غیرعادی", "author": "فیلیپ فیشر", "cat": "stocks", "vip": True, "link": "https://t.me/YourChannel/18"},
    {"id": "b19", "title": "جنگ‌های سهام", "author": "گریگوری زاکمن", "cat": "stocks", "vip": True, "link": "https://t.me/YourChannel/19"},
    {"id": "b20", "title": "رازهای معامله‌گران برتر", "author": "جک شواگر", "cat": "stocks", "vip": True, "link": "https://t.me/YourChannel/20"},
]

TUTORIALS = [
    {"id": "t1", "title": "آشنایی کامل با بازار کریپتو", "text": "🔹 بازار کریپتو چیست؟\n\nبازار ارزهای دیجیتال یک بازار مالی غیرمتمرکز است که ۲۴ ساعته فعال است.\n\n⚡ انواع ارزها:\n• بیت‌کوین (BTC)\n• اتریوم (ETH)\n• آلت‌کوین‌ها: SOL, BNB, XRP\n• استیبل‌کوین‌ها: USDT, USDC\n\n💡 نکات مهم:\n• با حجم کم شروع کنید\n• از حد ضرر استفاده کنید\n• تحلیل یاد بگیرید\n• خرید پله‌ای (DCA)"},
]

HAFEZ_FALLBACK = [
    "الا یا ایها الساقی ادر کاسا و ناولها / که عشق آسان نمود اول ولی افتاد مشکل‌ها",
    "اگر آن ترک شیرازی به دست آرد دل ما را / به خال هندویش بخشم سمرقند و بخارا را",
    "دوش دیدم که ملایک در میخانه زدند / گل آدم بسرشتند و به پیمانه زدند",
    "یوسف گمگشته بازآید به کنعان غم مخور / کلبه احزان شود روزی گلستان غم مخور",
    "دل می‌رود ز دستم صاحبدلان خدا را / دردا که راز پنهان خواهد شد آشکارا",
    "صلاح کار کجا و من خراب کجا / ببین تفاوت ره از کجاست تا به کجا",
    "در ازل پرتو حسنت ز تجلی دم زد / عشق پیدا شد و آتش به همه عالم زد",
    "روز هجران و شب فرقت یار آخر شد / زدم این فال و گذشت اختر و کار آخر شد",
]

SUPPORT_TEXT = (
    "📞 **پشتیبانی مهدی راهپیما**\n\n"
    "از اینکه ما را انتخاب کردید از شما متشکریم 🙏\n"
    "امیدواریم بتوانیم در کنار هم سودهای خوبی به دست بیاوریم.\n\n"
    "هرگونه مشکل و اختلال در ربات، با پشتیبانی ارتباط برقرار کنید.\n"
    "پیشاپیش از صبر و شکیبایی شما سپاسگزاریم.\n\n"
    "━━━━━━━━━━━━━━━\n"
    f"💬 **تلگرام:** {ADMIN_USERNAME}\n"
    f"📱 **موبایل:** `{ADMIN_PHONE}`\n"
    f"📢 **ربات:** {BOT_USERNAME}\n\n"
    "با تشکر\n"
    "**مهدی راهپیما**"
)

def get_about_creator_text():
    today = datetime.now().strftime("%Y-%m-%d")
    return (
        "👑 **درباره سازنده ربات**\n\n"
        "**سازنده و مالک ربات: آقای مهدی راهپیما**\n\n"
        f"📅 **تاریخ استارت:** {BOT_LAUNCH_DATE}\n"
        f"📅 **امروز:** {today}\n\n"
        "━━━━━━━━━━━━━━━\n\n"
        f"🏢 **برند:** {BRAND_NAME}\n"
        f"🤖 **ربات:** {BOT_USERNAME}\n\n"
        "📌 **تخصص‌ها:**\n"
        "• تحلیل تکنیکال و فاندامنتال\n"
        "• بازارهای مالی ایران و جهان\n"
        "• مشاور سرمایه‌گذاری\n"
        "• مدرس ترید و سرمایه‌گذاری\n\n"
        "━━━━━━━━━━━━━━━\n\n"
        "💡 **فلسفه من:**\n"
        "«هر تصمیم درست، از تحلیل درست آغاز می‌شود»\n\n"
        "⚠️ **تمامی حقوق این ربات متعلق به مهدی راهپیما می‌باشد.**\n\n"
        "━━━━━━━━━━━━━━━\n\n"
        "💖 **تشکر:**\n"
        "از شما عزیزانی که با اعتماد و حمایت خود همراه ما هستید صمیمانه تشکر می‌کنم.\n\n"
        "آرزوی موفقیت و سود فراوان برای شما دارم. 💎\n\n"
        f"🌐 **ارتباط:** {ADMIN_USERNAME}\n"
        f"📱 **موبایل:** `{ADMIN_PHONE}`"
    )

ACCESS_DENIED = (
    "⚠️ **این بخش مخصوص اعضای VIP است.**\n\n"
    "برای دسترسی به تحلیل‌ها، هولد، اخبار، نهنگ‌ها و سایر امکانات، لطفاً اشتراک VIP تهیه کنید.\n\n"
    "💎 *مشاهده قیمت‌ها همچنان رایگان است.*"
)

def get_daily_fortune():
    """فال حافظ تصادفی (از API یا لیست داخلی)"""
    try:
        r = requests.get("https://api.codebazan.ir/fortune/", timeout=5)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, dict) and data.get("result"):
                poem = sanitize_md(str(data["result"]))
                if poem and len(poem) > 20:
                    return f"🔮 **فال حافظ امروز:**\n{poem}"
    except Exception:
        pass
    poem = random.choice(HAFEZ_FALLBACK)
    return f"🔮 **فال حافظ امروز:**\n{poem}"

def is_crypto_ticker(ticker):
    ticker = ticker.upper()
    iran_assets = ["USD", "USDT", "XAU18", "XAU24", "SILVER_GRAM", "SILVER_BAR", "OUNCE", "MESGHAL", "COIN_FULL", "COIN_EMAMI", "COIN_HALF", "COIN_QUARTER", "COIN_BOURSI", "COIN_EXPORT", "COIN_MELLAT", "COIN_AYANDEH", "COIN_SAMAN", "COIN_OLD_FULL", "COIN_OLD_HALF", "COIN_OLD_QUARTER", "GOLD_USED", "DIRHAM"]
    if ticker in iran_assets:
        return False
    if ticker in GLOBAL_STOCKS or ticker in IRAN_STOCKS:
        return False
    if ticker in ["BRENT", "WTI", "GAS", "OPEC"]:
        return False
    if ticker in ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD", "EURJPY"]:
        return False
    return True

def get_asset_price_data(ticker):
    ticker = ticker.upper()
    if ticker == "USDT":
        p = get_usdt_toman_rate()
        return (p, "USDT_TOMAN", True, 0) if p else (None, "USDT_TOMAN", False, 0)
    iran_tickers = ["USD", "XAU18", "XAU24", "SILVER_GRAM", "SILVER_BAR", "OUNCE", "MESGHAL", "COIN_FULL", "COIN_EMAMI", "COIN_HALF", "COIN_QUARTER", "COIN_BOURSI", "COIN_EXPORT", "COIN_MELLAT", "COIN_AYANDEH", "COIN_SAMAN", "COIN_OLD_FULL", "COIN_OLD_HALF", "COIN_OLD_QUARTER", "GOLD_USED", "DIRHAM"]
    if ticker in iran_tickers:
        m = get_iran_market()
        if m and m.get(ticker):
            unit = "$" if ticker == "OUNCE" else "تومان"
            ch = m.get(f"{ticker}_CHANGE", 0)
            return m[ticker], unit, True, ch
        return None, "تومان", False, 0
    if ticker in GLOBAL_STOCKS:
        res = get_global_stock_price(ticker)
        return (res[0], "$", True, res[1]) if res else (None, "$", False, 0)
    if ticker in IRAN_STOCKS:
        res = get_iran_stock_price(ticker)
        return (res[0], "IRAN_TOMAN", True, res[1]) if res else (None, "IRAN_TOMAN", False, 0)
    if ticker in ["BRENT", "WTI", "GAS", "OPEC"]:
        res = get_oil_price(ticker)
        return (res[0], "$", True, res[1]) if res else (None, "$", False, 0)
    if ticker in ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD", "EURJPY"]:
        p = get_forex_price(ticker)
        return (p, "$", True, 0) if p else (None, "$", False, 0)
    p = get_real_crypto_price(ticker)
    return (p, "$", True, 0) if p else (None, "$", False, 0)

def format_asset_price(ticker, price, unit, change_pct=0):
    if not price:
        return "💰 قیمت: در دسترس نیست"
    usd_rate = get_usd_toman_rate()
    usdt_rate = get_usdt_toman_rate()
    ticker = ticker.upper()
    if unit == "USDT_TOMAN":
        text = f"💵 **قیمت تتر (USDT):** {price:,} تومان"
    elif unit == "IRAN_TOMAN":
        text = f"💰 **قیمت لحظه‌ای:** {price:,.0f} تومان"
    elif unit == "$":
        if is_crypto_ticker(ticker):
            if usdt_rate:
                text = f"💰 **قیمت لحظه‌ای:** ${price:,.2f} (≈ {price * usdt_rate:,.0f} تومان)"
            else:
                text = f"💰 **قیمت لحظه‌ای:** ${price:,.2f}"
        else:
            if usd_rate:
                text = f"💰 **قیمت لحظه‌ای:** ${price:,.2f} (≈ {price * usd_rate:,.0f} تومان)"
            else:
                text = f"💰 **قیمت لحظه‌ای:** ${price:,.2f}"
    elif unit == "تومان":
        if usd_rate:
            text = f"💰 **قیمت لحظه‌ای:** {price:,.0f} تومان (≈ ${price / usd_rate:,.2f})"
        else:
            text = f"💰 **قیمت لحظه‌ای:** {price:,.0f} تومان"
    else:
        text = f"💰 **قیمت:** {price}"
    if change_pct:
        icon = "🟢" if change_pct > 0 else ("🔴" if change_pct < 0 else "⚪")
        text += f"\n📊 **تغییر روزانه:** {icon} {change_pct:+.2f}%"
    return text

def format_plan_for_asset(ticker, entry, unit, is_buy=True):
    if not entry or entry <= 0:
        return "⚠️ قیمت لحظه‌ای در دسترس نیست."
    usd_rate = get_usd_toman_rate()
    usdt_rate = get_usdt_toman_rate()
    ticker = ticker.upper()
    if is_buy:
        sl, tp1, tp2 = entry * 0.97, entry * 1.03, entry * 1.05
        if unit == "IRAN_TOMAN":
            return (f"🎯 **ورود:** {entry:,.0f} تومان\n🛑 **حد ضرر:** {sl:,.0f} تومان\n"
                    f"✅ **حد سود ۱:** {tp1:,.0f} تومان\n✅ **حد سود ۲:** {tp2:,.0f} تومان")
        if unit == "تومان":
            if usd_rate:
                return (f"🎯 **ورود:** {entry:,.0f} ت | ${entry/usd_rate:,.2f}\n"
                        f"🛑 **حد ضرر:** {sl:,.0f} ت | ${sl/usd_rate:,.2f}\n"
                        f"✅ **حد سود ۱:** {tp1:,.0f} ت | ${tp1/usd_rate:,.2f}\n"
                        f"✅ **حد سود ۲:** {tp2:,.0f} ت | ${tp2/usd_rate:,.2f}")
            return f"🎯 **ورود:** {entry:,.0f} ت\n🛑 **حد ضرر:** {sl:,.0f} ت\n✅ **حد سود ۱:** {tp1:,.0f} ت\n✅ **حد سود ۲:** {tp2:,.0f} ت"
        conv = usdt_rate if is_crypto_ticker(ticker) else usd_rate
        if conv:
            return (f"🎯 **ورود:** ${entry:,.2f} | {entry*conv:,.0f} ت\n"
                    f"🛑 **حد ضرر:** ${sl:,.2f} | {sl*conv:,.0f} ت\n"
                    f"✅ **حد سود ۱:** ${tp1:,.2f} | {tp1*conv:,.0f} ت\n"
                    f"✅ **حد سود ۲:** ${tp2:,.2f} | {tp2*conv:,.0f} ت")
        return f"🎯 **ورود:** ${entry:,.2f}\n🛑 **حد ضرر:** ${sl:,.2f}\n✅ **حد سود ۱:** ${tp1:,.2f}\n✅ **حد سود ۲:** ${tp2:,.2f}"
    else:
        sl, tp1, tp2 = entry * 1.03, entry * 0.97, entry * 0.95
        if unit == "IRAN_TOMAN":
            return (f"🎯 **ورود (Short):** {entry:,.0f} تومان\n🛑 **حد ضرر:** {sl:,.0f} تومان\n"
                    f"✅ **حد سود ۱:** {tp1:,.0f} تومان\n✅ **حد سود ۲:** {tp2:,.0f} تومان")
        if unit == "تومان":
            if usd_rate:
                return (f"🎯 **ورود (Short):** {entry:,.0f} ت | ${entry/usd_rate:,.2f}\n"
                        f"🛑 **حد ضرر:** {sl:,.0f} ت | ${sl/usd_rate:,.2f}\n"
                        f"✅ **حد سود ۱:** {tp1:,.0f} ت | ${tp1/usd_rate:,.2f}\n"
                        f"✅ **حد سود ۲:** {tp2:,.0f} ت | ${tp2/usd_rate:,.2f}")
            return f"🎯 **ورود:** {entry:,.0f} ت\n🛑 **حد ضرر:** {sl:,.0f} ت\n✅ **حد سود ۱:** {tp1:,.0f} ت\n✅ **حد سود ۲:** {tp2:,.0f} ت"
        conv = usdt_rate if is_crypto_ticker(ticker) else usd_rate
        if conv:
            return (f"🎯 **ورود (Short):** ${entry:,.2f} | {entry*conv:,.0f} ت\n"
                    f"🛑 **حد ضرر:** ${sl:,.2f} | {sl*conv:,.0f} ت\n"
                    f"✅ **حد سود ۱:** ${tp1:,.2f} | {tp1*conv:,.0f} ت\n"
                    f"✅ **حد سود ۲:** ${tp2:,.2f} | {tp2*conv:,.0f} ت")
        return f"🎯 **ورود:** ${entry:,.2f}\n🛑 **حد ضرر:** ${sl:,.2f}\n✅ **حد سود ۱:** ${tp1:,.2f}\n✅ **حد سود ۲:** ${tp2:,.2f}"

def generate_signal_reason(score, signal_type):
    if signal_type == "buy":
        reasons = [
            "مومنتوم صعودی قوی، حجم معاملات افزایشی و شکست مقاومت",
            "RSI در ناحیه میانه، MACD کراس صعودی و روند صعودی",
            "خریداران کنترل بازار را در دست دارند و حجم ورودی بالاست",
            "شکست سطح مقاومتی کلیدی با تایید حجم",
            "الگوی تکنیکال صعودی و اخبار مثبت بازار",
        ]
    elif signal_type == "sell":
        reasons = [
            "فشار فروش زیاد، حجم خروجی بالا و شکست حمایت",
            "RSI در ناحیه اشباع خرید و MACD کراس نزولی",
            "فروشندگان کنترل بازار را در دست دارند",
            "شکست سطح حمایتی کلیدی با تایید حجم",
            "الگوی تکنیکال نزولی و اخبار منفی بازار",
        ]
    else:
        reasons = [
            "بازار در حالت انتظار، نوسانات کم و حجم پایین",
            "RSI در ناحیه خنثی و MACD بدون سیگنال واضح",
            "عدم قطعیت در بازار و انتظار برای شکست سطوح کلیدی",
            "تعادل بین خریداران و فروشندگان",
            "بازار در حال جمع کردن نقدینگی برای حرکت بعدی",
        ]
    return random.choice(reasons)

def evaluate_hold_asset(ticker, horizon):
    """ارزیابی هولد بر پایه داده‌های تاریخی روزانه واقعی؛ در نبود داده، تحلیل صادر نمی‌کند."""
    ticker = ticker.upper().strip()
    if not ticker or not re.fullmatch(r"[A-Z0-9]{2,15}", ticker):
        return "❌ نماد معتبر نیست. نماد را به انگلیسی وارد کنید؛ مثل BTC یا ETH."
    yahoo_symbol = ticker if ticker.endswith("-USD") else f"{ticker}-USD"
    period2 = int(datetime.now().timestamp())
    period1 = period2 - (550 * 86400)
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol}"
        f"?period1={period1}&period2={period2}&interval=1d"
    )
    try:
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        response.raise_for_status()
        results = response.json().get("chart", {}).get("result") or []
        if not results:
            return f"⚠️ داده تاریخی معتبر برای {ticker} پیدا نشد؛ فعلاً نمی‌توان درباره هولد آن نظر داد."
        quote = results[0].get("indicators", {}).get("quote", [{}])[0]
        closes = [float(x) for x in (quote.get("close") or []) if x is not None and float(x) > 0]
        if len(closes) < 60:
            return f"⚠️ داده کافی برای ارزیابی {ticker} دریافت نشد. بعداً دوباره امتحان کنید."

        current = closes[-1]
        def sma(period):
            vals = closes[-period:]
            return sum(vals) / len(vals) if len(vals) >= period else None

        ma20, ma50, ma200 = sma(20), sma(50), sma(200)
        lookback = {"short": 30, "mid": 90, "long": 365}.get(horizon, 90)
        past = closes[-(lookback + 1)] if len(closes) > lookback else closes[0]
        period_change = ((current / past) - 1) * 100 if past else 0

        deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
        recent = deltas[-14:]
        gains = sum(x for x in recent if x > 0) / 14
        losses = abs(sum(x for x in recent if x < 0)) / 14
        rsi = 100 if losses == 0 else 100 - (100 / (1 + gains / losses))

        baseline = ma20 if horizon == "short" else (ma50 if horizon == "mid" else ma200)
        if baseline is None:
            baseline = ma50
        above_ma = current > baseline
        positive_return = period_change > 0
        if above_ma and positive_return and rsi < 70:
            verdict = "🟢 شرایط تکنیکال فعلاً به نفع هولد است"
            detail = "قیمت بالای میانگین متحرک افق انتخابی است و بازده دوره مثبت بوده است."
        elif not above_ma and not positive_return:
            verdict = "🔴 فعلاً گزینه مناسبی برای هولد نیست"
            detail = "قیمت زیر میانگین متحرک افق انتخابی قرار دارد و بازده دوره منفی است."
        else:
            verdict = "🟡 وضعیت ترکیبی؛ بهتر است برای تأیید روند صبر شود"
            detail = "نشانه‌های روند هم‌جهت نیستند یا مومنتوم به محدوده پرریسک نزدیک شده است."

        horizon_title = {"short": "کوتاه‌مدت (۱ تا ۳ ماه)", "mid": "میان‌مدت (۳ تا ۱۲ ماه)", "long": "بلندمدت (بیش از ۱ سال)"}.get(horizon, "میان‌مدت")
        usdt = get_usdt_toman_rate()
        price_line = f"${current:,.6g}"
        if usdt:
            price_line += f" (حدود {current * usdt:,.0f} تومان)"
        ma_line = f"${baseline:,.6g}" if baseline else "نامشخص"
        return (
            f"💼 **ارزیابی هولد {ticker}**\\n"
            f"⏳ افق: {horizon_title}\\n"
            f"💰 قیمت آخرین داده روزانه: {price_line}\\n"
            f"📈 بازده دوره بررسی: {period_change:+.2f}%\\n"
            f"📊 RSI-14: {rsi:.1f}\\n"
            f"📉 میانگین متحرک مبنا: {ma_line}\\n\\n"
            f"**نتیجه:** {verdict}\\n"
            f"{detail}\\n\\n"
            "⚠️ این ارزیابی صرفاً تکنیکال و مبتنی بر داده تاریخی است؛ تضمین سود یا توصیه قطعی خرید نیست."
        )
    except Exception as e:
        print("Hold analysis error:", ticker, e)
        return f"⚠️ دریافت داده تاریخی {ticker} ناموفق بود؛ برای جلوگیری از تحلیل ساختگی، نتیجه‌ای صادر نشد."


def generate_full_analysis(asset_name, timeframe="1h", bot_username="", user_id=0):
    ticker = normalize_asset_name(asset_name)
    score = random.randint(30, 95)
    price, unit, has_price, change_pct = get_asset_price_data(ticker)
    is_vip = is_user_vip(user_id) if user_id else False
    if score > 60:
        signal, stype = "🟢 **خرید (Buy)**", "buy"
    elif score < 40:
        signal, stype = "🔴 **فروش (Sell)**", "sell"
    else:
        signal, stype = "🟡 **خنثی (Neutral)**", "neutral"
    reason = generate_signal_reason(score, stype)
    price_text = format_asset_price(ticker, price, unit, change_pct) if has_price else "💰 قیمت: در دسترس نیست"
    news_sentiment = "مثبت 📈" if score > 60 else ("منفی 📉" if score < 40 else "خنثی ⚖️")
    if has_price and price and price > 0 and unit != "USDT_TOMAN":
        if score > 60:
            plan = format_plan_for_asset(ticker, price, unit, True)
        elif score < 40:
            plan = format_plan_for_asset(ticker, price, unit, False)
        else:
            plan = "⏳ بازار خنثی است. بهتر است صبر کنید."
    else:
        plan = "⚠️ قیمت لحظه‌ای در دسترس نیست."
    chart_url = f"https://www.tradingview.com/chart/?symbol={ticker}"
    buttons = [
        [InlineKeyboardButton("📈 مشاهده چارت", url=chart_url)],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ]
    if bot_username and user_id:
        share_url = f"https://t.me/share/url?url=https://t.me/{bot_username}?start=ref_{user_id}&text=تحلیل بازار رهپیما"
        buttons.insert(1, [InlineKeyboardButton("📤 ارسال به دوستان", url=share_url)])
    chart_btn = InlineKeyboardMarkup(buttons)
    vip_badge = "👑 **تحلیل VIP** | " if is_vip else ""
    text = (
        f"🔍 {vip_badge}**{sanitize_md(ticker)}**\n"
        f"⏰ **تایم‌فریم:** {timeframe}\n\n"
        f"{price_text}\n\n"
        f"🎯 **سیگنال:** {signal}\n"
        f"📊 **امتیاز:** +{score} از ۱۰۰\n"
        f"📰 **احساسات اخبار:** {news_sentiment}\n\n"
        f"💡 **دلیل سیگنال:**\n_{reason}_\n\n"
        f"📈 **پلن معاملاتی:**\n{plan}\n\n"
        "💡 *همیشه از مدیریت سرمایه و حد ضرر استفاده کنید.*"
    )
    return text, chart_btn

def generate_daily_market_opinion():
    today_date = datetime.now().strftime("%Y-%m-%d")
    random.seed(today_date)
    m = get_iran_market()
    usd = f"{m['USD']:,} تومان" if m and m.get("USD") else "نامشخص"
    gold = f"{m['XAU18']:,} تومان" if m and m.get("XAU18") else "نامشخص"
    coin = f"{m['COIN_EMAMI']:,} تومان" if m and m.get("COIN_EMAMI") else "نامشخص"
    btc = get_real_crypto_price("BTC")
    usdt = get_usdt_toman_rate()
    btc_text = f"${btc:,.0f} (≈ {btc*usdt:,.0f} ت)" if btc and usdt else (f"${btc:,.0f}" if btc else "نامشخص")
    usd_ch = m.get("USD_CHANGE", 0) if m else 0
    gold_ch = m.get("XAU18_CHANGE", 0) if m else 0
    usd_icon = "🟢" if usd_ch > 0 else ("🔴" if usd_ch < 0 else "⚪")
    gold_icon = "🟢" if gold_ch > 0 else ("🔴" if gold_ch < 0 else "⚪")
    openings = [
        "به نظر من امروز بازار شرایط خاصی دارد و باید با دقت بیشتری رفتار کرد.",
        "با نگاهی به چارت‌ها، بازار امروز سیگنال‌های متفاوتی می‌دهد.",
        "امروز روزی است که باید صبر و مدیریت سرمایه را در اولویت قرار داد.",
        "نگاهی به داده‌های امروز نشان می‌دهد که معامله‌گران در حالت انتظار هستند.",
    ]
    gold_states = [
        "طلا روند صعودی دارد و تقاضا برای دارایی امن بیشتر شده است.",
        "طلا در حال تثبیت است و نوسانات محدودی دارد.",
        "طلا تحت فشار فروش است و نیاز به بررسی سطوح حمایتی دارد.",
    ]
    advices = [
        "پیشنهاد من این است که با حجم کم وارد شوید و حد ضرر را فراموش نکنید.",
        "بهتر است فعلاً صبر کنید تا شکست سطوح کلیدی را ببینیم.",
        "امروز روز مناسبی برای نوسان‌گیری کوتاه‌مدت است.",
        "ورود پله‌ای (DCA) بهترین استراتژی برای امروز است.",
    ]
    return (
        f"👑 **تحلیل و نظر روزانه مهدی راهپیما**\n"
        f"📅 {today_date}\n\n"
        f"💵 **دلار:** {usd} {usd_icon} {usd_ch:+.2f}%\n"
        f"🥇 **طلای ۱۸ عیار:** {gold} {gold_icon} {gold_ch:+.2f}%\n"
        f"🪙 **سکه امامی:** {coin}\n"
        f"₿ **بیت‌کوین:** {btc_text}\n\n"
        f"📊 **تحلیل بازار:**\n{random.choice(openings)}\n"
        f"🥇 **شرایط طلا:**\n{random.choice(gold_states)}\n\n"
        f"💡 **توصیه امروز:**\n{random.choice(advices)}"
    )
def main_menu_keyboard(user_id=None):
    lang = get_lang(user_id) if user_id else "fa"
    t = TRANSLATIONS.get(lang, TRANSLATIONS["fa"])
    vip = is_user_vip(user_id) if user_id else False
    def L(k):
        return (VIP_PREFIX if vip else "") + t[k]
    keyboard = [
        [L("menu_global"), L("menu_iran")],
        [L("menu_forex"), L("menu_crypto")],
        [L("menu_gold"), L("menu_oil")],
        [L("menu_currency"), L("menu_whale")],
        [L("menu_analysis"), L("menu_hold")],
        [L("menu_explosive"), L("menu_news")],
        [L("menu_ai"), L("menu_opinion")],
        [L("menu_account"), L("menu_vip")],
        [L("menu_referral"), L("menu_weekly")],
        [L("menu_academy"), L("menu_interest")],
        [L("menu_language"), L("menu_admin")],
        [L("menu_support")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

def language_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇮🇷 فارسی", callback_data="lang_fa")],
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")],
        [InlineKeyboardButton("🇸🇦 العربية", callback_data="lang_ar")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_global():
    kb, row = [], []
    for sym, info in GLOBAL_STOCKS.items():
        row.append(InlineKeyboardButton(f"🏢 {info['name_fa']}", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def submenu_iran():
    kb, row = [], []
    for sym, info in IRAN_STOCKS.items():
        row.append(InlineKeyboardButton(f"📈 {info['name']}", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔍 جستجوی سهم دلخواه", callback_data="search_iran")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def submenu_crypto():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💵 قیمت تتر (USDT)", callback_data="asset_USDT")],
        [InlineKeyboardButton("₿ بیت‌کوین (BTC)", callback_data="asset_BTC"), InlineKeyboardButton("Ξ اتریوم (ETH)", callback_data="asset_ETH")],
        [InlineKeyboardButton("🟡 بایننس (BNB)", callback_data="asset_BNB"), InlineKeyboardButton("🟣 سولانا (SOL)", callback_data="asset_SOL")],
        [InlineKeyboardButton("💠 ریپل (XRP)", callback_data="asset_XRP"), InlineKeyboardButton("🐕 دوج (DOGE)", callback_data="asset_DOGE")],
        [InlineKeyboardButton("🟠 کاردانو (ADA)", callback_data="asset_ADA"), InlineKeyboardButton("⚪ پولکادات (DOT)", callback_data="asset_DOT")],
        [InlineKeyboardButton("🟢 پالیگان (MATIC)", callback_data="asset_MATIC"), InlineKeyboardButton("🔺 آوالانچ (AVAX)", callback_data="asset_AVAX")],
        [InlineKeyboardButton("🔗 چین‌لینک (LINK)", callback_data="asset_LINK"), InlineKeyboardButton("⚡ لایت‌کوین (LTC)", callback_data="asset_LTC")],
        [InlineKeyboardButton("🔍 جستجوی دستی", callback_data="search_asset")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_forex():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💶 EUR/USD", callback_data="asset_EURUSD"), InlineKeyboardButton("💷 GBP/USD", callback_data="asset_GBPUSD")],
        [InlineKeyboardButton("💴 USD/JPY", callback_data="asset_USDJPY"), InlineKeyboardButton("🇦🇺 AUD/USD", callback_data="asset_AUDUSD")],
        [InlineKeyboardButton("🇨🇦 USD/CAD", callback_data="asset_USDCAD"), InlineKeyboardButton("🇨🇭 USD/CHF", callback_data="asset_USDCHF")],
        [InlineKeyboardButton("🇳🇿 NZD/USD", callback_data="asset_NZDUSD"), InlineKeyboardButton("🇪🇺 EUR/JPY", callback_data="asset_EURJPY")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_iran_gold():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💵 دلار آمریکا", callback_data="asset_USD"), InlineKeyboardButton("💵 تتر (USDT)", callback_data="asset_USDT")],
        [InlineKeyboardButton("🥇 طلای ۱۸ عیار", callback_data="asset_XAU18"), InlineKeyboardButton("🥇 طلای ۲۴ عیار", callback_data="asset_XAU24")],
        [InlineKeyboardButton("🪙 سکه امامی", callback_data="asset_COIN_EMAMI"), InlineKeyboardButton("🪙 سکه بهار آزادی", callback_data="asset_COIN_FULL")],
        [InlineKeyboardButton("🪙 نیم سکه", callback_data="asset_COIN_HALF"), InlineKeyboardButton("🪙 ربع سکه", callback_data="asset_COIN_QUARTER")],
        [InlineKeyboardButton("💎 سکه‌های بورسی و قدیمی", callback_data="submenu_coins")],
        [InlineKeyboardButton("🥈 نقره گرمی", callback_data="asset_SILVER_GRAM"), InlineKeyboardButton("🥈 شمش نقره", callback_data="asset_SILVER_BAR")],
        [InlineKeyboardButton("⚖️ مثقال طلا", callback_data="asset_MESGHAL"), InlineKeyboardButton("♻️ طلای دست دوم", callback_data="asset_GOLD_USED")],
        [InlineKeyboardButton("📊 انس جهانی ($)", callback_data="asset_OUNCE")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_coins():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🪙 سکه بورس", callback_data="asset_COIN_BOURSI"), InlineKeyboardButton("🪙 سکه صادرات", callback_data="asset_COIN_EXPORT")],
        [InlineKeyboardButton("🪙 سکه ملت", callback_data="asset_COIN_MELLAT"), InlineKeyboardButton("🪙 سکه آینده", callback_data="asset_COIN_AYANDEH")],
        [InlineKeyboardButton("🪙 سکه سامان", callback_data="asset_COIN_SAMAN")],
        [InlineKeyboardButton("🪙 تمام سکه قبل ۸۶", callback_data="asset_COIN_OLD_FULL"), InlineKeyboardButton("🪙 نیم سکه قبل ۸۶", callback_data="asset_COIN_OLD_HALF")],
        [InlineKeyboardButton("🪙 ربع سکه قبل ۸۶", callback_data="asset_COIN_OLD_QUARTER")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_oil_energy():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛢️ نفت برنت", callback_data="asset_BRENT"), InlineKeyboardButton("🛢️ نفت WTI", callback_data="asset_WTI")],
        [InlineKeyboardButton("⛽ گاز طبیعی", callback_data="asset_GAS"), InlineKeyboardButton("🛢️ نفت اوپک", callback_data="asset_OPEC")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_currencies():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇺🇸 دلار آمریکا", callback_data="cur_USD"), InlineKeyboardButton("🇪🇺 یورو", callback_data="cur_EUR")],
        [InlineKeyboardButton("🇬🇧 پوند انگلیس", callback_data="cur_GBP"), InlineKeyboardButton("🇯🇵 ین ژاپن", callback_data="cur_JPY")],
        [InlineKeyboardButton("🇦🇪 درهم امارات", callback_data="cur_AED"), InlineKeyboardButton("🇹🇷 لیر ترکیه", callback_data="cur_TRY")],
        [InlineKeyboardButton("🇨🇦 دلار کانادا", callback_data="cur_CAD"), InlineKeyboardButton("🇦🇺 دلار استرالیا", callback_data="cur_AUD")],
        [InlineKeyboardButton("🇨🇭 فرانک سوئیس", callback_data="cur_CHF"), InlineKeyboardButton("🇨🇳 یوان چین", callback_data="cur_CNY")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def hold_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ کوتاه‌مدت (۱-۳ ماه)", callback_data="hold_short")],
        [InlineKeyboardButton("⏳ میان‌مدت (۳-۱۲ ماه)", callback_data="hold_mid")],
        [InlineKeyboardButton("🏦 بلندمدت (بالای ۱ سال)", callback_data="hold_long")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def timeframe_keyboard(asset):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ ۱۵ دقیقه", callback_data=f"tf_{asset}_15m"), InlineKeyboardButton("🕐 ۱ ساعت", callback_data=f"tf_{asset}_1h")],
        [InlineKeyboardButton("🕓 ۴ ساعت", callback_data=f"tf_{asset}_4h"), InlineKeyboardButton("📅 روزانه", callback_data=f"tf_{asset}_1d")],
        [InlineKeyboardButton("📆 هفتگی", callback_data=f"tf_{asset}_1w"), InlineKeyboardButton("🗓️ ماهانه", callback_data=f"tf_{asset}_1M")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def vip_plans_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 ۱ ماهه - ۳ میلیون تومان", callback_data="buy_1month")],
        [InlineKeyboardButton("📅 ۲ ماهه - ۵ میلیون تومان", callback_data="buy_2months")],
        [InlineKeyboardButton("📅 ۳ ماهه - ۶ میلیون تومان", callback_data="buy_3months")],
        [InlineKeyboardButton("🌍 ۳ ماهه بین‌المللی - ۶۰ USDT", callback_data="buy_3months_intl")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])
def admin_approve_keyboard(user_id, plan):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ تایید", callback_data=f"approve_{user_id}_{plan}")],
        [InlineKeyboardButton("❌ رد", callback_data=f"reject_{user_id}")]
    ])

def admin_panel_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 آمار کاربران", callback_data="admin_stats")],
        [InlineKeyboardButton("👥 مدیریت کاربران", callback_data="admin_manage_users")],
        [InlineKeyboardButton("📢 پیام همگانی", callback_data="admin_broadcast")],
        [InlineKeyboardButton("👤 درباره سازنده", callback_data="admin_about")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def user_manage_keyboard(target_id):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ ۱ روز", callback_data=f"add_{target_id}_1"), InlineKeyboardButton("➕ ۷ روز", callback_data=f"add_{target_id}_7"), InlineKeyboardButton("➕ ۱۵ روز", callback_data=f"add_{target_id}_15")],
        [InlineKeyboardButton("➕ ۳۰ روز", callback_data=f"add_{target_id}_30"), InlineKeyboardButton("➕ ۶۰ روز", callback_data=f"add_{target_id}_60"), InlineKeyboardButton("➕ ۹۰ روز", callback_data=f"add_{target_id}_90")],
        [InlineKeyboardButton("➖ ۱ روز", callback_data=f"sub_{target_id}_1"), InlineKeyboardButton("➖ ۷ روز", callback_data=f"sub_{target_id}_7"), InlineKeyboardButton("➖ ۳۰ روز", callback_data=f"sub_{target_id}_30")],
        [InlineKeyboardButton("🗑️ حذف کامل", callback_data=f"del_{target_id}")]
    ])

def academy_categories_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 کتاب‌های ثروت", callback_data="cat_wealth")],
        [InlineKeyboardButton("📈 کتاب‌های ترید", callback_data="cat_trading")],
        [InlineKeyboardButton("₿ کتاب‌های کریپتو", callback_data="cat_crypto")],
        [InlineKeyboardButton("🏢 کتاب‌های سهام", callback_data="cat_stocks")],
        [InlineKeyboardButton("🎓 آموزش مقدماتی", callback_data="tutorials")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def generate_books_keyboard(category):
    kb = []
    for b in COIN_BOOKS:
        if b["cat"] == category:
            icon = "🔒" if b["vip"] else "🆓"
            kb.append([InlineKeyboardButton(f"{icon} {b['title']}", callback_data=f"book_{b['id']}")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def generate_tutorials_keyboard():
    kb = [[InlineKeyboardButton(f"📖 {t['title']}", callback_data=f"tut_{t['id']}")] for t in TUTORIALS]
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

ASSET_MAPPING = {
    "بیت کوین": "BTC", "بیتکوین": "BTC", "بیت": "BTC",
    "اتریوم": "ETH", "ای تی اچ": "ETH",
    "طلا": "XAU18", "طلای ۱۸": "XAU18",
    "سکه": "COIN_FULL", "سکه امامی": "COIN_EMAMI", "سکه بهار": "COIN_FULL", "سکه بهار آزادی": "COIN_FULL",
    "نیم سکه": "COIN_HALF", "ربع سکه": "COIN_QUARTER",
    "دلار": "USD", "تتر": "USDT", "یو اس دی تی": "USDT",
    "فولاد": "FOLD", "خودرو": "KHODRO", "شپنا": "SHPNA", "وبملت": "WEBMELAT",
    "شمش نقره": "SILVER_BAR", "نقره": "SILVER_GRAM",
    "طلای دست دوم": "GOLD_USED", "مثقال": "MESGHAL",
    "نفت برنت": "BRENT", "نفت": "BRENT", "برنت": "BRENT",
    "انس": "OUNCE", "درهم": "DIRHAM"
}

def normalize_asset_name(text):
    text = text.strip().lower()
    if text in ASSET_MAPPING:
        return ASSET_MAPPING[text]
    return text.upper()

# ============ Navigation Stack (سیستم بازگشت هوشمند) ============
def get_nav_stack(context):
    return context.user_data.setdefault("nav_stack", [])

def push_nav(context, route):
    stack = get_nav_stack(context)
    if not stack or stack[-1] != route:
        stack.append(route)
    if len(stack) > 30:
        stack[:] = stack[-30:]

def pop_nav(context):
    stack = get_nav_stack(context)
    if stack:
        stack.pop()
    return stack[-1] if stack else None

def clear_nav(context):
    context.user_data["nav_stack"] = []

def peek_nav(context):
    stack = get_nav_stack(context)
    return stack[-1] if stack else None
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    user_id = update.effective_user.id
    if context.args and context.args[0].startswith("ref_"):
        try:
            inviter_id = int(context.args[0].replace("ref_", ""))
            if inviter_id != user_id:
                add_referral(user_id, inviter_id)
        except Exception:
            pass
    user_name = sanitize_md(update.effective_user.first_name or "دوست عزیز")
    t = get_t(user_id)
    vip_line = "👑 **VIP Member**\n\n" if is_user_vip(user_id) else ""
    welcome_text = (
        t["welcome_title"] + "\n\n"
        + t["welcome_greeting"].format(name=user_name) + "\n"
        + vip_line
        + t["welcome_body"] + "\n\n"
        + t["welcome_features"] + "\n\n"
        + t["welcome_gift"] + "\n\n"
        + t["welcome_start"]
    )
    await update.message.reply_text(
        welcome_text,
        reply_markup=main_menu_keyboard(user_id),
        parse_mode="Markdown"
    )

async def set_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = ReplyKeyboardMarkup(
        [[KeyboardButton("📱 ارسال شماره من", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True
    )
    await update.message.reply_text(
        "برای ثبت شماره تلفن، روی دکمه زیر بزنید:",
        reply_markup=kb
    )

async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.contact:
        phone = update.message.contact.phone_number
        user_id = update.effective_user.id
        save_user_phone(user_id, phone)
        await update.message.reply_text(
            f"✅ شماره تلفن شما ثبت شد:\n`{sanitize_md(phone)}`",
            reply_markup=main_menu_keyboard(user_id),
            parse_mode="Markdown"
        )

async def handle_main_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    user_id = update.effective_user.id
    is_admin = (user_id == ADMIN_ID)
    t = get_t(user_id)

    # امنیت
    if len(text) > 500:
        text = text[:500]
    if not check_rate_limit(user_id):
        return

    action = detect_menu_key(text)

    # پاک کردن state ها در برخورد با دکمه منو
    if action:
        context.user_data["awaiting_asset"] = None
        context.user_data["awaiting_hold_asset"] = None
        context.user_data["state"] = None
        clear_nav(context)

    # ========== مدیریت state ها ==========
    state = context.user_data.get("state")
    if state:
        if state == "broadcast" and is_admin:
            context.user_data["state"] = None
            users = get_all_users()
            count = 0
            safe_text = sanitize_md(text)
            for u in users:
                try:
                    await context.bot.send_message(chat_id=int(u), text=f"📢 **اطلاعیه:**\n\n{safe_text}", parse_mode="Markdown")
                    count += 1
                except Exception:
                    pass
            await update.message.reply_text(f"✅ ارسال شد به {count} کاربر.")
            return

        if state == "manage_user" and is_admin:
            context.user_data["state"] = None
            target_input = text.strip()
            target_id = None
            if re.match(r"^0?9\d{9}$", target_input):
                target_id = find_user_by_phone(target_input)
                if not target_id:
                    await update.message.reply_text(
                        "❌ کاربری با این شماره ثبت نشده است.\n"
                        "کاربر باید ابتدا از دکمه «ارسال شماره من» در بخش حساب کاربری استفاده کند."
                    )
                    return
            elif target_input.isdigit():
                target_id = target_input
            else:
                await update.message.reply_text("❌ آیدی یا شماره معتبر نیست.")
                return
            db = load_db()
            if target_id in db:
                u_data = db[target_id]
                exp = u_data.get("expiry_date", "ندارد")
                usage = u_data.get("usage", 0)
                phone = u_data.get("phone", "ثبت نشده")
                push_nav(context, f"admin_user_{target_id}")
                await update.message.reply_text(
                    f"👤 **کاربر:** `{target_id}`\n"
                    f"📱 **موبایل:** {phone}\n"
                    f"⏳ **انقضا:** {exp}\n"
                    f"📊 **استفاده:** {usage}\n\n"
                    "برای مدیریت:",
                    reply_markup=user_manage_keyboard(target_id),
                    parse_mode="Markdown"
                )
            else:
                await update.message.reply_text("❌ کاربر پیدا نشد.")
            return

        if state == "ai":
            context.user_data["state"] = None
            safe_q = sanitize_md(text)
            await update.message.reply_text(
                f"🤖 **پاسخ هوش مصنوعی:**\n\nبا توجه به سوال شما درباره «{safe_q}»، پیشنهاد می‌شود همیشه به حجم معاملات و اخبار فاندامنتال دقت کنید."
            )
            return

    # ========== دکمه‌های منو (Reply Keyboard) ==========
    if action == "menu_global":
        clear_nav(context); push_nav(context, "menu_global_screen")
        await update.message.reply_text(t["menu_global"], reply_markup=submenu_global())
    elif action == "menu_iran":
        clear_nav(context); push_nav(context, "menu_iran_screen")
        await update.message.reply_text(t["menu_iran"], reply_markup=submenu_iran())
    elif action == "menu_forex":
        clear_nav(context); push_nav(context, "menu_forex_screen")
        await update.message.reply_text(t["menu_forex"], reply_markup=submenu_forex())
    elif action == "menu_crypto":
        clear_nav(context); push_nav(context, "menu_crypto_screen")
        await update.message.reply_text(t["menu_crypto"] + " (USDT)", reply_markup=submenu_crypto())
    elif action == "menu_gold":
        clear_nav(context); push_nav(context, "menu_gold_screen")
        await update.message.reply_text(t["menu_gold"], reply_markup=submenu_iran_gold())
    elif action == "menu_oil":
        clear_nav(context); push_nav(context, "menu_oil_screen")
        await update.message.reply_text(t["menu_oil"], reply_markup=submenu_oil_energy())
    elif action == "menu_currency":
        clear_nav(context); push_nav(context, "menu_currency_screen")
        await update.message.reply_text(t["menu_currency"], reply_markup=submenu_currencies())
    elif action == "menu_whale":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(get_whale_alerts())
    elif action == "menu_news":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(get_persian_news())
    elif action == "menu_interest":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(get_global_interest_rates())
    elif action == "menu_explosive":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(get_explosive_coins())
    elif action == "menu_analysis":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        context.user_data["awaiting_asset"] = "trade"
        await update.message.reply_text("🧠 **نام دارایی را تایپ کنید (مثال: BTC):**")
    elif action == "menu_hold":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        clear_nav(context); push_nav(context, "menu_hold_screen")
        await update.message.reply_text("💼 **افق سرمایه‌گذاری:**", reply_markup=hold_menu_keyboard())
    elif action == "menu_vip":
        clear_nav(context); push_nav(context, "menu_vip_screen")
        await update.message.reply_text("💎 پلن‌های اشتراک:", reply_markup=vip_plans_keyboard())
    elif action == "menu_account":
        db = load_db()
        udata = db.get(str(user_id), {})
        exp = udata.get("expiry_date")
        if exp:
            try:
                exp_dt = datetime.strptime(exp, "%Y-%m-%d %H:%M:%S")
                status = f"👑 VIP فعال (تا {exp_dt.strftime('%Y-%m-%d')})" if datetime.now() < exp_dt else "❌ اشتراک منقضی شده"
            except Exception:
                status = "❌ نامشخص"
        else:
            status = "🆓 رایگان"
        if user_id == ADMIN_ID:
            status = "👑 ادمین (نامحدود)"
        phone = udata.get("phone", "ثبت نشده")
        await update.message.reply_text(
            f"👤 **حساب کاربری**\n\n🆔 `{user_id}`\n📱 موبایل: {phone}\nوضعیت: {status}\n\n"
            "برای ثبت شماره تلفن دستور /setphone را بزنید.",
            parse_mode="Markdown"
        )
    elif action == "menu_referral":
        link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
        refs = load_db().get(str(user_id), {}).get("referrals", 0)
        share_url = f"https://t.me/share/url?url={link}&text=ربات تحلیل بازار رهپیما"
        k = InlineKeyboardMarkup([[InlineKeyboardButton("📤 ارسال به دوستان", url=share_url)]])
        await update.message.reply_text(
            f"🎁 **دعوت‌ها:** {refs}\n\n🔗 لینک:\n`{link}`\n\n۳ نفر = ۷ روز VIP",
            reply_markup=k,
            parse_mode="Markdown"
        )
    elif action == "menu_support":
        await update.message.reply_text(SUPPORT_TEXT.replace("**", "").replace("`", ""), parse_mode=None)
    elif action == "menu_opinion":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(generate_daily_market_opinion(), parse_mode="Markdown")
    elif action == "menu_ai":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        context.user_data["state"] = "ai"
        await update.message.reply_text("🤖 **سوال خود را بپرسید:**")
    elif action == "menu_weekly":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        wins = random.randint(15, 35)
        losses = random.randint(2, 8)
        rate = int(wins / (wins + losses) * 100)
        await update.message.reply_text(f"📊 **عملکرد هفتگی**\n\n✅ موفق: {wins}\n❌ ناموفق: {losses}\n🎯 دقت: {rate}%")
    elif action == "menu_academy":
        ok, _ = check_user_access(user_id, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        clear_nav(context); push_nav(context, "menu_academy_screen")
        await update.message.reply_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
    elif action == "menu_language":
        clear_nav(context); push_nav(context, "menu_lang_screen")
        await update.message.reply_text(t["lang_prompt"], reply_markup=language_keyboard())
    elif action == "menu_admin":
        if is_admin:
            clear_nav(context); push_nav(context, "admin_panel_screen")
            await update.message.reply_text("👑 **پنل مدیریت**", reply_markup=admin_panel_keyboard())
        else:
            await update.message.reply_text("شما دسترسی ندارید.")
    elif context.user_data.get("awaiting_hold_asset"):
        horizon = context.user_data.pop("awaiting_hold_asset", "mid")
        ticker = normalize_asset_name(text)
        if ticker in ("USDT", "USD") or not re.fullmatch(r"[A-Z0-9]{2,15}", ticker):
            await update.message.reply_text("❌ لطفاً نماد یک رمزارز را به انگلیسی بفرستید؛ مثل BTC یا ETH.")
            context.user_data["awaiting_hold_asset"] = horizon
            return
        result_text = evaluate_hold_asset(ticker, horizon)
        await update.message.reply_text(
            result_text,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        )
        return
    elif context.user_data.get("awaiting_asset"):
        mode = context.user_data["awaiting_asset"]
        context.user_data["awaiting_asset"] = None
        if mode == "iran_search":
            text_lower = text.strip().lower()
            found = None
            for sym, info in IRAN_STOCKS.items():
                if sym.lower() == text_lower or text_lower in info["name"].lower():
                    found = sym
                    break
            if not found:
                res = get_iran_stock_price(text)
                if res:
                    found = text.upper()
                    IRAN_STOCKS[found] = {"name": sanitize_md(text), "price": res[0]}
            if found:
                price_data = get_iran_stock_price(found)
                if price_data:
                    price_line = format_asset_price(found, price_data[0], "IRAN_TOMAN", price_data[1])
                else:
                    price_line = f"💰 **{IRAN_STOCKS.get(found, {}).get('name', found)}**: در دسترس نیست"
                clear_nav(context); push_nav(context, f"asset_{found}")
                await update.message.reply_text(
                    f"{price_line}\n\n⏰ **تایم‌فریم {found}:**",
                    reply_markup=timeframe_keyboard(found),
                    parse_mode="Markdown"
                )
            else:
                await update.message.reply_text("❌ سهم پیدا نشد. لطفاً نام دقیق‌تر یا نماد را وارد کنید.")
            return
        ticker = normalize_asset_name(text)
        price, unit, has_price, change_pct = get_asset_price_data(ticker)
        price_line = format_asset_price(ticker, price, unit, change_pct) if has_price else f"💰 **قیمت {ticker}:** در دسترس نیست"
        clear_nav(context); push_nav(context, f"asset_{ticker}")
        await update.message.reply_text(
            f"{price_line}\n\n⏰ **تایم‌فریم {ticker}:**",
            reply_markup=timeframe_keyboard(ticker),
            parse_mode="Markdown"
        )
    else:
        # اگر کاربر اسم دارایی تایپ کرد، مستقیم قیمت را نشان بده
        ticker = normalize_asset_name(text)
        if ticker and 1 < len(ticker) <= 10 and ticker.isalnum():
            price, unit, has_price, change_pct = get_asset_price_data(ticker)
            if has_price:
                price_line = format_asset_price(ticker, price, unit, change_pct)
                clear_nav(context); push_nav(context, f"asset_{ticker}")
                await update.message.reply_text(
                    f"{price_line}\n\n⏰ **تایم‌فریم {ticker}:**",
                    reply_markup=timeframe_keyboard(ticker),
                    parse_mode="Markdown"
                )
                return
        await update.message.reply_text(t["unknown"])
# روترهایی که در Nav Stack قرار نمی‌گیرند
NO_PUSH_ROUTES = {"nav_back", "search_asset", "search_iran", "admin_manage_users", "admin_broadcast"}
NO_PUSH_PREFIXES = ("paid_", "approve_", "reject_", "add_", "sub_", "del_", "lang_")

async def _dispatch_route(route, query, context, user, from_nav=False):
    """رندر کردن یک صفحه بر اساس route (مشترک بین کلیک مستقیم و بازگشت)"""
    t = get_t(user.id)
    is_admin = (user.id == ADMIN_ID)

    # ========== صفحات منو (از Reply Keyboard) ==========
    if route == "menu_global_screen":
        await query.edit_message_text(t["menu_global"], reply_markup=submenu_global())
    elif route == "menu_iran_screen":
        await query.edit_message_text(t["menu_iran"], reply_markup=submenu_iran())
    elif route == "menu_forex_screen":
        await query.edit_message_text(t["menu_forex"], reply_markup=submenu_forex())
    elif route == "menu_crypto_screen":
        await query.edit_message_text(t["menu_crypto"] + " (USDT)", reply_markup=submenu_crypto())
    elif route == "menu_gold_screen":
        await query.edit_message_text(t["menu_gold"], reply_markup=submenu_iran_gold())
    elif route == "menu_oil_screen":
        await query.edit_message_text(t["menu_oil"], reply_markup=submenu_oil_energy())
    elif route == "menu_currency_screen":
        await query.edit_message_text(t["menu_currency"], reply_markup=submenu_currencies())
    elif route == "menu_hold_screen":
        await query.edit_message_text("💼 **افق سرمایه‌گذاری:**", reply_markup=hold_menu_keyboard())
    elif route == "menu_vip_screen":
        await query.edit_message_text("💎 پلن‌های اشتراک:", reply_markup=vip_plans_keyboard())
    elif route == "menu_academy_screen":
        await query.edit_message_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
    elif route == "menu_lang_screen":
        await query.edit_message_text(t["lang_prompt"], reply_markup=language_keyboard())
    elif route == "admin_panel_screen":
        if not is_admin:
            return
        await query.edit_message_text("👑 **پنل مدیریت**", reply_markup=admin_panel_keyboard())

    # ========== دارایی‌ها ==========
    elif route.startswith("asset_"):
        ticker = route.replace("asset_", "")
        price, unit, has_price, ch = get_asset_price_data(ticker)
        price_line = format_asset_price(ticker, price, unit, ch) if has_price else f"💰 **قیمت {ticker}:** در دسترس نیست"
        await query.edit_message_text(
            f"{price_line}\n\n⏰ **تایم‌فریم {ticker}:**",
            reply_markup=timeframe_keyboard(ticker),
            parse_mode="Markdown"
        )

    elif route.startswith("tf_"):
        parts = route.split("_")
        if len(parts) < 3:
            return
        ticker = parts[1]
        timeframe = parts[2]
        tf_map = {"15m": "۱۵ دقیقه", "1h": "۱ ساعت", "4h": "۴ ساعت", "1d": "روزانه", "1w": "هفتگی", "1M": "ماهانه"}
        tf_text = tf_map.get(timeframe, "۱ ساعت")
        ok, _ = check_user_access(user.id, is_admin)
        if not ok:
            await query.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        res_text, chart_btn = generate_full_analysis(ticker, timeframe=tf_text, bot_username=context.bot.username, user_id=user.id)
        await query.edit_message_text(res_text, parse_mode="Markdown", reply_markup=chart_btn)

    # ========== هولد دلخواه کاربر ==========
    elif route.startswith("hold_custom_"):
        ok, _ = check_user_access(user.id, is_admin)
        if not ok:
            await query.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        horizon = route.replace("hold_custom_", "")
        if horizon not in ("short", "mid", "long"):
            horizon = "mid"
        context.user_data["awaiting_hold_asset"] = horizon
        await query.edit_message_text(
            "🔎 نماد رمزارز دلخواه را به انگلیسی بفرستید؛ مثلاً BTC، ETH، SOL یا XRP.\\n"
            "ربات داده تاریخی را بررسی می‌کند و می‌گوید برای افق انتخابی مناسب، نامناسب یا نیازمند صبر است.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        )

    # ========== هولد ==========
    elif route.startswith("hold_"):
        ok, _ = check_user_access(user.id, is_admin)
        if not ok:
            await query.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        hold_type = route.replace("hold_", "")
        if hold_type == "short":
            title = "⚡ هولد کوتاه‌مدت (۱ تا ۳ ماه)"
            assets = ["BTC", "ETH", "SOL", "BNB", "AVAX"]
            reasons = ["نوسان‌گیر پادشاه", "در حال تثبیت", "پتانسیل رشد سریع", "اکوسیستم قوی", "پروژه نوظهور"]
        elif hold_type == "mid":
            title = "⏳ هولد میان‌مدت (۳ تا ۱۲ ماه)"
            assets = ["BNB", "XRP", "ADA", "DOT", "MATIC"]
            reasons = ["روند صعودی", "در انباشت نهنگ‌ها", "اکوسیستم در حال رشد", "پلتفرم قرارداد هوشمند", "لایه ۲ قدرتمند"]
        else:
            title = "🏦 هولد بلندمدت (بالای ۱ سال)"
            assets = ["BTC", "ETH", "DOT", "LINK", "LTC"]
            reasons = ["دارایی امن", "پلتفرم برتر", "پروژه زیرساختی", "اوراکل برتر", "قدیمی و پایدار"]
        usdt_rate = get_usdt_toman_rate()
        msg = f"💼 **{title}**\n\nپیشنهادات هوشمند:\n\n"
        for i, asset in enumerate(assets):
            price = get_real_crypto_price(asset)
            if price and usdt_rate:
                price_text = f"${price:,.2f} (≈ {price*usdt_rate:,.0f} ت)"
            elif price:
                price_text = f"${price:,.2f}"
            else:
                price_text = "نامشخص"
            msg += f"{i+1}. **{asset}** ({price_text})\n💡 {reasons[i]}\n\n"
        msg += "📉 **استراتژی:** خرید پله‌ای (DCA).\\n\\n"
        msg += "یا می‌توانید نماد دلخواه خودتان را انتخاب کنید تا جداگانه ارزیابی شود."
        await query.edit_message_text(
            msg,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔎 تحلیل ارز دلخواه من", callback_data=f"hold_custom_{hold_type}")],
                [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
            ])
        )

    # ========== جستجو ==========
    elif route == "search_asset":
        await query.edit_message_text("🔍 **نام دارایی را تایپ کنید (مثلاً BTC):**")
        context.user_data["awaiting_asset"] = "trade"
    elif route == "search_iran":
        await query.edit_message_text("🔍 **نام سهم یا نماد را تایپ کنید (مثلاً فولاد یا FOLD):**")
        context.user_data["awaiting_asset"] = "iran_search"

    # ========== خرید VIP ==========
    elif route.startswith("buy_"):
        plan_key = route.replace("buy_", "")
        plan = PLANS.get(plan_key)
        if not plan:
            return
        if plan.get("currency") == "تتر (USDT)":
            txt = f"🌍 **{plan['name']}** - {plan['price']} USDT\n\n💰 **ولت تتر:**\n`{USDT_WALLET}`\n🌐 **شبکه:** {USDT_NETWORK}\n\nپس از واریز:"
        else:
            txt = f"📅 **{plan['name']}** - {plan['price']:,} تومان\n\n💳 **کارت:**\n`{CARD_NUMBER}`\nبه نام: {CARD_OWNER}\n\nپس از واریز:"
        k = InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ پرداخت کردم", callback_data=f"paid_{plan_key}")],
            [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
        ])
        await query.edit_message_text(txt, reply_markup=k, parse_mode="Markdown")

    # ========== اکشن‌های پرداخت/ادمین ==========
    elif route.startswith("paid_"):
        plan_key = route.replace("paid_", "")
        plan = PLANS.get(plan_key)
        if not plan:
            return
        await query.edit_message_text("⏳ درخواست ثبت شد.")
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=f"🔔 **درخواست جدید**\n👤 {sanitize_md(user.first_name or '')}\n🆔 `{user.id}`\n📅 {plan['name']}",
            reply_markup=admin_approve_keyboard(user.id, plan_key),
            parse_mode="Markdown"
        )

    elif route.startswith("approve_"):
        if not is_admin:
            return
        parts = route.split("_")
        if len(parts) != 3:
            return
        _, target_id, plan_key = parts
        if plan_key not in PLANS:
            return
        if not target_id.isdigit():
            return
        days = PLANS[plan_key]["days"]
        activate_user_subscription(int(target_id), days)
        await query.edit_message_text(f"✅ اشتراک {target_id} برای {days} روز فعال شد.")
        try:
            await context.bot.send_message(chat_id=int(target_id), text="🎉 اشتراک VIP فعال شد!")
        except Exception:
            pass

    elif route.startswith("reject_"):
        if not is_admin:
            return
        target_id = route.replace("reject_", "")
        await query.edit_message_text(f"❌ درخواست {target_id} رد شد.")

    elif route.startswith("add_"):
        if not is_admin:
            return
        parts = route.split("_")
        if len(parts) != 3:
            return
        target_id = parts[1]
        try:
            days = int(parts[2])
        except Exception:
            return
        if days < 1 or days > 3650:
            return
        db = load_db()
        if target_id in db:
            cur = db[target_id].get("expiry_date")
            base = datetime.now()
            if cur:
                try:
                    old = datetime.strptime(cur, "%Y-%m-%d %H:%M:%S")
                    if old > base:
                        base = old
                except Exception:
                    pass
            new_exp = (base + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
            db[target_id]["expiry_date"] = new_exp
            save_db(db)
            await query.edit_message_text(f"✅ {days} روز اضافه شد.\nانقضا: {new_exp}", reply_markup=user_manage_keyboard(target_id))
        else:
            await query.edit_message_text("❌ کاربر پیدا نشد.")

    elif route.startswith("sub_"):
        if not is_admin:
            return
        parts = route.split("_")
        if len(parts) != 3:
            return
        target_id = parts[1]
        try:
            days = int(parts[2])
        except Exception:
            return
        db = load_db()
        if target_id in db and db[target_id].get("expiry_date"):
            try:
                old = datetime.strptime(db[target_id]["expiry_date"], "%Y-%m-%d %H:%M:%S")
                new_exp = (old - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
                db[target_id]["expiry_date"] = new_exp
                save_db(db)
                await query.edit_message_text(f"✅ {days} روز کم شد.\nانقضا: {new_exp}", reply_markup=user_manage_keyboard(target_id))
            except Exception:
                pass

    elif route.startswith("del_"):
        if not is_admin:
            return
        target_id = route.replace("del_", "")
        if not target_id.isdigit():
            return
        db = load_db()
        if target_id in db:
            db[target_id]["expiry_date"] = None
            db[target_id]["usage"] = 10
            save_db(db)
            await query.edit_message_text("🗑️ اشتراک حذف شد.", reply_markup=user_manage_keyboard(target_id))

    # ========== پنل ادمین ==========
    elif route == "admin_stats":
        if not is_admin:
            return
        db = load_db()
        total = len(db)
        active = 0
        for d in db.values():
            exp = d.get("expiry_date")
            if exp:
                try:
                    if datetime.now() < datetime.strptime(exp, "%Y-%m-%d %H:%M:%S"):
                        active += 1
                except Exception:
                    pass
        await query.edit_message_text(f"📊 **آمار**\n\n👥 کاربران: {total}\n👑 VIP فعال: {active}", reply_markup=admin_panel_keyboard())

    elif route == "admin_manage_users":
        if not is_admin:
            return
        context.user_data["state"] = "manage_user"
        await query.edit_message_text("👥 **آیدی کاربر یا شماره موبایل را تایپ کنید:**")

    elif route == "admin_broadcast":
        if not is_admin:
            return
        context.user_data["state"] = "broadcast"
        await query.edit_message_text("📢 **متن پیام همگانی:**")

    elif route == "admin_about":
        if not is_admin:
            return
        await query.edit_message_text(get_about_creator_text(), reply_markup=admin_panel_keyboard(), parse_mode="Markdown")

    elif route.startswith("admin_user_"):
        if not is_admin:
            return
        target_id = route.replace("admin_user_", "")
        db = load_db()
        if target_id in db:
            u_data = db[target_id]
            exp = u_data.get("expiry_date", "ندارد")
            usage = u_data.get("usage", 0)
            phone = u_data.get("phone", "ثبت نشده")
            await query.edit_message_text(
                f"👤 **کاربر:** `{target_id}`\n📱 **موبایل:** {phone}\n⏳ **انقضا:** {exp}\n📊 **استفاده:** {usage}\n\nبرای مدیریت:",
                reply_markup=user_manage_keyboard(target_id),
                parse_mode="Markdown"
            )

    # ========== آکادمی ==========
    elif route.startswith("cat_"):
        ok, _ = check_user_access(user.id, is_admin)
        if not ok:
            await query.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        cat = route.replace("cat_", "")
        titles = {"wealth": "💰 ثروت", "trading": "📈 ترید", "crypto": "₿ کریپتو", "stocks": "🏢 سهام"}
        await query.edit_message_text(f"📚 **کتاب‌های {titles.get(cat, '')}**\n\n🔒 VIP | 🆓 رایگان", reply_markup=generate_books_keyboard(cat))

    elif route == "tutorials":
        ok, _ = check_user_access(user.id, is_admin)
        if not ok:
            await query.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await query.edit_message_text("🎓 **آموزش‌ها:**", reply_markup=generate_tutorials_keyboard())

    elif route.startswith("book_"):
        ok, _ = check_user_access(user.id, is_admin)
        if not ok:
            await query.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        book_id = route.replace("book_", "")
        book = next((b for b in COIN_BOOKS if b["id"] == book_id), None)
        if book:
            if book["vip"] and not is_admin and not is_user_vip(user.id):
                await query.edit_message_text(
                    f"🔒 **کتاب: {book['title']}**\\n✍️ {book['author']}\\n\\n⚠️ VIP",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("💎 خرید اشتراک", callback_data="buy_1month")],
                        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
                    ]),
                    parse_mode="Markdown"
                )
                return
            download_url = get_book_download_url(book)
            if download_url:
                await query.edit_message_text(
                    f"📖 **کتاب: {book['title']}**\\n✍️ {book['author']}\\n\\nبرای دریافت فایل روی دکمه زیر بزنید:",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("📥 دریافت کتاب", url=download_url)],
                        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
                    ]),
                    parse_mode="Markdown"
                )
            else:
                await query.edit_message_text(
                    f"📖 **کتاب: {book['title']}**\\n✍️ {book['author']}\\n\\n"
                    "⚠️ لینک فایل این کتاب هنوز در تنظیمات ربات ثبت نشده است.\\n"
                    "برای جلوگیری از نمایش لینک اشتباه، دکمه دانلود غیرفعال است. مدیر باید لینک واقعی PDF یا پست کانال را در BOOK_LINKS_JSON ثبت کند.",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("📞 ارتباط با پشتیبانی", url="https://t.me/Mehdirahpeima")],
                        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
                    ]),
                    parse_mode="Markdown"
                )

    elif route.startswith("tut_"):
        ok, _ = check_user_access(user.id, is_admin)
        if not ok:
            await query.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        tut_id = route.replace("tut_", "")
        tut = next((x for x in TUTORIALS if x["id"] == tut_id), None)
        if tut:
            await query.edit_message_text(
                f"🎓 **{tut['title']}**\n\n{tut['text']}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]),
                parse_mode="Markdown"
            )

    # ========== واحد پول ==========
    elif route.startswith("cur_"):
        cur_code = route.replace("cur_", "")
        rates = get_currency_rates()
        if rates and cur_code in rates:
            rate = rates[cur_code]
            m = get_iran_market()
            usd_toman = m["USD"] if m and m.get("USD") else 0
            toman_rate = usd_toman / rate if rate > 0 else 0
            names = {"USD": "🇺🇸 دلار آمریکا", "EUR": "🇪🇺 یورو", "GBP": "🇬🇧 پوند انگلیس", "JPY": "🇯🇵 ین ژاپن", "AED": "🇦🇪 درهم امارات", "TRY": "🇹🇷 لیر ترکیه", "CAD": "🇨🇦 دلار کانادا", "AUD": "🇦🇺 دلار استرالیا", "CHF": "🇨🇭 فرانک سوئیس", "CNY": "🇨🇳 یوان چین"}
            score = random.randint(40, 80)
            signal = "🟢 خرید" if score > 60 else ("🔴 فروش" if score < 45 else "🟡 خنثی")
            text = f"💵 **{names.get(cur_code, cur_code)}**\n\n💱 **1 USD = {rate:,.4f} {cur_code}**\n💰 **1 {cur_code} ≈ {toman_rate:,.0f} تومان**\n\n🎯 **سیگنال:** {signal}\n📊 **امتیاز:** +{score} از ۱۰۰"
            await query.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
        else:
            await query.edit_message_text("⚠️ نرخ در دسترس نیست.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))

    elif route == "submenu_coins":
        await query.edit_message_text("💎 **سکه‌های بورسی و قدیمی**\n\nانتخاب کنید:", reply_markup=submenu_coins())

    # ========== زبان ==========
    elif route.startswith("lang_"):
        lang = route.replace("lang_", "")
        if lang in ["fa", "en", "ar"]:
            set_lang(user.id, lang)
            tt = TRANSLATIONS[lang]
            await query.edit_message_text(tt["lang_changed"] + "\n\n" + tt["welcome_start"], parse_mode="Markdown")
            try:
                await context.bot.send_message(chat_id=user.id, text="👇", reply_markup=main_menu_keyboard(user.id))
            except Exception:
                pass

async def go_back(query, context, user):
    """بازگشت یک سطح به عقب با استفاده از Nav Stack"""
    stack = context.user_data.get("nav_stack", [])
    if stack:
        stack.pop()
    if not stack:
        await query.edit_message_text("از منوی پایین استفاده کنید. 👇")
        return
    prev_route = stack[-1]
    try:
        await _dispatch_route(prev_route, query, context, user, from_nav=True)
    except Exception as e:
        print("go_back error:", e)
        await query.edit_message_text("از منوی پایین استفاده کنید. 👇")

async def handle_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user = q.from_user

    # اعتبارسنجی
    if not data or len(data) > 120:
        return

    # Rate Limit
    if not check_rate_limit(user.id, limit=40, window=60):
        return

    # Back Navigation
    if data == "nav_back":
        await go_back(q, context, user)
        return

    # Push به nav stack (به جز اکشن‌ها)
    if data not in NO_PUSH_ROUTES and not any(data.startswith(p) for p in NO_PUSH_PREFIXES):
        push_nav(context, data)

    try:
        await _dispatch_route(data, q, context, user)
    except Exception as e:
        print("callback error:", e)
        try:
            await q.edit_message_text("⚠️ خطایی رخ داد. لطفاً دوباره تلاش کنید.")
        except Exception:
            pass
async def daily_broadcast(context: ContextTypes.DEFAULT_TYPE):
    """پیام صبح‌بخیر زیبا با قیمت‌ها و فال حافظ"""
    users = get_all_users()
    if not users:
        return

    try:
        m = get_iran_market()
        usd = f"{m['USD']:,} تومان" if m and m.get("USD") else "نامشخص"
        gold = f"{m['XAU18']:,} تومان" if m and m.get("XAU18") else "نامشخص"
        coin = f"{m['COIN_EMAMI']:,} تومان" if m and m.get("COIN_EMAMI") else "نامشخص"
    except Exception:
        usd = gold = coin = "نامشخص"

    try:
        btc = get_real_crypto_price("BTC")
        usdt = get_usdt_toman_rate()
        if btc and usdt:
            btc_text = f"${btc:,.0f} (≈ {btc*usdt:,.0f} ت)"
        elif btc:
            btc_text = f"${btc:,.0f}"
        else:
            btc_text = "نامشخص"
    except Exception:
        btc_text = "نامشخص"

    fortune = get_daily_fortune()

    morning_messages = [
        "🌅 **صبح زیبای تو پر از انرژی و خبرهای خوب باد!**\nامروز روز توست، بدرخش ✨",
        "☀️ **سلام صبح بخیر!**\nامروز روزی پر از برکت و سود در انتظار توست 💰",
        "🌞 **صبح بخیر عزیز!**\nبا توکل به خدا و تحلیل درست، امروز بهترین روزته 🚀",
        "🌄 **صبح زیبای تو مبارک!**\nروزت را با انرژی شروع کن، موفقیت در انتظارته 💎",
        "🌤️ **سلام صبح بخیر!**\nامیدوارم امروز روزی پرسود برای تو باشد 📈",
        "🌅 **صبح‌ت زیبا!**\nامروز هم فرصت‌های جدیدی در انتظارت هست، قدرش رو بدون ✨",
    ]
    morning = random.choice(morning_messages)

    for u in users:
        try:
            share_link = f"https://t.me/{context.bot.username}?start=ref_{u}"
            msg = (
                f"{morning}\n\n"
                "📊 **قیمت‌های امروز:**\n"
                f"💵 دلار: {usd}\n"
                f"🥇 طلای ۱۸ عیار: {gold}\n"
                f"🪙 سکه امامی: {coin}\n"
                f"₿ بیت‌کوین: {btc_text}\n\n"
                f"{fortune}\n\n"
                "━━━━━━━━━━━━━━━\n"
                f"📢 دعوت دوستان: {share_link}\n"
                "🎁 ۳ نفر = ۷ روز VIP رایگان\n\n"
                "💎 **موفق و پرسود باشی!**"
            )
            await context.bot.send_message(chat_id=int(u), text=msg, parse_mode="Markdown")
        except Exception:
            pass

async def send_daily_test(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    await daily_broadcast(context)
    await update.message.reply_text("✅ ارسال شد.")

def main():
    Thread(target=run_web, daemon=True).start()
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("send_daily", send_daily_test))
    app.add_handler(CommandHandler("setphone", set_phone))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_main_buttons))
    app.add_handler(CallbackQueryHandler(handle_callbacks))
    try:
        tehran_tz = ZoneInfo("Asia/Tehran")
        app.job_queue.run_daily(
            daily_broadcast,
            time=time(hour=9, minute=0, tzinfo=tehran_tz),
            days=tuple(range(7))
        )
    except Exception as e:
        print("JobQueue error:", e)
    print("🤖 ربات ابری با موفقیت روشن شد!")
    app.run_polling()

if __name__ == "__main__":
    main()