
import os
import json
import logging
import requests
import base64
import uuid

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from threading import Thread, RLock

from flask import Flask, jsonify

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)

from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)

# ==========================================
# MR RAHPEIMA CAPITAL
# BOT VERSION 3.0
# ==========================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("MR_RAHPEIMA")

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ADMIN_ID = 6608071180

SUPPORT_USERNAME = "@Mehdirahpeima"
SUPPORT_PHONE = "09171997050"

CARD_NUMBER = "5859831222025123"
CARD_OWNER = "سعیده قریبی"

USDT_WALLET = "0xa3f8ec5d07f84e88838386942a38f36c93d20ec6"
USDT_NETWORK = "BSC (BEP20)"

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY", "").strip()
TWELVE_DATA_API_KEY = os.getenv("TWELVE_DATA_API_KEY", "").strip()
FMP_API_KEY = os.getenv("FMP_API_KEY", "").strip()

DB_FILE = os.getenv("DB_FILE", "users_db.json")

TEHRAN_TZ = ZoneInfo("Asia/Tehran")

FREE_QUOTA_LIMIT = 10
REFERRAL_TARGET = 5
REFERRAL_REWARD_DAYS = 7

VERSION = "3.0.0"

# ==========================================
# SUBSCRIPTION PLANS
# ==========================================

PLANS = {
    "1month": {
        "title": "اشتراک یک‌ماهه",
        "price": 3000000,
        "currency": "تومان",
        "days": 30
    },
    "2months": {
        "title": "اشتراک دوماهه",
        "price": 5000000,
        "currency": "تومان",
        "days": 60
    },
    "3months": {
        "title": "اشتراک سه‌ماهه",
        "price": 6000000,
        "currency": "تومان",
        "days": 90
    },
    "3months_intl": {
        "title": "اشتراک بین‌المللی",
        "price": 60,
        "currency": "USDT",
        "days": 90
    }
}

# ==========================================
# FLASK SERVER FOR RENDER
# ==========================================

web_app = Flask(__name__)

@web_app.route("/")
def home():
    return jsonify({
        "ok": True,
        "service": "MR RAHPEIMA CAPITAL",
        "status": "HEALTHY",
        "version": VERSION
    })

@web_app.route("/health")
def health():
    return jsonify({
        "ok": True,
        "status": "LIVE"
    })

def run_web():
    port = int(os.getenv("PORT", "8080"))
    web_app.run(
        host="0.0.0.0",
        port=port,
        debug=False,
        use_reloader=False
    )

# ==========================================
# DATABASE
# ==========================================

db_lock = RLock()

def load_db():
    with db_lock:
        if not os.path.exists(DB_FILE):
            return {}

        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)

            if not isinstance(data, dict):
                raise ValueError("Invalid database format")

            return data

        except Exception:
            logger.exception("Database could not be read")
            raise

def save_db(data):
    folder = os.path.dirname(DB_FILE)

    if folder:
        os.makedirs(folder, exist_ok=True)

    temp_path = DB_FILE + ".tmp"

    with db_lock:
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        os.replace(temp_path, DB_FILE)

def get_user(user_id):
    db = load_db()
    uid = str(user_id)

    if uid not in db:
        db[uid] = {
            "user_id": int(user_id),
            "first_name": "",
            "username": "",
            "usage": 0,
            "vip_until": None,
            "referrals": 0,
            "referred_by": None,
            "referral_rewarded_count": 0,
            "pending_payment": None,
            "payment_history": [],
            "created_at": datetime.now(TEHRAN_TZ).isoformat()
        }
        save_db(db)

    return db[uid]

def update_user(user_id, updates):
    db = load_db()
    uid = str(user_id)

    if uid not in db:
        get_user(user_id)
        db = load_db()

    db[uid].update(updates)
    save_db(db)
    return db[uid]

def get_all_users():
    return load_db()

# ==========================================
# VIP AND ACCESS CONTROL
# ==========================================

def is_vip_active(user):
    expiry = user.get("vip_until")

    if not expiry:
        return False

    try:
        expiry_date = datetime.fromisoformat(expiry)

        if expiry_date.tzinfo is None:
            expiry_date = expiry_date.replace(tzinfo=TEHRAN_TZ)

        return expiry_date > datetime.now(TEHRAN_TZ)

    except (ValueError, TypeError):
        return False

def activate_vip(user_id, days):
    db = load_db()
    uid = str(user_id)

    if uid not in db:
        return None

    now = datetime.now(TEHRAN_TZ)
    old_expiry = db[uid].get("vip_until")
    start = now

    if old_expiry:
        try:
            old_date = datetime.fromisoformat(old_expiry)

            if old_date.tzinfo is None:
                old_date = old_date.replace(tzinfo=TEHRAN_TZ)

            if old_date > now:
                start = old_date

        except (ValueError, TypeError):
            pass

    expiry = start + timedelta(days=days)

    db[uid]["vip_until"] = expiry.isoformat()
    save_db(db)

    return expiry

def check_access(user_id):
    if int(user_id) == ADMIN_ID:
        return True, "admin"

    user = get_user(user_id)

    if is_vip_active(user):
        return True, "vip"

    if user.get("usage", 0) >= FREE_QUOTA_LIMIT:
        return False, "quota_finished"

    user["usage"] = user.get("usage", 0) + 1
    update_user(user_id, {"usage": user["usage"]})

    return True, "free"

# ==========================================
# MAIN MENU
# ==========================================

MAIN_BUTTONS = [
    "🌍 بازارهای جهانی",
    "🇮🇷 بازارهای ایران",
    "₿ رمزارزها ۱ تا ۵۰۰",
    "💱 بازار فارکس",
    "🥇 طلا، نقره و انرژی",
    "🐋 رصد نهنگ‌ها",
    "🧠 تحلیل و سیگنال هوشمند",
    "💼 هولد و سرمایه‌گذاری",
    "📈 نمودار و تحلیل تصویری",
    "🔍 اسکن هوشمند روزانه",
    "📰 اخبار اقتصادی جهان",
    "🔮 نظر مهدی درباره بازار",
    "🤖 دستیار هوش مصنوعی",
    "🏦 نرخ بهره و اقتصاد جهانی",
    "📊 عملکرد هفتگی",
    "🎓 آکادمی و کتابخانه",
    "🔮 دنیای رازها و شگفتی‌ها",
    "📅 گزارش روزانه من",
    "💎 خرید اشتراک VIP",
    "🎁 دعوت دوستان",
    "👤 حساب کاربری من",
    "⚙️ مدیریت سیستم",
    "📞 پشتیبانی"
]

def main_keyboard():
    rows = []

    for i in range(0, len(MAIN_BUTTONS), 2):
        rows.append(MAIN_BUTTONS[i:i + 2])

    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True
    )

def back_keyboard():
    return ReplyKeyboardMarkup(
        [["🔙 بازگشت به منوی اصلی"]],
        resize_keyboard=True
    )

# ==========================================
# SUBMENUS
# ==========================================

SUBMENUS = {
    "🌍 بازارهای جهانی": [
        "📊 شاخص‌های جهانی",
        "🇺🇸 بورس آمریکا",
        "🇪🇺 بورس اروپا",
        "🇯🇵 بورس آسیا",
        "🍎 سهام اپل AAPL",
        "🪟 سهام مایکروسافت MSFT",
        "🚀 سهام انویدیا NVDA",
        "🚗 سهام تسلا TSLA",
        "🔍 جست‌وجوی سهام جهانی",
        "📰 اخبار شرکت‌های بزرگ"
    ],

    "🇮🇷 بازارهای ایران": [
        "📊 شاخص کل و هم‌وزن",
        "🏢 نمادهای بورس",
        "📈 فرابورس",
        "💰 صندوق‌های سرمایه‌گذاری",
        "🥇 صندوق‌های طلا",
        "🐋 ورود و خروج پول حقیقی",
        "💎 فرصت‌های بورس ایران",
        "🔍 جست‌وجوی نماد ایرانی",
        "📰 اطلاعیه‌ها و اخبار بورسی"
    ],

    "₿ رمزارزها ۱ تا ۵۰۰": [
        "🥇 ارزهای برتر بازار",
        "🔝 رتبه ۱ تا ۱۰۰",
        "📊 رتبه ۱۰۱ تا ۲۰۰",
        "📊 رتبه ۲۰۱ تا ۳۰۰",
        "📊 رتبه ۳۰۱ تا ۴۰۰",
        "📊 رتبه ۴۰۱ تا ۵۰۰",
        "🔍 جست‌وجوی رمزارز",
        "📈 بیشترین رشد",
        "📉 بیشترین افت",
        "🔥 ارزهای ترند",
        "🐋 جریان سرمایه رمزارزها"
    ],

    "💱 بازار فارکس": [
        "جفت‌ارزهای اصلی",
        "جفت‌ارزهای فرعی",
        "EUR/USD",
        "GBP/USD",
        "USD/JPY",
        "USD/CHF",
        "AUD/USD",
        "USD/CAD",
        "NZD/USD",
        "شاخص دلار DXY",
        "🔍 جست‌وجوی جفت‌ارز"
    ],

    "🥇 طلا، نقره و انرژی": [
        "طلای جهانی XAUUSD",
        "طلای ۱۸ عیار ایران",
        "سکه امامی",
        "سکه بهار آزادی",
        "آب‌شده",
        "نقره",
        "پلاتین",
        "مس",
        "نفت WTI",
        "نفت برنت",
        "گاز طبیعی"
    ],

    "🐋 رصد نهنگ‌ها": [
        "نهنگ‌های بیت‌کوین",
        "نهنگ‌های اتریوم",
        "انتقال به صرافی‌ها",
        "خروج از صرافی‌ها",
        "ورود و خروج سرمایه",
        "تغییر موجودی صرافی‌ها",
        "هشدار فعالیت غیرعادی"
    ],

    "🧠 تحلیل و سیگنال هوشمند": [
        "تحلیل سریع نماد",
        "تحلیل جامع تکنیکال",
        "تحلیل فاندامنتال و اخبار",
        "تحلیل ترکیبی هوش مصنوعی",
        "سیگنال BUY",
        "سیگنال SELL",
        "وضعیت NEUTRAL",
        "ورود پله‌ای",
        "میانگین ورود",
        "حد ضرر و سه حد سود",
        "تحلیل چندتایم‌فریمی",
        "نسبت سود به زیان",
        "شرایط ابطال سیگنال",
        "مقایسه چند نماد",
        "تاریخچه سیگنال‌ها"
    ],

    "💼 هولد و سرمایه‌گذاری": [
        "فرصت‌های کوتاه‌مدت",
        "فرصت‌های میان‌مدت",
        "فرصت‌های بلندمدت",
        "بهترین رمزارزها برای هولد",
        "سهام مناسب سرمایه‌گذاری",
        "بررسی بنیادی پروژه‌ها",
        "مدیریت سرمایه",
        "مقایسه دارایی‌ها"
    ],

    "📈 نمودار و تحلیل تصویری": [
        "📸 مشاهده نمودار لحظه‌ای",
        "📤 ارسال عکس چارت برای تحلیل AI",
        "₿ انتخاب نماد رمزارز",
        "🌍 انتخاب نماد جهانی",
        "🇮🇷 انتخاب نماد بورس ایران",
        "💱 انتخاب جفت‌ارز فارکس",
        "⏱️ انتخاب تایم‌فریم",
        "📚 راهنمای تحلیل تصویر"
    ],

    "🔍 اسکن هوشمند روزانه": [
        "بهترین فرصت‌های BUY",
        "بهترین فرصت‌های SELL",
        "ارزهای با حجم غیرعادی",
        "شکست حمایت و مقاومت",
        "روندهای قوی بازار",
        "فرصت‌های بورس ایران",
        "فرصت‌های سهام جهانی",
        "گزارش اسکن امروز"
    ],

    "📰 اخبار اقتصادی جهان": [
        "اخبار فوری بازار",
        "اخبار رمزارزها",
        "اخبار فارکس",
        "اخبار بورس ایران",
        "اخبار سهام جهانی",
        "اخبار طلا و نفت",
        "اخبار سیاسی و اقتصادی",
        "تقویم رویدادهای اقتصادی"
    ],

    "🏦 نرخ بهره و اقتصاد جهانی": [
        "نرخ بهره آمریکا",
        "نرخ بهره اروپا",
        "نرخ بهره انگلستان",
        "نرخ بهره ژاپن",
        "نرخ بهره کانادا",
        "نرخ بهره استرالیا",
        "تورم و CPI",
        "آمار اشتغال",
        "GDP کشورها",
        "تصمیم بانک‌های مرکزی"
    ],

    "🎓 آکادمی و کتابخانه": [
        "📚 کتابخانه ۲۰ عنوانی",
        "₿ آموزش رمزارز",
        "💱 آموزش فارکس",
        "📊 آموزش تحلیل تکنیکال",
        "📰 آموزش تحلیل فاندامنتال",
        "🧠 آموزش مدیریت سرمایه",
        "🔥 کتاب‌های انگیزشی",
        "🎯 مسیر یادگیری"
    ],

    "🔮 دنیای رازها و شگفتی‌ها": [
        "🔮 فال روزانه من",
        "✨ فال هفتگی",
        "🌙 پیام انگیزشی روز",
        "🎉 مناسبت‌های امروز"
    ],

    "📅 گزارش روزانه من": [
        "🥇 قیمت روز طلا",
        "💵 قیمت روز دلار",
        "₿ وضعیت بازار رمزارز",
        "🌍 خلاصه بازارهای جهانی",
        "📰 مهم‌ترین اخبار امروز",
        "🎉 مناسبت‌های امروز",
        "⚙️ تنظیم دریافت پیام روزانه"
    ],

    "💎 خرید اشتراک VIP": [
        "اشتراک یک‌ماهه",
        "اشتراک دوماهه",
        "اشتراک سه‌ماهه",
        "اشتراک بین‌المللی",
        "وضعیت اشتراک من",
        "راهنمای پرداخت"
    ],

    "👤 حساب کاربری من": [
        "مشاهده اطلاعات حساب",
        "وضعیت اشتراک VIP",
        "تعداد استفاده رایگان",
        "سوابق پرداخت",
        "کد دعوت من"
    ],

    "🎁 دعوت دوستان": [
        "لینک دعوت من",
        "تعداد دعوت‌های موفق",
        "جایزه دعوت دوستان"
    ],

    "📊 عملکرد هفتگی": [
        "گزارش سیگنال‌های هفته",
        "سیگنال‌های موفق",
        "سیگنال‌های ناموفق",
        "عملکرد هر بازار"
    ],

    "🔮 نظر مهدی درباره بازار": [
        "گزارش کلی بازار امروز",
        "روند بازار رمزارز",
        "روند بورس ایران",
        "روند بازار جهانی",
        "فرصت‌ها و ریسک‌های امروز"
    ],

    "🤖 دستیار هوش مصنوعی": [
        "پرسش درباره بازار",
        "توضیح یک اصطلاح مالی",
        "مقایسه دو دارایی",
        "آموزش تحلیل بازار"
    ],

    "⚙️ مدیریت سیستم": [
        "آمار کاربران",
        "درخواست‌های پرداخت",
        "مدیریت اشتراک‌ها",
        "ارسال پیام همگانی",
        "گزارش وضعیت سیستم"
    ],

    "📞 پشتیبانی": [
        "ارتباط با پشتیبانی",
        "راهنمای استفاده",
        "گزارش مشکل"
    ]
}

def submenu_keyboard(menu_name):
    items = SUBMENUS.get(menu_name, [])
    rows = [[item] for item in items]
    rows.append(["🔙 بازگشت به منوی اصلی"])

    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True
    )

# ==========================================
# TIMEFRAME OPTIONS
# ==========================================

TIMEFRAMES = {
    "۱۵ دقیقه": 15,
    "۱ ساعت": 60,
    "۴ ساعت": 240,
    "روزانه": 1440,
    "هفتگی": 10080
}

# ==========================================
# SUPPORTED INITIAL CRYPTO PAIRS
# ==========================================

KRAKEN_PAIRS = {
    "BTC": "XBTUSD",
    "ETH": "ETHUSD",
    "SOL": "SOLUSD",
    "XRP": "XRPUSD",
    "DOGE": "DOGEUSD",
    "ADA": "ADAUSD",
    "LTC": "LTCUSD",
    "TRX": "TRXUSD",
    "LINK": "LINKUSD",
    "DOT": "DOTUSD",
    "AVAX": "AVAXUSD",
    "ATOM": "ATOMUSD",
    "UNI": "UNIUSD",
    "ETC": "ETCUSD"
}

# این فهرست فقط نمادهای اولیه متصل‌شده است.
# پوشش ۵۰۰ ارز پس از دریافت فهرست واقعی بازار و
# بررسی پشتیبانی صرافی تکمیل می‌شود.

# ==========================================
# MARKET DATA - KRAKEN
# ==========================================

KRAKEN_API = "https://api.kraken.com/0/public"

def get_kraken_ticker(symbol):
    pair = KRAKEN_PAIRS.get(symbol.upper())

    if not pair:
        return None

    try:
        response = requests.get(
            f"{KRAKEN_API}/Ticker",
            params={"pair": pair},
            timeout=15
        )
        response.raise_for_status()
        data = response.json()

        if data.get("error"):
            logger.warning("Kraken ticker error: %s", data["error"])
            return None

        result = data.get("result", {})
        if not result:
            return None

        item = next(iter(result.values()))

        return {
            "symbol": symbol.upper(),
            "price": float(item["c"][0]),
            "high": float(item["h"][1]),
            "low": float(item["l"][1]),
            "volume": float(item["v"][1])
        }

    except Exception:
        logger.exception("Kraken ticker request failed")
        return None


def get_kraken_candles(symbol, interval=60):
    pair = KRAKEN_PAIRS.get(symbol.upper())

    if not pair:
        return None

    try:
        response = requests.get(
            f"{KRAKEN_API}/OHLC",
            params={
                "pair": pair,
                "interval": interval
            },
            timeout=20
        )
        response.raise_for_status()
        data = response.json()

        if data.get("error"):
            logger.warning("Kraken OHLC error: %s", data["error"])
            return None

        result = data.get("result", {})
        candle_key = next(
            (key for key in result if key != "last"),
            None
        )

        if not candle_key:
            return None

        rows = result[candle_key]

        # آخرین کندل ممکن است هنوز بسته نشده باشد.
        rows = rows[:-1]

        candles = []

        for row in rows:
            candles.append({
                "time": int(row[0]),
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[6])
            })

        if len(candles) < 60:
            return None

        return candles

    except Exception:
        logger.exception("Kraken OHLC request failed")
        return None


# ==========================================
# TECHNICAL INDICATORS
# ==========================================

def ema(values, period):
    if len(values) < period:
        return None

    multiplier = 2 / (period + 1)
    current = sum(values[:period]) / period

    for value in values[period:]:
        current = (
            value * multiplier
            + current * (1 - multiplier)
        )

    return current


def calculate_rsi(values, period=14):
    if len(values) <= period:
        return None

    gains = []
    losses = []

    for i in range(1, len(values)):
        change = values[i] - values[i - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (
            (avg_gain * (period - 1) + gains[i])
            / period
        )
        avg_loss = (
            (avg_loss * (period - 1) + losses[i])
            / period
        )

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def calculate_macd(values):
    if len(values) < 35:
        return None, None

    fast_values = []
    slow_values = []

    for i in range(1, len(values) + 1):
        sample = values[:i]

        fast_values.append(ema(sample, 12))
        slow_values.append(ema(sample, 26))

    macd_values = []

    for fast_value, slow_value in zip(
        fast_values, slow_values
    ):
        if fast_value is not None and slow_value is not None:
            macd_values.append(fast_value - slow_value)

    if len(macd_values) < 9:
        return None, None

    macd_line = macd_values[-1]
    signal_line = ema(macd_values, 9)

    return macd_line, signal_line


def calculate_atr(candles, period=14):
    if len(candles) < period + 1:
        return None

    true_ranges = []

    for i in range(1, len(candles)):
        current = candles[i]
        previous_close = candles[i - 1]["close"]

        tr = max(
            current["high"] - current["low"],
            abs(current["high"] - previous_close),
            abs(current["low"] - previous_close)
        )

        true_ranges.append(tr)

    recent = true_ranges[-period:]

    return sum(recent) / len(recent)


def calculate_support_resistance(candles, period=30):
    recent = candles[-period:]

    support = min(c["low"] for c in recent)
    resistance = max(c["high"] for c in recent)

    return support, resistance


# ==========================================
# PRICE FORMATTING
# ==========================================

def format_price(value):
    if value is None:
        return "ناموجود"

    if value >= 1000:
        return f"{value:,.2f}"

    if value >= 1:
        return f"{value:,.4f}"

    return f"{value:.8f}".rstrip("0").rstrip(".")


# ==========================================
# CRYPTO ANALYSIS ENGINE
# ==========================================

def analyze_crypto(symbol, interval=60):
    symbol = symbol.upper()

    ticker = get_kraken_ticker(symbol)
    candles = get_kraken_candles(symbol, interval)

    if not ticker or not candles:
        return {
            "ok": False,
            "message": (
                "داده معتبر برای این نماد یا تایم‌فریم "
                "از منبع متصل دریافت نشد."
            )
        }

    closes = [c["close"] for c in candles]

    current_price = ticker["price"]
    ema20 = ema(closes, 20)
    ema50 = ema(closes, 50)
    rsi = calculate_rsi(closes)
    macd, macd_signal = calculate_macd(closes)
    atr = calculate_atr(candles)
    support, resistance = calculate_support_resistance(candles)

    required = [
        ema20, ema50, rsi, macd,
        macd_signal, atr
    ]

    if any(value is None for value in required):
        return {
            "ok": False,
            "message": "اطلاعات کندلی برای محاسبه اندیکاتورها کافی نیست."
        }

    bullish = 0
    bearish = 0
    reasons = []

    if ema20 > ema50:
        bullish += 1
        reasons.append("EMA20 بالاتر از EMA50 است.")
    else:
        bearish += 1
        reasons.append("EMA20 پایین‌تر از EMA50 است.")

    if current_price > ema20:
        bullish += 1
        reasons.append("قیمت بالاتر از EMA20 قرار دارد.")
    else:
        bearish += 1
        reasons.append("قیمت پایین‌تر از EMA20 قرار دارد.")

    if macd > macd_signal:
        bullish += 1
        reasons.append("MACD بالاتر از خط سیگنال است.")
    else:
        bearish += 1
        reasons.append("MACD پایین‌تر از خط سیگنال است.")

    if 50 <= rsi <= 68:
        bullish += 1
        reasons.append("RSI در محدوده متمایل به صعود است.")
    elif 32 <= rsi < 50:
        bearish += 1
        reasons.append("RSI در محدوده متمایل به نزول است.")
    elif rsi > 70:
        reasons.append("RSI در محدوده اشباع خرید است.")
    elif rsi < 30:
        reasons.append("RSI در محدوده اشباع فروش است.")

    if bullish >= 3:
        signal = "BUY"
    elif bearish >= 3:
        signal = "SELL"
    else:
        signal = "NEUTRAL"

    # محاسبه سطوح صرفاً در صورت وجود جهت قابل‌تشخیص
    entries = []
    average_entry = None
    stop_loss = None
    targets = []

    if signal == "BUY":
        entries = [
            max(support, current_price - atr * 0.5),
            max(support, current_price - atr),
            max(support, current_price - atr * 1.5)
        ]

        average_entry = sum(entries) / len(entries)
        risk = max(average_entry - (support - atr * 0.25), atr * 0.5)
        stop_loss = average_entry - risk

        targets = [
            average_entry + risk,
            average_entry + (risk * 2),
            average_entry + (risk * 3)
        ]

    elif signal == "SELL":
        entries = [
            min(resistance, current_price + atr * 0.5),
            min(resistance, current_price + atr),
            min(resistance, current_price + atr * 1.5)
        ]

        average_entry = sum(entries) / len(entries)
        risk = max((resistance + atr * 0.25) - average_entry, atr * 0.5)
        stop_loss = average_entry + risk

        targets = [
            average_entry - risk,
            average_entry - (risk * 2),
            average_entry - (risk * 3)
        ]

    return {
        "ok": True,
        "symbol": symbol,
        "interval": interval,
        "price": current_price,
        "high": ticker["high"],
        "low": ticker["low"],
        "volume": ticker["volume"],
        "ema20": ema20,
        "ema50": ema50,
        "rsi": rsi,
        "macd": macd,
        "macd_signal": macd_signal,
        "atr": atr,
        "support": support,
        "resistance": resistance,
        "signal": signal,
        "bullish": bullish,
        "bearish": bearish,
        "reasons": reasons,
        "entries": entries,
        "average_entry": average_entry,
        "stop_loss": stop_loss,
        "targets": targets,
        "candle_count": len(candles),
        "source": "Kraken",
        "updated_at": datetime.now(TEHRAN_TZ).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
    }


# ==========================================
# ANALYSIS REPORT
# ==========================================

def build_analysis_message(result):
    if not result.get("ok"):
        return "⚠️ " + result.get(
            "message",
            "تحلیل در دسترس نیست."
        )

    signal = result["signal"]

    signal_text = {
        "BUY": "🟢 BUY | تمایل صعودی",
        "SELL": "🔴 SELL | تمایل نزولی",
        "NEUTRAL": "🟡 NEUTRAL | بدون سیگنال معتبر"
    }.get(signal, signal)

    timeframe_names = {
        15: "۱۵ دقیقه",
        60: "۱ ساعت",
        240: "۴ ساعت",
        1440: "روزانه",
        10080: "هفتگی"
    }

    lines = [
        f"🧠 تحلیل {result['symbol']}/USD",
        "",
        f"💵 قیمت فعلی: {format_price(result['price'])}",
        f"📊 تایم‌فریم: {timeframe_names.get(result['interval'], str(result['interval']))}",
        f"📡 منبع قیمت: {result['source']}",
        f"🕒 زمان دریافت: {result['updated_at']}",
        "",
        f"🎯 نتیجه: {signal_text}",
        "",
        "📈 اندیکاتورها:",
        f"EMA20: {format_price(result['ema20'])}",
        f"EMA50: {format_price(result['ema50'])}",
        f"RSI: {result['rsi']:.2f}",
        f"MACD: {format_price(result['macd'])}",
        f"MACD Signal: {format_price(result['macd_signal'])}",
        f"ATR: {format_price(result['atr'])}",
        "",
        f"🟩 حمایت: {format_price(result['support'])}",
        f"🟥 مقاومت: {format_price(result['resistance'])}",
        "",
        "🧾 دلایل تحلیل:"
    ]

    for reason in result["reasons"]:
        lines.append("• " + reason)

    if signal in ("BUY", "SELL"):
        lines.extend([
            "",
            "📍 ورودهای پله‌ای:"
        ])

        for index, entry in enumerate(result["entries"], 1):
            lines.append(
                f"پله {index}: {format_price(entry)}"
            )

        lines.extend([
            f"میانگین ورود: {format_price(result['average_entry'])}",
            f"⛔ حد ضرر: {format_price(result['stop_loss'])}",
            "",
            "🎯 اهداف:"
        ])

        for index, target in enumerate(result["targets"], 1):
            lines.append(
                f"هدف {index}: {format_price(target)}"
            )

        if signal == "SELL":
            lines.append(
                "⚠️ سیگنال SELL برای موقعیت فروش است؛ "
                "امکان اجرای آن به نوع بازار و حساب معاملاتی بستگی دارد."
            )

    else:
        lines.extend([
            "",
            "به دلیل نبود توافق کافی میان اندیکاتورها، "
            "ورود و حد سود و ضرر پیشنهاد نمی‌شود."
        ])

    lines.extend([
        "",
        "⚠️ این گزارش بر پایه داده‌های تکنیکال است؛ "
        "اخبار و فاندامنتال هنوز باید جداگانه بررسی شوند.",
        "اعداد سطوح معاملاتی سناریوی محاسباتی هستند، "
        "نه تضمین اجرای سفارش یا سود.",
        "",
        "منبع: Kraken"
    ])

    return "\n".join(lines)


# ==========================================
# SYMBOL AND TIMEFRAME INPUT
# ==========================================

def normalize_crypto_symbol(text):
    value = text.strip().upper()

    replacements = {
        "بیت کوین": "BTC",
        "بیت‌کوین": "BTC",
        "اتریوم": "ETH",
        "سولانا": "SOL",
        "ریپل": "XRP",
        "دوج": "DOGE",
        "دوج کوین": "DOGE"
    }

    for fa, en in replacements.items():
        if value == fa.upper():
            return en

    value = value.replace("/USD", "").replace("USD", "")

    if value in KRAKEN_PAIRS:
        return value

    return None


def timeframe_keyboard():
    return ReplyKeyboardMarkup(
        [
            ["۱۵ دقیقه", "۱ ساعت"],
            ["۴ ساعت", "روزانه"],
            ["هفتگی"],
            ["🔙 بازگشت به منوی اصلی"]
        ],
        resize_keyboard=True
        )
    
                "⚠️ ارسال درخواست ناموفق بود. لطفاً دوباره تلاش کنید."
            )

        return

    if data.startswith("payapprove:") or data.startswith("payreject:"):
        if user_id != ADMIN_ID:
            await query.answer(
                "شما دسترسی مدیریت ندارید.",
                show_alert=True
            )
            return

        try:
            action, target_id, payment_id = data.split(":")
            target_id = int(target_id)
        except ValueError:
            await query.edit_message_text("شناسه درخواست نامعتبر است.")
            return

        payment = get_payment(target_id)

        if not payment or payment.get("id") != payment_id:
            await query.edit_message_text(
                "درخواست پرداخت پیدا نشد."
            )
            return

        if payment.get("status") != "pending_admin":
            await query.edit_message_text(
                "این درخواست قبلاً بررسی شده یا معتبر نیست."
            )
            return

        if action == "payapprove":
            expiry = activate_vip(
                target_id,
                payment["days"]
            )

            if not expiry:
                await query.edit_message_text(
                    "کاربر در پایگاه داده پیدا نشد."
                )
                return

            payment["status"] = "approved"
            payment["approved_at"] = datetime.now(
                TEHRAN_TZ
            ).isoformat()

            save_payment_history(target_id, payment)

            await context.bot.send_message(
                chat_id=target_id,
                text=(
                    "🎉 پرداخت شما تأیید شد.\n\n"
                    "💎 اشتراک VIP فعال شد.\n"
                    f"طرح: {payment['plan_title']}\n"
                    f"تاریخ پایان: {expiry.strftime('%Y-%m-%d')}"
                )
            )

            await query.edit_message_text(
                "✅ پرداخت تأیید و اشتراک فعال شد."
            )

        else:
            payment["status"] = "rejected"
            payment["rejected_at"] = datetime.now(
                TEHRAN_TZ
            ).isoformat()

            save_payment_history(target_id, payment)

            await context.bot.send_message(
                chat_id=target_id,
                text=(
                    "❌ رسید پرداخت شما تأیید نشد.\n"
                    "لطفاً اطلاعات پرداخت را بررسی و رسید جدید ارسال کنید."
                )
            )

            await query.edit_message_text(
                "❌ درخواست پرداخت رد شد."
            )

        return


# ==========================================
# MAIN TEXT HANDLER
# ==========================================

async def message_handler(update, context):
    if not update.message or not update.message.text:
        return

    user_id = update.effective_user.id
    text = update.message.text.strip()

    if text == "🔙 بازگشت به منوی اصلی":
        clear_user_flow(user_id)
        context.user_data.clear()
        await send_main_menu(update)
        return

    if text in MAIN_BUTTONS:
        clear_user_flow(user_id)
        context.user_data.clear()
        await show_submenu(update, text)
        return

    # درخواست تحلیل رمزارز
    if get_user_flow(user_id) == "crypto_analysis":
        await process_analysis(update, context)
        return

    # انتخاب پلن
    plan_map = {
        "اشتراک یک‌ماهه": "1month",
        "اشتراک دوماهه": "2months",
        "اشتراک سه‌ماهه": "3months",
        "اشتراک بین‌المللی": "3months_intl"
    }

    if text in plan_map:
        await handle_plan_selection(
            update,
            context,
            plan_map[text]
        )
        return

    # حساب کاربری
    if text == "مشاهده اطلاعات حساب":
        user = get_user(user_id)
        await update.message.reply_text(
            account_message(user),
            reply_markup=back_keyboard()
        )
        return

    if text == "وضعیت اشتراک من":
        user = get_user(user_id)
        await update.message.reply_text(
            account_message(user),
            reply_markup=back_keyboard()
        )
        return

    if text == "تعداد استفاده رایگان":
        user = get_user(user_id)
        remaining = max(
            0,
            FREE_QUOTA_LIMIT - user.get("usage", 0)
        )

        await update.message.reply_text(
            f"تعداد استفاده باقی‌مانده: {remaining}"
        )
        return

    if text == "سوابق پرداخت":
        user = get_user(user_id)
        history = user.get("payment_history", [])

        if not history:
            await update.message.reply_text(
                "هنوز سابقه پرداختی ثبت نشده است."
            )
            return

        lines = ["📋 سوابق پرداخت:"]

        for item in history[-10:]:
            lines.append(
                f"{item.get('plan_title')} | "
                f"{item.get('amount')} {item.get('currency')} | "
                f"{item.get('status')}"
            )

        await update.message.reply_text("\n".join(lines))
        return

    # لینک دعوت
    if text == "لینک دعوت من":
        try:
            bot_info = await context.bot.get_me()
            link = referral_link(
                bot_info.username,
                user_id
            )

            await update.message.reply_text(
                f"🎁 لینک دعوت شما:\n{link}\n\n"
                f"با {REFERRAL_TARGET} دعوت موفق، "
                f"{REFERRAL_REWARD_DAYS} روز VIP هدیه می‌گیرید."
            )
        except Exception:
            await update.message.reply_text(
                "دریافت لینک دعوت با خطا مواجه شد."
            )
        return

    if text == "تعداد دعوت‌های موفق":
        user = get_user(user_id)
        await update.message.reply_text(
            f"دعوت‌های موفق: {user.get('referrals', 0)}"
        )
        return

    if text == "جایزه دعوت دوستان":
        await update.message.reply_text(
            f"با هر {REFERRAL_TARGET} دعوت موفق و یکتا، "
            f"{REFERRAL_REWARD_DAYS} روز VIP هدیه می‌گیرید."
        )
        return

    # فال روزانه
    if text == "🔮 فال روزانه من":
        await update.message.reply_text(
            daily_fortune(user_id)
        )
        return

    if text == "📚 کتابخانه ۲۰ عنوانی":
        await update.message.reply_text(
            "🎓 کتابخانه آموزشی MR RAHPEIMA CAPITAL\n\n"
            + "\n".join(BOOKS)
            + "\n\nاین فهرست عنوان‌های آموزشی است؛ "
            "متن کامل کتاب‌های دارای حق نشر ارائه نمی‌شود."
        )
        return

    # گزارش روزانه
    if text == "گزارش وضعیت سیستم":
        if user_id != ADMIN_ID:
            await update.message.reply_text(
                "دسترسی مدیریت ندارید."
            )
            return

        users = get_all_users()
        count = sum(1 for uid in users if uid.isdigit())

        await update.message.reply_text(
            f"وضعیت سیستم: فعال\n"
            f"نسخه: {VERSION}\n"
            f"تعداد کاربران ثبت‌شده: {count}"
        )
        return

    if text == "آمار کاربران":
        if user_id != ADMIN_ID:
            await update.message.reply_text(
                "دسترسی مدیریت ندارید."
            )
            return

        users = get_all_users()
        count = sum(1 for uid in users if uid.isdigit())

        await update.message.reply_text(
            f"👥 تعداد کاربران: {count}"
        )
        return

    if text == "تنظیم دریافت پیام روزانه":
        user = get_user(user_id)
        enabled = not user.get("daily_report_enabled", True)

        update_user(
            user_id,
            {"daily_report_enabled": enabled}
        )

        status = "فعال شد" if enabled else "غیرفعال شد"

        await update.message.reply_text(
            f"دریافت گزارش روزانه {status}."
        )
        return

    # انتخاب تحلیل
    if text in (
        "تحلیل سریع نماد",
        "تحلیل جامع تکنیکال",
        "تحلیل ترکیبی هوش مصنوعی",
        "تحلیل چندتایم‌فریمی",
        "تحلیل یک نماد",
        "₿ انتخاب نماد رمزارز"
    ):
        set_user_flow(user_id, "crypto_analysis")

        await update.message.reply_text(
            "نماد رمزارز را وارد کنید.\n"
            "مثال: BTC یا ETH یا SOL\n\n"
            "نمادهای فعلی متصل به Kraken در پارت اول مشخص شده‌اند."
        )
        return

    # انتخاب تایم‌فریم
    if text == "⏱️ انتخاب تایم‌فریم":
        await update.message.reply_text(
            "تایم‌فریم را انتخاب کنید:",
            reply_markup=timeframe_keyboard()
        )
        return

    timeframe_map = {
        "۱۵ دقیقه": 15,
        "۱ ساعت": 60,
        "۴ ساعت": 240,
        "روزانه": 1440,
        "هفتگی": 10080
    }

    if text in timeframe_map:
        context.user_data["analysis_timeframe"] = timeframe_map[text]

        await update.message.reply_text(
            f"تایم‌فریم انتخاب شد: {text}\n"
            "اکنون نماد را وارد کنید، مثلاً BTC."
        )

        set_user_flow(user_id, "crypto_analysis")
        return

    # گزارش روزانه
    if text in (
        "خلاصه بازار رمزارز",
        "🌍 خلاصه بازارهای جهانی",
        "گزارش اسکن امروز"
    ):
        await update.message.reply_text(
            get_daily_market_report()
        )
        return

    # اخبار شرکت
    if text == "اخبار شرکت‌های بزرگ":
        news = get_company_news("AAPL")

        if not news:
            await update.message.reply_text(
                "اخبار در حال حاضر از منبع متصل دریافت نشد."
            )
            return

        lines = ["📰 آخرین اخبار اپل:"]

        for item in news:
            headline = item.get("headline", "")
            url = item.get("url", "")
            if headline:
                lines.append(f"\n• {headline}\n{url}")

        await update.message.reply_text(
            "\n".join(lines),
            disable_web_page_preview=True
        )
        return

    # پشتیبانی
    if text in (
        "ارتباط با پشتیبانی",
        "📞 پشتیبانی"
    ):
        await update.message.reply_text(
            f"📞 پشتیبانی:\n{SUPPORT_USERNAME}\n"
            f"شماره تماس: {SUPPORT_PHONE}"
        )
        return

    # بخش‌هایی که هنوز منبع داده ندارند
    await update.message.reply_text(
        "این بخش در منوی ربات ثبت شده است، اما منبع داده معتبر "
        "یا اتصال عملیاتی آن هنوز تکمیل نشده است.\n\n"
        "برای جلوگیری از نمایش اطلاعات ساختگی، فعلاً نتیجه‌ای "
        "به عنوان قیمت یا سیگنال ارائه نمی‌شود.",
        reply_markup=back_keyboard()
    )


# ==========================================
# PHOTO AND DOCUMENT HANDLER
# ==========================================

async def media_handler(update, context):
    user_id = update.effective_user.id

    payment = get_payment(user_id)

    if payment and payment.get("status") == "awaiting_receipt":
        if await handle_receipt(update, context):
            return

    if update.message.photo:
        if get_user_flow(user_id) == "chart_image":
            await analyze_uploaded_chart(update, context)
            return

    await update.message.reply_text(
        "فایل دریافت شد، اما درخواست فعال برای پردازش آن وجود ندارد."
    )


# ==========================================
# ADMIN COMMANDS
# ==========================================

async def admin_command(update, context):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text(
            "شما دسترسی مدیریت ندارید."
        )
        return

    users = get_all_users()
    count = sum(1 for uid in users if uid.isdigit())

    await update.message.reply_text(
        "⚙️ پنل مدیریت\n\n"
        f"کاربران: {count}\n"
        f"نسخه: {VERSION}\n"
        "وضعیت: فعال"
    )


# ==========================================
# ERROR HANDLER
# ==========================================

async def error_handler(update, context):
    logger.exception(
        "Telegram application error",
        exc_info=context.error
    )


# ==========================================
# APPLICATION STARTUP
# ==========================================

def main():
    if not BOT_TOKEN:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN is not configured."
        )

    Thread(
        target=run_web,
        daemon=True
    ).start()

    application = Application.builder().token(
        BOT_TOKEN
    ).build()

    application.add_handler(
        CommandHandler("start", start_command)
    )

    application.add_handler(
        CommandHandler("admin", admin_command)
    )

    application.add_handler(
        CallbackQueryHandler(callback_handler)
    )

    application.add_handler(
        MessageHandler(
            filters.PHOTO | filters.Document.ALL,
            media_handler
        )
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            message_handler
        )
    )

    application.add_error_handler(error_handler)

    if application.job_queue:
        application.job_queue.run_daily(
            send_daily_reports,
            time=dt_time(
                hour=9,
                minute=0,
                tzinfo=TEHRAN_TZ
            ),
            name="daily_market_report"
        )
    else:
        logger.warning(
            "JobQueue unavailable. Install python-telegram-bot[job-queue]."
        )

    logger.info(
        "MR RAHPEIMA CAPITAL version %s starting...",
        VERSION
    )

    application.run_polling(
        drop_pending_updates=False
    )


if __name__ == "__main__":
    main()
                           
