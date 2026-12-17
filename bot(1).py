import os
import json
import logging
import asyncio
import tempfile
from datetime import datetime, timedelta, time as dt_time
from zoneinfo import ZoneInfo
from threading import Thread, RLock

import requests
from flask import Flask, jsonify
from telegram import (
    Update, ReplyKeyboardMarkup, InlineKeyboardMarkup,
    InlineKeyboardButton
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters
)

# ============================================================
# MR RAHPEIMA CAPITAL | bot.py
# Stable core: menus, user database, quota, VIP payments,
# admin approval, referrals, Kraken spot analysis, daily report.
# Optional APIs are reported as unavailable when not configured.
# ============================================================

VERSION = "3.1.0"
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ADMIN_ID = 6608071180
DB_FILE = os.getenv("DB_FILE", "users_db.json")
PORT = int(os.getenv("PORT", "8080"))
TEHRAN_TZ = ZoneInfo("Asia/Tehran")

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

FREE_QUOTA_LIMIT = 10
REFERRAL_TARGET = 5
REFERRAL_REWARD_DAYS = 7

PLANS = {
    "1month": {"title": "اشتراک یک‌ماهه", "price": 3000000, "currency": "تومان", "days": 30},
    "2months": {"title": "اشتراک دوماهه", "price": 5000000, "currency": "تومان", "days": 60},
    "3months": {"title": "اشتراک سه‌ماهه", "price": 6000000, "currency": "تومان", "days": 90},
    "3months_intl": {"title": "اشتراک بین‌المللی", "price": 60, "currency": "USDT", "days": 90},
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)
logger = logging.getLogger("MR_RAHPEIMA")
db_lock = RLock()

# ------------------------------ Web health server
web_app = Flask(__name__)

@web_app.get("/")
def home():
    return jsonify(ok=True, service="MR RAHPEIMA CAPITAL", status="HEALTHY", version=VERSION)

@web_app.get("/health")
def health():
    return jsonify(ok=True, status="LIVE", version=VERSION)

def run_web():
    web_app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)

# ------------------------------ Database
def _default_user(user_id):
    return {
        "user_id": int(user_id), "first_name": "", "username": "",
        "usage": 0, "vip_until": None, "referrals": 0,
        "referred_by": None, "referral_rewarded_count": 0,
        "pending_payment": None, "payment_history": [],
        "daily_report": True, "created_at": datetime.now(TEHRAN_TZ).isoformat()
    }

def load_db():
    with db_lock:
        if not os.path.exists(DB_FILE):
            return {"users": {}, "payments": {}, "meta": {"schema": 1}}
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            # Migrate the older format where top-level keys were user IDs.
            if "users" not in data:
                old = data
                data = {"users": old, "payments": {}, "meta": {"schema": 1}}
            data.setdefault("users", {})
            data.setdefault("payments", {})
            data.setdefault("meta", {"schema": 1})
            return data
        except Exception:
            logger.exception("Database read failed; refusing to overwrite the file")
            raise

def save_db(data):
    folder = os.path.dirname(os.path.abspath(DB_FILE))
    os.makedirs(folder, exist_ok=True)
    with db_lock:
        fd, temp_path = tempfile.mkstemp(prefix="mrbot_", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, DB_FILE)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

def get_user(user_id):
    uid = str(user_id)
    db = load_db()
    if uid not in db["users"]:
        db["users"][uid] = _default_user(user_id)
        save_db(db)
    return db["users"][uid]

def update_user(user_id, updates):
    uid = str(user_id)
    db = load_db()
    if uid not in db["users"]:
        db["users"][uid] = _default_user(user_id)
    db["users"][uid].update(updates)
    save_db(db)
    return db["users"][uid]

def get_all_users():
    return load_db()["users"]

def is_vip_active(user):
    expiry = user.get("vip_until")
    if not expiry:
        return False
    try:
        value = datetime.fromisoformat(expiry)
        if value.tzinfo is None:
            value = value.replace(tzinfo=TEHRAN_TZ)
        return value > datetime.now(TEHRAN_TZ)
    except (TypeError, ValueError):
        return False

def activate_vip(user_id, days):
    uid = str(user_id)
    db = load_db()
    if uid not in db["users"]:
        db["users"][uid] = _default_user(user_id)
    now = datetime.now(TEHRAN_TZ)
    old = db["users"][uid].get("vip_until")
    start = now
    if old:
        try:
            old_dt = datetime.fromisoformat(old)
            if old_dt.tzinfo is None:
                old_dt = old_dt.replace(tzinfo=TEHRAN_TZ)
            if old_dt > now:
                start = old_dt
        except (TypeError, ValueError):
            pass
    expiry = start + timedelta(days=int(days))
    db["users"][uid]["vip_until"] = expiry.isoformat()
    save_db(db)
    return expiry

def check_access(user_id):
    if int(user_id) == ADMIN_ID:
        return True, "admin"
    user = get_user(user_id)
    if is_vip_active(user):
        return True, "vip"
    used = int(user.get("usage", 0))
    if used >= FREE_QUOTA_LIMIT:
        return False, "quota_finished"
    update_user(user_id, {"usage": used + 1})
    return True, "free"

# ------------------------------ Menus
MAIN_BUTTONS = [
    "🌍 بازارهای جهانی", "🇮🇷 بازارهای ایران",
    "₿ رمزارزها ۱ تا ۵۰۰", "💱 بازار فارکس",
    "🥇 طلا، نقره و انرژی", "🐋 رصد نهنگ‌ها",
    "🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری",
    "📈 نمودار و تحلیل تصویری", "🔍 اسکن هوشمند روزانه",
    "📰 اخبار اقتصادی جهان", "🔮 نظر مهدی درباره بازار",
    "🤖 دستیار هوش مصنوعی", "🏦 نرخ بهره و اقتصاد جهانی",
    "📊 عملکرد هفتگی", "🎓 آکادمی و کتابخانه",
    "🔮 دنیای رازها و شگفتی‌ها", "📅 گزارش روزانه من",
    "💎 خرید اشتراک VIP", "🎁 دعوت دوستان",
    "👤 حساب کاربری من", "⚙️ مدیریت سیستم",
    "📞 پشتیبانی"
]

SUBMENUS = {
"🌍 بازارهای جهانی": ["📊 شاخص‌های جهانی","🇺🇸 بورس آمریکا","🇪🇺 بورس اروپا","🇯🇵 بورس آسیا","🍎 سهام اپل AAPL","🪟 سهام مایکروسافت MSFT","🚀 سهام انویدیا NVDA","🚗 سهام تسلا TSLA","🔍 جست‌وجوی سهام جهانی","📰 اخبار شرکت‌های بزرگ"],
"🇮🇷 بازارهای ایران": ["📊 شاخص کل و هم‌وزن","🏢 نمادهای بورس","📈 فرابورس","💰 صندوق‌های سرمایه‌گذاری","🥇 صندوق‌های طلا","🐋 ورود و خروج پول حقیقی","💎 فرصت‌های بورس ایران","🔍 جست‌وجوی نماد ایرانی","📰 اطلاعیه‌ها و اخبار بورسی"],
"₿ رمزارزها ۱ تا ۵۰۰": ["🥇 ارزهای برتر بازار","🔝 رتبه ۱ تا ۱۰۰","📊 رتبه ۱۰۱ تا ۲۰۰","📊 رتبه ۲۰۱ تا ۳۰۰","📊 رتبه ۳۰۱ تا ۴۰۰","📊 رتبه ۴۰۱ تا ۵۰۰","🔍 جست‌وجوی رمزارز","📈 بیشترین رشد","📉 بیشترین افت","🔥 ارزهای ترند","🐋 جریان سرمایه رمزارزها"],
"💱 بازار فارکس": ["جفت‌ارزهای اصلی","جفت‌ارزهای فرعی","EUR/USD","GBP/USD","USD/JPY","USD/CHF","AUD/USD","USD/CAD","NZD/USD","شاخص دلار DXY","🔍 جست‌وجوی جفت‌ارز"],
"🥇 طلا، نقره و انرژی": ["طلای جهانی XAUUSD","طلای ۱۸ عیار ایران","سکه امامی","سکه بهار آزادی","آب‌شده","نقره","پلاتین","مس","نفت WTI","نفت برنت","گاز طبیعی"],
"🐋 رصد نهنگ‌ها": ["نهنگ‌های بیت‌کوین","نهنگ‌های اتریوم","انتقال به صرافی‌ها","خروج از صرافی‌ها","ورود و خروج سرمایه","تغییر موجودی صرافی‌ها","هشدار فعالیت غیرعادی"],
"🧠 تحلیل و سیگنال هوشمند": ["تحلیل سریع نماد","تحلیل جامع تکنیکال","تحلیل فاندامنتال و اخبار","تحلیل ترکیبی هوش مصنوعی","سیگنال BUY","سیگنال SELL","وضعیت NEUTRAL","ورود پله‌ای","میانگین ورود","حد ضرر و سه حد سود","تحلیل چندتایم‌فریمی","نسبت سود به زیان","شرایط ابطال سیگنال","مقایسه چند نماد","تاریخچه سیگنال‌ها"],
"💼 هولد و سرمایه‌گذاری": ["فرصت‌های کوتاه‌مدت","فرصت‌های میان‌مدت","فرصت‌های بلندمدت","بهترین رمزارزها برای هولد","سهام مناسب سرمایه‌گذاری","بررسی بنیادی پروژه‌ها","مدیریت سرمایه","مقایسه دارایی‌ها"],
"📈 نمودار و تحلیل تصویری": ["📸 مشاهده نمودار لحظه‌ای","📤 ارسال عکس چارت برای تحلیل AI","₿ انتخاب نماد رمزارز","🌍 انتخاب نماد جهانی","🇮🇷 انتخاب نماد بورس ایران","💱 انتخاب جفت‌ارز فارکس","⏱️ انتخاب تایم‌فریم","📚 راهنمای تحلیل تصویر"],
"🔍 اسکن هوشمند روزانه": ["بهترین فرصت‌های BUY","بهترین فرصت‌های SELL","ارزهای با حجم غیرعادی","شکست حمایت و مقاومت","روندهای قوی بازار","فرصت‌های بورس ایران","فرصت‌های سهام جهانی","گزارش اسکن امروز"],
"📰 اخبار اقتصادی جهان": ["اخبار فوری بازار","اخبار رمزارزها","اخبار فارکس","اخبار بورس ایران","اخبار سهام جهانی","اخبار طلا و نفت","اخبار سیاسی و اقتصادی","تقویم رویدادهای اقتصادی"],
"🏦 نرخ بهره و اقتصاد جهانی": ["نرخ بهره آمریکا","نرخ بهره اروپا","نرخ بهره انگلستان","نرخ بهره ژاپن","نرخ بهره کانادا","نرخ بهره استرالیا","تورم و CPI","آمار اشتغال","GDP کشورها","تصمیم بانک‌های مرکزی"],
"🎓 آکادمی و کتابخانه": ["📚 کتابخانه ۲۰ عنوانی","₿ آموزش رمزارز","💱 آموزش فارکس","📊 آموزش تحلیل تکنیکال","📰 آموزش تحلیل فاندامنتال","🧠 آموزش مدیریت سرمایه","🔥 کتاب‌های انگیزشی","🎯 مسیر یادگیری"],
"🔮 دنیای رازها و شگفتی‌ها": ["🔮 فال روزانه من","✨ فال هفتگی","🌙 پیام انگیزشی روز","🎉 مناسبت‌های امروز"],
"📅 گزارش روزانه من": ["🥇 قیمت روز طلا","💵 قیمت روز دلار","₿ وضعیت بازار رمزارز","🌍 خلاصه بازارهای جهانی","📰 مهم‌ترین اخبار امروز","🎉 مناسبت‌های امروز","⚙️ تنظیم دریافت پیام روزانه"],
"💎 خرید اشتراک VIP": ["اشتراک یک‌ماهه","اشتراک دوماهه","اشتراک سه‌ماهه","اشتراک بین‌المللی","وضعیت اشتراک من","راهنمای پرداخت"],
"👤 حساب کاربری من": ["مشاهده اطلاعات حساب","وضعیت اشتراک VIP","تعداد استفاده رایگان","سوابق پرداخت","کد دعوت من"],
"🎁 دعوت دوستان": ["لینک دعوت من","تعداد دعوت‌های موفق","جایزه دعوت دوستان"],
"📊 عملکرد هفتگی": ["گزارش سیگنال‌های هفته","سیگنال‌های موفق","سیگنال‌های ناموفق","عملکرد هر بازار"],
"🔮 نظر مهدی درباره بازار": ["گزارش کلی بازار امروز","روند بازار رمزارز","روند بورس ایران","روند بازار جهانی","فرصت‌ها و ریسک‌های امروز"],
"🤖 دستیار هوش مصنوعی": ["پرسش درباره بازار","توضیح یک اصطلاح مالی","مقایسه دو دارایی","آموزش تحلیل بازار"],
"⚙️ مدیریت سیستم": ["آمار کاربران","درخواست‌های پرداخت","مدیریت اشتراک‌ها","ارسال پیام همگانی","گزارش وضعیت سیستم"],
"📞 پشتیبانی": ["ارتباط با پشتیبانی","راهنمای استفاده","گزارش مشکل"]
}

def main_keyboard():
    return ReplyKeyboardMarkup([MAIN_BUTTONS[i:i+2] for i in range(0, len(MAIN_BUTTONS), 2)], resize_keyboard=True)

def submenu_keyboard(name):
    rows = [[x] for x in SUBMENUS.get(name, [])]
    rows.append(["🔙 بازگشت به منوی اصلی"])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)

def back_keyboard():
    return ReplyKeyboardMarkup([["🔙 بازگشت به منوی اصلی"]], resize_keyboard=True)

# ------------------------------ Kraken market data
KRAKEN_API = "https://api.kraken.com/0/public"
KRAKEN_PAIRS = {
    "BTC":"XBTUSD", "ETH":"ETHUSD", "SOL":"SOLUSD", "XRP":"XRPUSD",
    "DOGE":"DOGEUSD", "ADA":"ADAUSD", "LTC":"LTCUSD", "TRX":"TRXUSD",
    "LINK":"LINKUSD", "DOT":"DOTUSD", "AVAX":"AVAXUSD", "ATOM":"ATOMUSD",
    "UNI":"UNIUSD", "ETC":"ETCUSD"
}
TIMEFRAMES = {"15m":15, "1h":60, "4h":240, "1d":1440, "1w":10080}

def kraken_request(endpoint, params):
    try:
        response = requests.get(f"{KRAKEN_API}/{endpoint}", params=params, timeout=15)
        response.raise_for_status()
        payload = response.json()
        if payload.get("error"):
            logger.warning("Kraken %s: %s", endpoint, payload["error"])
            return None
        return payload.get("result")
    except Exception:
        logger.exception("Kraken request failed")
        return None

def get_kraken_ticker(symbol):
    pair = KRAKEN_PAIRS.get(symbol.upper())
    if not pair:
        return None
    result = kraken_request("Ticker", {"pair": pair})
    if not result:
        return None
    item = next(iter(result.values()))
    try:
        return {"symbol":symbol.upper(), "price":float(item["c"][0]),
                "high":float(item["h"][1]), "low":float(item["l"][1]),
                "volume":float(item["v"][1])}
    except (KeyError, TypeError, ValueError):
        return None

def get_kraken_candles(symbol, interval=60):
    pair = KRAKEN_PAIRS.get(symbol.upper())
    if not pair:
        return None
    result = kraken_request("OHLC", {"pair":pair, "interval":int(interval)})
    if not result:
        return None
    key = next((k for k in result if k != "last"), None)
    if not key:
        return None
    rows = result[key][:-1]  # exclude potentially incomplete current candle
    candles = []
    try:
        for r in rows:
            candles.append({"time":int(r[0]), "open":float(r[1]), "high":float(r[2]),
                            "low":float(r[3]), "close":float(r[4]), "volume":float(r[6])})
    except (ValueError, TypeError, IndexError):
        return None
    return candles if len(candles) >= 55 else None

def ema(values, period):
    if len(values) < period:
        return None
    alpha = 2 / (period + 1)
    current = sum(values[:period]) / period
    for value in values[period:]:
        current = value * alpha + current * (1-alpha)
    return current

def calculate_rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [values[i]-values[i-1] for i in range(1, len(values))]
    gains = [max(x,0) for x in changes]
    losses = [max(-x,0) for x in changes]
    avg_gain = sum(gains[:period])/period
    avg_loss = sum(losses[:period])/period
    for i in range(period, len(changes)):
        avg_gain = (avg_gain*(period-1)+gains[i])/period
        avg_loss = (avg_loss*(period-1)+losses[i])/period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain/avg_loss
    return 100-(100/(1+rs))

def calculate_macd(values):
    if len(values) < 35:
        return None, None
    macd_values = []
    for i in range(26, len(values)+1):
        sample = values[:i]
        macd_values.append(ema(sample,12)-ema(sample,26))
    if len(macd_values) < 9:
        return None, None
    return macd_values[-1], ema(macd_values,9)

def calculate_atr(candles, period=14):
    if len(candles) < period+1:
        return None
    trs = []
    for i in range(1,len(candles)):
        c, prev = candles[i], candles[i-1]["close"]
        trs.append(max(c["high"]-c["low"], abs(c["high"]-prev), abs(c["low"]-prev)))
    return sum(trs[-period:])/period

def format_price(value):
    if value is None:
        return "ناموجود"
    if abs(value) >= 1000:
        return f"{value:,.2f}"
    if abs(value) >= 1:
        return f"{value:,.5f}"
    return f"{value:.8f}".rstrip("0").rstrip(".")

def analyze_crypto(symbol, interval=60):
    symbol = symbol.upper()
    ticker = get_kraken_ticker(symbol)
    candles = get_kraken_candles(symbol, interval)
    if not ticker or not candles:
        return {"ok":False, "message":"داده کافی یا معتبر از Kraken برای این نماد/تایم‌فریم دریافت نشد."}
    closes = [x["close"] for x in candles]
    e20, e50 = ema(closes,20), ema(closes,50)
    rsi = calculate_rsi(closes)
    macd, signal = calculate_macd(closes)
    atr = calculate_atr(candles)
    support = min(x["low"] for x in candles[-30:])
    resistance = max(x["high"] for x in candles[-30:])
    score, reasons = 0, []
    if e20 is not None and e50 is not None:
        if e20 > e50:
            score += 1; reasons.append("EMA20 بالاتر از EMA50 است")
        else:
            score -= 1; reasons.append("EMA20 پایین‌تر از EMA50 است")
    if rsi is not None:
        if rsi >= 55:
            score += 1; reasons.append("RSI متمایل به قدرت خریداران است")
        elif rsi <= 45:
            score -= 1; reasons.append("RSI متمایل به قدرت فروشندگان است")
        else:
            reasons.append("RSI در محدوده میانی است")
    if macd is not None and signal is not None:
        if macd > signal:
            score += 1; reasons.append("MACD بالاتر از خط سیگنال است")
        else:
            score -= 1; reasons.append("MACD پایین‌تر از خط سیگنال است")
    if score >= 2:
        verdict = "BUY"
    elif score <= -2:
        verdict = "SELL"
    else:
        verdict = "NEUTRAL"
    price = ticker["price"]
    stop = target1 = target2 = target3 = None
    if atr and verdict == "BUY":
        stop, target1, target2, target3 = price-1.5*atr, price+1.5*atr, price+2.5*atr, price+3.5*atr
    elif atr and verdict == "SELL":
        stop, target1, target2, target3 = price+1.5*atr, price-1.5*atr, price-2.5*atr, price-3.5*atr
    return {"ok":True,"symbol":symbol,"price":price,"rsi":rsi,"ema20":e20,"ema50":e50,
            "macd":macd,"macd_signal":signal,"atr":atr,"support":support,"resistance":resistance,
            "verdict":verdict,"reasons":reasons,"stop":stop,"targets":[target1,target2,target3],
            "candle_time":candles[-1]["time"],"interval":interval}

def analysis_text(result):
    if not result.get("ok"):
        return result.get("message","تحلیل در دسترس نیست.")
    r = result
    lines = [
        f"📊 تحلیل {r['symbol']} | تایم‌فریم {r['interval']} دقیقه",
        f"قیمت لحظه دریافت داده: {format_price(r['price'])} USD",
        f"نتیجه اندیکاتورها: {r['verdict']}",
        f"RSI: {r['rsi']:.2f}" if r["rsi"] is not None else "RSI: ناموجود",
        f"EMA20: {format_price(r['ema20'])} | EMA50: {format_price(r['ema50'])}",
        f"حمایت تقریبی ۳۰ کندل: {format_price(r['support'])}",
        f"مقاومت تقریبی ۳۰ کندل: {format_price(r['resistance'])}",
        "دلایل: " + ("؛ ".join(r["reasons"]) if r["reasons"] else "داده کافی نیست")
    ]
    if r["verdict"] != "NEUTRAL" and r["stop"] is not None:
        lines += [f"حد ضرر محاسباتی: {format_price(r['stop'])}",
                  "اهداف محاسباتی: " + " | ".join(format_price(x) for x in r["targets"])]
    lines += ["\nاین خروجی صرفاً تحلیل اندیکاتوری است، تضمین سود یا توصیه شخصی سرمایه‌گذاری نیست.",
              "زمان آخرین کندل بسته‌شده: " + datetime.fromtimestamp(r["candle_time"], TEHRAN_TZ).strftime("%Y-%m-%d %H:%M")]
    return "\n".join(lines)

# ------------------------------ Payments and referrals
def referral_link(bot_username, user_id):
    return f"https://t.me/{bot_username}?start=ref_{user_id}"

def create_payment(user_id, plan_key):
    if plan_key not in PLANS:
        return None
    db = load_db()
    uid = str(user_id)
    db["users"].setdefault(uid, _default_user(user_id))
    plan = PLANS[plan_key]
    payment_id = str(int(datetime.now().timestamp())) + "_" + uid
    payment = {"payment_id":payment_id,"user_id":int(user_id),"plan_key":plan_key,
               "plan_title":plan["title"],"amount":plan["price"],"currency":plan["currency"],
               "days":plan["days"],"status":"awaiting_receipt",
               "created_at":datetime.now(TEHRAN_TZ).isoformat(),"receipt_file_id":None}
    db["payments"][payment_id] = payment
    db["users"][uid]["pending_payment"] = payment_id
    db["users"][uid].setdefault("payment_history", []).append(payment_id)
    save_db(db)
    return payment

def set_payment_receipt(payment_id, file_id):
    db = load_db()
    payment = db["payments"].get(payment_id)
    if not payment or payment["status"] not in ("awaiting_receipt","receipt_submitted"):
        return False
    payment["receipt_file_id"] = file_id
    payment["status"] = "receipt_submitted"
    payment["submitted_at"] = datetime.now(TEHRAN_TZ).isoformat()
    save_db(db)
    return True

def decide_payment(payment_id, approve):
    db = load_db()
    payment = db["payments"].get(payment_id)
    if not payment or payment.get("status") != "receipt_submitted":
        return None, "این درخواست وجود ندارد یا قبلاً بررسی شده است."
    payment["status"] = "approved" if approve else "rejected"
    payment["decided_at"] = datetime.now(TEHRAN_TZ).isoformat()
    if approve:
        uid = str(payment["user_id"])
        db["users"].setdefault(uid, _default_user(uid))
        now = datetime.now(TEHRAN_TZ)
        old = db["users"][uid].get("vip_until")
        start = now
        if old:
            try:
                old_dt = datetime.fromisoformat(old)
                if old_dt.tzinfo is None: old_dt = old_dt.replace(tzinfo=TEHRAN_TZ)
                if old_dt > now: start = old_dt
            except (TypeError, ValueError):
                pass
        expiry = start + timedelta(days=int(payment["days"]))
        db["users"][uid]["vip_until"] = expiry.isoformat()
        db["users"][uid]["pending_payment"] = None
        payment["vip_until"] = expiry.isoformat()
    save_db(db)
    return payment, None

def register_referral(new_user_id, inviter_id):
    new_uid, inviter_uid = str(new_user_id), str(inviter_id)
    if new_uid == inviter_uid:
        return False
    db = load_db()
    db["users"].setdefault(new_uid, _default_user(new_user_id))
    db["users"].setdefault(inviter_uid, _default_user(inviter_id))
    new_user = db["users"][new_uid]
    if new_user.get("referred_by") or new_user.get("created_at") is None:
        return False
    # A referral is counted once, when the new user starts with a valid inviter.
    new_user["referred_by"] = int(inviter_id)
    inviter = db["users"][inviter_uid]
    inviter["referrals"] = int(inviter.get("referrals",0)) + 1
    qualified = int(inviter["referrals"])
    rewarded = int(inviter.get("referral_rewarded_count",0))
    if qualified // REFERRAL_TARGET > rewarded:
        now = datetime.now(TEHRAN_TZ)
        old = inviter.get("vip_until")
        start = now
        if old:
            try:
                old_dt = datetime.fromisoformat(old)
                if old_dt.tzinfo is None: old_dt = old_dt.replace(tzinfo=TEHRAN_TZ)
                if old_dt > now: start = old_dt
            except (TypeError, ValueError):
                pass
        inviter["vip_until"] = (start + timedelta(days=REFERRAL_REWARD_DAYS)).isoformat()
        inviter["referral_rewarded_count"] = rewarded + 1
    save_db(db)
    return True

# ------------------------------ Utility messages
def plan_key_from_title(text):
    return {"اشتراک یک‌ماهه":"1month","اشتراک دوماهه":"2months",
            "اشتراک سه‌ماهه":"3months","اشتراک بین‌المللی":"3months_intl"}.get(text)

async def send_main_menu(update):
    await update.message.reply_text("👑 به MR RAHPEIMA CAPITAL خوش آمدید.", reply_markup=main_keyboard())

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    user = get_user(tg_user.id)
    update_user(tg_user.id, {"first_name":tg_user.first_name or "", "username":tg_user.username or ""})
    if context.args and context.args[0].startswith("ref_"):
        try:
            inviter = int(context.args[0][4:])
            register_referral(tg_user.id, inviter)
        except ValueError:
            pass
    await send_main_menu(update)

async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("این دستور فقط برای مدیر سیستم است.")
        return
    db = load_db()
    users = db["users"]
    pending = [p for p in db["payments"].values() if p.get("status") == "receipt_submitted"]
    await update.message.reply_text(
        f"پنل مدیر\nکاربران: {len(users)}\nرسیدهای در انتظار بررسی: {len(pending)}"
    )

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.from_user.id != ADMIN_ID:
        await query.edit_message_text("دسترسی غیرمجاز.")
        return
    data = query.data or ""
    if data.startswith("pay:"):
        _, decision, payment_id = data.split(":",2)
        payment, error = decide_payment(payment_id, decision == "approve")
        if error:
            await query.edit_message_text(error)
            return
        await query.edit_message_reply_markup(reply_markup=None)
        try:
            if decision == "approve":
                await context.bot.send_message(payment["user_id"],
                    f"✅ پرداخت شما تأیید شد.\nاشتراک VIP تا {payment['vip_until']} فعال است.")
            else:
                await context.bot.send_message(payment["user_id"],
                    "❌ رسید پرداخت تأیید نشد. لطفاً با پشتیبانی تماس بگیرید و رسید معتبر ارسال کنید.")
        except Exception:
            logger.exception("Could not notify user after payment decision")
        await query.edit_message_text(
            f"درخواست {payment_id} بررسی شد: {'تأیید' if decision == 'approve' else 'رد'}."
        )

async def media_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = get_user(user_id)
    payment_id = user.get("pending_payment")
    if not payment_id:
        await update.message.reply_text("برای ارسال رسید، ابتدا از بخش خرید VIP یک پلن انتخاب کنید.")
        return
    db = load_db()
    payment = db["payments"].get(payment_id)
    if not payment or payment.get("status") != "awaiting_receipt":
        await update.message.reply_text("درخواست پرداخت فعالی پیدا نشد. لطفاً دوباره پلن را انتخاب کنید.")
        return
    if update.message.photo:
        file_id = update.message.photo[-1].file_id
    elif update.message.document:
        file_id = update.message.document.file_id
    else:
        await update.message.reply_text("لطفاً تصویر یا فایل رسید را ارسال کنید.")
        return
    if not set_payment_receipt(payment_id, file_id):
        await update.message.reply_text("ثبت رسید انجام نشد؛ لطفاً دوباره تلاش کنید.")
        return
    plan = PLANS[payment["plan_key"]]
    caption = (f"🧾 رسید پرداخت جدید\nشناسه: {payment_id}\n"
               f"کاربر: {user_id}\nپلن: {plan['title']}\n"
               f"مبلغ: {plan['price']} {plan['currency']}\n"
               f"برای فعال‌سازی، رسید را بررسی کنید.")
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ تأیید پرداخت", callback_data=f"pay:approve:{payment_id}"),
        InlineKeyboardButton("❌ رد پرداخت", callback_data=f"pay:reject:{payment_id}")
    ]])
    try:
        if update.message.photo:
            await context.bot.send_photo(ADMIN_ID, file_id, caption=caption, reply_markup=keyboard)
        else:
            await context.bot.send_document(ADMIN_ID, file_id, caption=caption, reply_markup=keyboard)
    except Exception:
        logger.exception("Receipt forwarding to admin failed")
        await update.message.reply_text("رسید ثبت شد، اما ارسال آن برای مدیر ناموفق بود. لطفاً با پشتیبانی تماس بگیرید.")
        return
    await update.message.reply_text("رسید دریافت و برای مدیر ارسال شد. اشتراک پس از تأیید مدیر فعال می‌شود.")

async def send_daily_reports(context: ContextTypes.DEFAULT_TYPE):
    today = datetime.now(TEHRAN_TZ).strftime("%Y-%m-%d")
    for uid, user in get_all_users().items():
        if not user.get("daily_report", True):
            continue
        try:
            await context.bot.send_message(int(uid),
                f"📅 گزارش روزانه MR RAHPEIMA CAPITAL\nتاریخ: {today}\n"
                "برای دریافت قیمت و تحلیل معتبر، از منوی ربات نماد موردنظر را انتخاب کنید.\n"
                "قیمت یا خبر تأییدنشده در این گزارش درج نمی‌شود.")
        except Exception:
            logger.warning("Daily report failed for user %s", uid)

async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    text = update.message.text.strip()
    user_id = update.effective_user.id
    user = get_user(user_id)

    if text == "🔙 بازگشت به منوی اصلی":
        await send_main_menu(update); return

    if text in SUBMENUS:
        await update.message.reply_text(f"بخش {text}\nیکی از گزینه‌های زیر را انتخاب کنید:",
                                        reply_markup=submenu_keyboard(text)); return

    plan_key = plan_key_from_title(text)
    if plan_key:
        plan = PLANS[plan_key]
        payment = create_payment(user_id, plan_key)
        if plan["currency"] == "تومان":
            pay_info = f"شماره کارت: {CARD_NUMBER}\nبه نام: {CARD_OWNER}"
        else:
            pay_info = f"کیف پول: {USDT_WALLET}\nشبکه: {USDT_NETWORK}"
        await update.message.reply_text(
            f"💎 {plan['title']}\nمبلغ: {plan['price']:,} {plan['currency']}\n"
            f"{pay_info}\n\nپس از پرداخت، تصویر یا فایل رسید را همین‌جا ارسال کنید.\n"
            "فعال‌سازی VIP فقط پس از بررسی و تأیید مدیر انجام می‌شود.",
            reply_markup=back_keyboard())
        return

    if text in ("وضعیت اشتراک من","وضعیت اشتراک VIP"):
        user = get_user(user_id)
        if is_vip_active(user):
            await update.message.reply_text(f"اشتراک VIP فعال است تا:\n{user['vip_until']}", reply_markup=back_keyboard())
        else:
            await update.message.reply_text("در حال حاضر اشتراک VIP فعال ندارید.", reply_markup=back_keyboard())
        return

    if text in ("مشاهده اطلاعات حساب","تعداد استفاده رایگان"):
        user = get_user(user_id)
        remain = max(0, FREE_QUOTA_LIMIT-int(user.get("usage",0)))
        await update.message.reply_text(
            f"شناسه: {user_id}\nنام: {user.get('first_name') or 'ثبت نشده'}\n"
            f"استفاده رایگان باقی‌مانده: {remain}\nVIP: {'فعال' if is_vip_active(user) else 'غیرفعال'}",
            reply_markup=back_keyboard())
        return

    if text == "سوابق پرداخت":
        db = load_db()
        ids = user.get("payment_history", [])
        rows = [db["payments"][pid] for pid in ids if pid in db["payments"]]
        if not rows:
            await update.message.reply_text("سابقه پرداختی ثبت نشده.", reply_markup=back_keyboard())
        else:
            lines = ["سوابق پرداخت:"]
            for p in rows[-10:]:
                lines.append(f"{p['plan_title']} | {p['amount']} {p['currency']} | {p['status']}")
            await update.message.reply_text("\n".join(lines), reply_markup=back_keyboard())
        return

    if text in ("کد دعوت من","لینک دعوت من"):
        me = await context.bot.get_me()
        await update.message.reply_text(
            f"🎁 لینک دعوت شما:\n{referral_link(me.username,user_id)}\n"
            f"با {REFERRAL_TARGET} دعوت موفق، {REFERRAL_REWARD_DAYS} روز VIP هدیه می‌گیرید.",
            reply_markup=back_keyboard())
        return

    if text == "تعداد دعوت‌های موفق":
        await update.message.reply_text(f"دعوت‌های موفق: {user.get('referrals',0)}", reply_markup=back_keyboard())
        return

    if text == "جایزه دعوت دوستان":
        await update.message.reply_text(f"به ازای هر {REFERRAL_TARGET} دعوت معتبر، {REFERRAL_REWARD_DAYS} روز VIP دریافت می‌کنید.",
                                        reply_markup=back_keyboard()); return

    if text == "راهنمای پرداخت":
        await update.message.reply_text("یک پلن را از منوی خرید VIP انتخاب کنید، پرداخت را انجام دهید و رسید را ارسال کنید. فعال‌سازی فقط با تأیید مدیر است.",
                                        reply_markup=back_keyboard()); return

    if text == "🔮 فال روزانه من":
        fortunes = [
            "امروز زمان خوبی برای نظم‌دادن به برنامه‌ها و تصمیم‌های نیمه‌تمام است.",
            "با آرامش و بررسی جزئیات، می‌توانی یک قدم مفید به جلو برداری.",
            "امروز به جای عجله، روی یک هدف مهم تمرکز کن."
        ]
        import random
        await update.message.reply_text("🔮 " + random.choice(fortunes) + "\n\nاین بخش سرگرمی است.", reply_markup=back_keyboard())
        return

    if text in ("ارتباط با پشتیبانی","📞 پشتیبانی"):
        await update.message.reply_text(f"پشتیبانی: {SUPPORT_USERNAME}\nتلفن: {SUPPORT_PHONE}", reply_markup=back_keyboard())
        return

    # Analysis entry points
    if text in ("تحلیل سریع نماد","تحلیل جامع تکنیکال","تحلیل ترکیبی هوش مصنوعی",
                "₿ انتخاب نماد رمزارز","🔝 رتبه ۱ تا ۱۰۰","🥇 ارزهای برتر بازار"):
        context.user_data["awaiting_symbol"] = True
        await update.message.reply_text("نماد یکی از ارزهای پشتیبانی‌شده Kraken را به حروف انگلیسی بفرستید؛ مانند BTC یا ETH.",
                                        reply_markup=back_keyboard()); return

    if context.user_data.get("awaiting_symbol"):
        symbol = text.upper().replace("/USD","").replace("USD","")
        context.user_data["awaiting_symbol"] = False
        if symbol not in KRAKEN_PAIRS:
            await update.message.reply_text("این نماد در فهرست فعلی Kraken ربات نیست. نمادهای پشتیبانی‌شده: " +
                                            ", ".join(KRAKEN_PAIRS.keys()), reply_markup=back_keyboard()); return
        allowed, reason = check_access(user_id)
        if not allowed:
            await update.message.reply_text("سهمیه رایگان شما تمام شده است. برای ادامه، اشتراک VIP تهیه کنید.",
                                            reply_markup=main_keyboard()); return
        result = await asyncio.to_thread(analyze_crypto, symbol, 60)
        await update.message.reply_text(analysis_text(result), reply_markup=main_keyboard()); return

    if text == "آمار کاربران" and user_id == ADMIN_ID:
        db = load_db()
        await update.message.reply_text(f"تعداد کاربران: {len(db['users'])}\nتعداد پرداخت‌ها: {len(db['payments'])}")
        return

    if text == "درخواست‌های پرداخت" and user_id == ADMIN_ID:
        db = load_db()
        pending = [p for p in db["payments"].values() if p.get("status") == "receipt_submitted"]
        if not pending:
            await update.message.reply_text("درخواست پرداخت در انتظار بررسی وجود ندارد.")
        else:
            await update.message.reply_text("\n".join(f"{p['payment_id']} | {p['user_id']} | {p['amount']} {p['currency']}" for p in pending))
        return

    if text == "📤 ارسال عکس چارت برای تحلیل AI":
        if not OPENAI_API_KEY:
            await update.message.reply_text("تحلیل تصویری هنوز فعال نیست؛ کلید OPENAI_API_KEY در تنظیمات سرویس ثبت نشده است.")
        else:
            await update.message.reply_text("قابلیت تحلیل تصویر در این نسخه هنوز به سرویس بینایی متصل نشده است؛ لطفاً فعلاً از تحلیل نماد استفاده کنید.")
        return

    # Safe, honest status for menu items without connected providers
    if any(text in items for items in SUBMENUS.values()):
        await update.message.reply_text(
            "این زیرمجموعه در منو آماده است، اما منبع داده معتبر آن هنوز به ربات متصل نشده است؛ "
            "برای جلوگیری از نمایش اطلاعات ساختگی، فعلاً خروجی عددی ارائه نمی‌شود.",
            reply_markup=main_keyboard())
        return

    await update.message.reply_text("لطفاً یکی از گزینه‌های منو را انتخاب کنید.", reply_markup=main_keyboard())

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.exception("Unhandled Telegram error", exc_info=context.error)

def main():
    if not BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing in Render environment variables")
    Thread(target=run_web, daemon=True).start()
    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("admin", admin_command))
    application.add_handler(CallbackQueryHandler(callback_handler))
    application.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, media_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))
    application.add_error_handler(error_handler)
    if application.job_queue:
        application.job_queue.run_daily(
            send_daily_reports,
            time=dt_time(hour=9, minute=0, tzinfo=TEHRAN_TZ),
            name="daily_market_report"
        )
    else:
        logger.warning("JobQueue unavailable; install python-telegram-bot[job-queue]")
    logger.info("MR RAHPEIMA CAPITAL v%s starting", VERSION)
    application.run_polling(drop_pending_updates=False)

if __name__ == "__main__":
    main()
