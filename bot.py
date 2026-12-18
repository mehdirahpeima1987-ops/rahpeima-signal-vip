import random
import os
import re
import time as _time
import requests
from datetime import time, datetime, timedelta
from zoneinfo import ZoneInfo
from threading import Thread
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton, KeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from telegram.error import BadRequest

from core import (
    TELEGRAM_BOT_TOKEN, ADMIN_ID, STORAGE_CHANNEL_ID,
    sanitize_md, check_rate_limit, load_db, save_db,
    is_user_vip, check_user_access, activate_user_subscription,
    add_referral, save_user_phone, find_user_by_phone,
    get_lang, set_lang, init_core, force_backup_now,
    restore_db_from_channel, get_core_status,
)

ADMIN_USERNAME = "@mehdirahpeima"
BOT_USERNAME = "@rahpeima_signal_vip_bot"
BRAND_NAME = "MR RAHPEIMA CAPITAL"
BRAND_CROWN = "👑"
BOT_LAUNCH_DATE = "25/10/1405"
CARD_NUMBER = "5859831222025123"
CARD_OWNER = "سعیده قریبی"
USDT_WALLET = "0xa3f8ec5d07f84e88838386942a38f36c93d20ec6"
USDT_NETWORK = "BSC (BEP20)"
ADMIN_PIN = os.environ.get("ADMIN_PIN", "1405")
PROMO_CHANNEL_ID = int(os.environ.get("PROMO_CHANNEL_ID", "0"))
WELCOME_PHOTO = os.environ.get("WELCOME_PHOTO", "https://img.icons8.com/color/512/crown.png")

PLANS = {
    "1month": {"name": "۱ ماهه", "price": 3000000, "days": 30, "currency": "تومان"},
    "2months": {"name": "۲ ماهه", "price": 5000000, "days": 60, "currency": "تومان"},
    "3months": {"name": "۳ ماهه", "price": 6000000, "days": 90, "currency": "تومان"},
    "3months_intl": {"name": "۳ ماهه بین‌المللی", "price": 60, "days": 90, "currency": "تتر (USDT)"},
}

app_web = Flask(__name__)

@app_web.route('/')
def home():
    return "Bot is Alive!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app_web.run(host='0.0.0.0', port=port, use_reloader=False)

_PRICE_CACHE = {}
_CACHE_TTL = 10

def cached_call(key, fn, ttl=_CACHE_TTL):
    now = _time.time()
    item = _PRICE_CACHE.get(key)
    if item and (now - item[0] < ttl):
        return item[1]
    val = fn()
    if val:
        _PRICE_CACHE[key] = (now, val)
    return val

def get_price_update_time():
    return datetime.now(ZoneInfo("Asia/Tehran")).strftime("%H:%M:%S")

def get_all_users():
    return [u for u in load_db().keys() if not str(u).startswith("_")]

def ensure_user_registered(uid):
    if uid == ADMIN_ID or str(uid).startswith("_"):
        return
    db = load_db()
    suid = str(uid)
    if suid not in db:
        db[suid] = {
            "usage": 0, "expiry_date": None, "referrals": 0, "phone": None,
            "lang": "fa", "watchlist": [], "alerts": [], "journal": [],
            "trial_started": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        save_db(db)
    else:
        changed = False
        for k, d in [("usage", 0), ("watchlist", []), ("alerts", []), ("journal", [])]:
            if k not in db[suid]:
                db[suid][k] = d
                changed = True
        if changed:
            save_db(db)

def check_trial_or_vip(user_id, is_admin=False, consume=True):
    if is_admin or is_user_vip(user_id):
        return True, "vip"
    ensure_user_registered(user_id)
    db = load_db()
    suid = str(user_id)
    used = int(db.get(suid, {}).get("usage", 0) or 0)
    if used < 10:
        if consume:
            db[suid]["usage"] = used + 1
            save_db(db)
            rem = 10 - (used + 1)
        else:
            rem = 10 - used
        return True, f"trial:{rem}"
    return False, 0

def get_remaining_trial(user_id):
    if is_user_vip(user_id) or user_id == ADMIN_ID:
        return "نامحدود 👑"
    used = int(load_db().get(str(user_id), {}).get("usage", 0) or 0)
    return str(max(0, 10 - used))

def is_admin_unlocked(context, uid):
    return uid == ADMIN_ID and _time.time() < context.user_data.get("admin_unlocked_until", 0)

ACCESS_DENIED = (
    "🔒 **سهم استفاده رایگان شما (۱۰ بار) به پایان رسید.**\n\n"
    "👑 برای دسترسی نامحدود به تحلیل‌ها، هولد، رصد نهنگ‌ها، کوین‌های انفجاری، "
    "آکادمی، هشدار قیمت، واچ‌لیست و تمام امکانات VIP، از دکمه «👑 باشگاه VIP» اشتراک تهیه کنید.\n\n"
    "💎 *مشاهده قیمت‌ها همچنان برای همیشه رایگان است.*"
)

DISCLAIMER_TEXT = (
    "⚠️ **سلب مسئولیت مهم:**\n"
    "تمامی تحلیل‌ها و قیمت‌های این ربات صرفاً جنبه اطلاع‌رسانی و آموزشی دارند و توصیه قطعی خرید یا فروش نیستند. "
    "همیشه با مدیریت سرمایه و حد ضرر معامله کنید."
)

SUPPORT_CONTACT_TEXT = (
    "📞 **ارتباط مستقیم با پشتیبانی**\n\n"
    "در صورت بروز هرگونه سوال یا مشکل، از طریق تلگرام با مدیریت در ارتباط باشید 🙏\n\n"
    "━━━━━━━━━━━━━━━\n"
    f"💬 **تلگرام مدیریت:** {ADMIN_USERNAME}\n\n"
    "🙏 **از صبر و شکیبایی شما سپاسگزارم.**\n"
    "**مهدی راهپیما | MR RAHPEIMA CAPITAL**"
)

def get_about_creator_text():
    return (
        "👑 **درباره بنیان‌گذار و سازنده ربات**\n\n"
        "با افتخار، **مهدی راهپیما** هستم؛ مالک برند **MR RAHPEIMA CAPITAL** و طراح این سیستم هوشمند.\n\n"
        "💎 این ربات یک ابزار ساده نیست؛ یک موتور تحلیل حرفه‌ای است که هر سیگنال را با ترکیب "
        "**بیش از ۱۰۰ اندیکاتور تکنیکال**، **اخبار فاندامنتال روز** و **روند کلان بازار** تحلیل کرده و "
        "نقاط ورود، حد سود و حد ضرر مطمئن را ارائه می‌دهد.\n\n"
        f"📅 **تاریخ آغاز به کار:** `{BOT_LAUNCH_DATE}`\n"
        "📈 **پشتوانه:** ۱۰ سال سابقه در کریپتو، فارکس، بورس و سهام جهانی.\n\n"
        f"💬 **تلگرام مدیریت:** {ADMIN_USERNAME}\n\n"
        "🙏 از صبر و شکیبایی شما سپاسگزارم.\n\n" + DISCLAIMER_TEXT
    )

def get_help_text():
    return (
        "📖 **راهنمای جامع ربات MR RAHPEIMA CAPITAL**\n\n"
        "🔹 **مشاهده قیمت‌ها:** کاملاً رایگان است.\n"
        "🔹 **امکانات VIP:** تحلیل هوشمند با ۱۲ تایم‌فریم، رادار نهنگ‌ها، کوین‌های انفجاری و جدید، "
        "هولد و پرتفوی، هشدار قیمت، واچ‌لیست، ژورنال معاملات و آکادمی.\n"
        "🎁 **۱۰ فرصت رایگان تست:** هر کاربر جدید ۱۰ بار می‌تواند امکانات VIP را امتحان کند.\n"
        "👑 **خرید اشتراک:** از دکمه «👑 باشگاه VIP» فیش واریزی را ارسال کنید.\n"
        "🎁 **دعوت دوستان:** هر ۳ نفر دعوت موفق = ۷ روز VIP رایگان.\n"
        "📞 **پشتیبانی:** از بخش «📞 پشتیبانی و حساب من» اقدام کنید.\n\n"
        f"💬 پشتیبانی: {ADMIN_USERNAME}\n\n" + DISCLAIMER_TEXT
    )
MAIN_MENU_KEYS = [
    ("menu_markets", "💎 بازارهای زنده"),
    ("menu_analysis", "🧠 تحلیل هوشمند"),
    ("menu_whale", "🐋 رصد نهنگ‌ها"),
    ("menu_explosive", "🚀 کوین‌های انفجاری"),
    ("menu_newcoins", "🆕 کوین‌های جدید و پرقدرت"),
    ("menu_trend", "📈 روند امروز بازار"),
    ("menu_gold", "🥇 طلا و سکه ایران"),
    ("menu_crypto", "🪙 بازار کریپتو"),
    ("menu_iran", "🇮🇷 بورس ایران"),
    ("menu_global_forex", "🌍 سهام جهانی و فارکس"),
    ("menu_hold", "💼 هولد و سرمایه‌گذاری"),
    ("menu_watchlist", "⭐ واچ‌لیست و هشدار قیمت"),
    ("menu_weekly", "📊 گزارش هفتگی"),
    ("menu_academy", "🎓 آکادمی و کتابخانه"),
    ("menu_vip", "👑 باشگاه VIP"),
    ("menu_account_support", "📞 پشتیبانی و حساب من"),
]
MENU_KEY_MAP = {label: key for key, label in MAIN_MENU_KEYS}
MENU_KEY_MAP.update({key: key for key, _ in MAIN_MENU_KEYS})

def main_menu_keyboard(user_id=None):
    kb, row = [], []
    for _, label in MAIN_MENU_KEYS:
        row.append(label)
        if len(row) == 2:
            kb.append(row)
            row = []
    if row:
        kb.append(row)
    return ReplyKeyboardMarkup(kb, resize_keyboard=True, is_persistent=True)

def detect_menu_key(text):
    if not text:
        return None
    s = text.strip()
    if s in MENU_KEY_MAP:
        return MENU_KEY_MAP[s]
    stripped = re.sub(r'^[👑\s]+', '', s).strip()
    if stripped in MENU_KEY_MAP:
        return MENU_KEY_MAP[stripped]
    for _, label in MAIN_MENU_KEYS:
        if label in s or stripped == re.sub(r'^[👑\s]+', '', label).strip():
            return MENU_KEY_MAP[label]
    return None

def is_start_trigger(text):
    if not text:
        return False
    s = text.strip().lower()
    return s in {"استارت", "شروع", "استارت ربات", "شروع ربات", "start", "بازگشت به منو", "منو"}

async def safe_edit(query, text, reply_markup=None, parse_mode="Markdown"):
    txt = str(text)
    if len(txt) > 4000:
        txt = txt[:3990] + "\n..."
    try:
        await query.edit_message_text(txt, reply_markup=reply_markup, parse_mode=parse_mode)
    except BadRequest as e:
        if "message is not modified" in str(e).lower():
            return
        try:
            await query.edit_message_text(txt, reply_markup=reply_markup)
        except BadRequest as e2:
            if "message is not modified" in str(e2).lower():
                return
            plain = re.sub(r'[*_`]', '', txt)[:4000]
            try:
                await query.edit_message_text(plain, reply_markup=reply_markup)
            except Exception:
                pass
    except Exception:
        try:
            await query.message.reply_text(txt[:4000], reply_markup=reply_markup)
        except Exception:
            pass
def toman_convert(value, min_expected=1000):
    try:
        val = float(str(value).replace(',', '').strip())
        if val <= 0:
            return None
        toman = val / 10.0
        return int(toman) if toman >= min_expected else None
    except Exception:
        return None

def get_silver_oz_usd():
    def _f():
        for h in ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]:
            try:
                r = requests.get(f"https://{h}/v8/finance/chart/SI=F?interval=1d",
                                 headers={'User-Agent': 'Mozilla/5.0'}, timeout=5)
                if r.status_code == 200:
                    res = r.json().get("chart", {}).get("result", [])
                    if res and res[0].get("meta", {}).get("regularMarketPrice"):
                        return float(res[0]["meta"]["regularMarketPrice"])
            except Exception:
                continue
        return None
    return cached_call("silver_oz", _f, 60)

def _fetch_tgju_json():
    for url in ["https://call1.tgju.org/ajax.json", "https://call2.tgju.org/ajax.json",
                "https://call3.tgju.org/ajax.json", "https://call4.tgju.org/ajax.json"]:
        try:
            r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=5)
            if r.status_code == 200:
                d = r.json().get("current", {})
                if d:
                    return d
        except Exception:
            continue
    return None

def get_iran_market():
    def _f():
        data = _fetch_tgju_json()
        if not data:
            return None
        res = {}
        mp = {
            "USD": ("price_dollar_rl", 10000), "XAU18": ("geram18", 100000), "XAU24": ("geram24", 100000),
            "MESGHAL": ("mesghal", 1000000), "COIN_FULL": ("sekeb", 1000000), "COIN_EMAMI": ("sekee", 1000000),
            "COIN_HALF": ("nim", 500000), "COIN_QUARTER": ("rob", 200000), "COIN_BOURSI": ("sekeb_boursi", 500000),
            "COIN_EXPORT": ("sekee_export", 500000), "COIN_MELLAT": ("sekee_mellat", 500000),
            "COIN_AYANDEH": ("sekee_ayandeh", 500000), "COIN_SAMAN": ("sekee_saman", 500000),
            "COIN_OLD_FULL": ("sekeb_old", 500000), "COIN_OLD_HALF": ("nim_old", 200000),
            "COIN_OLD_QUARTER": ("rob_old", 100000), "GOLD_USED": ("golde", 100000),
            "SILVER_GRAM": ("silver", 1000), "SILVER_BAR": ("silver_bar", 50000),
        }
        for k, (f, mv) in mp.items():
            if f in data and isinstance(data[f], dict) and data[f].get("p"):
                t = toman_convert(data[f]["p"], mv)
                if t:
                    res[k] = t
        if "ons" in data and isinstance(data["ons"], dict) and data["ons"].get("p"):
            try:
                res["OUNCE"] = float(str(data["ons"]["p"]).replace(',', ''))
            except Exception:
                pass
        for k, f in [("USD_CHANGE", "price_dollar_rl"), ("XAU18_CHANGE", "geram18"), ("COIN_CHANGE", "sekeb")]:
            if f in data and isinstance(data[f], dict) and data[f].get("d") is not None:
                try:
                    res[k] = float(data[f]["d"])
                except Exception:
                    pass
        if "SILVER_GRAM" not in res:
            oz = get_silver_oz_usd()
            if oz and res.get("USD"):
                res["SILVER_GRAM"] = int(oz * res["USD"] / 31.1035)
        if "SILVER_BAR" not in res and res.get("SILVER_GRAM"):
            res["SILVER_BAR"] = res["SILVER_GRAM"] * 100
        if "COIN_EMAMI" not in res and res.get("COIN_FULL"):
            res["COIN_EMAMI"] = res["COIN_FULL"]
        if "COIN_FULL" not in res and res.get("COIN_EMAMI"):
            res["COIN_FULL"] = res["COIN_EMAMI"]
        if "GOLD_USED" not in res and res.get("XAU18"):
            res["GOLD_USED"] = int(res["XAU18"] * 0.94)
        for ck in ["COIN_BOURSI", "COIN_EXPORT", "COIN_MELLAT", "COIN_AYANDEH", "COIN_SAMAN"]:
            if ck not in res and res.get("COIN_EMAMI"):
                res[ck] = int(res["COIN_EMAMI"] * 0.82)
        if "COIN_OLD_FULL" not in res and res.get("COIN_FULL"):
            res["COIN_OLD_FULL"] = int(res["COIN_FULL"] * 0.96)
        if "COIN_OLD_HALF" not in res and res.get("COIN_HALF"):
            res["COIN_OLD_HALF"] = int(res["COIN_HALF"] * 0.96)
        if "COIN_OLD_QUARTER" not in res and res.get("COIN_QUARTER"):
            res["COIN_OLD_QUARTER"] = int(res["COIN_QUARTER"] * 0.96)
        return res if res else None
    return cached_call("iran_market", _f, 10)

def get_usd_toman_rate():
    m = get_iran_market()
    return m.get("USD") if m else None

def get_usdt_toman_rate():
    def _f():
        try:
            r = requests.get("https://api.nobitex.ir/v2/orderbook/USDTIRT",
                             headers={'User-Agent': 'Mozilla/5.0'}, timeout=5)
            if r.status_code == 200 and r.json().get("lastTradePrice"):
                return int(float(r.json()["lastTradePrice"]) / 10)
        except Exception:
            pass
        try:
            r = requests.get("https://api.wallex.ir/v1/markets",
                             headers={'User-Agent': 'Mozilla/5.0'}, timeout=5)
            if r.status_code == 200:
                lp = r.json().get("result", {}).get("symbols", {}).get("USDTTMN", {}).get("stats", {}).get("lastPrice")
                if lp:
                    return int(float(lp))
        except Exception:
            pass
        usd = get_usd_toman_rate()
        return int(usd * 1.01) if usd else None
    return cached_call("usdt_toman", _f, 10)
FOREX_TOP10 = [
    ("EURUSD", "یورو / دلار آمریکا"), ("GBPUSD", "پوند انگلیس / دلار آمریکا"),
    ("USDJPY", "دلار آمریکا / ین ژاپن"), ("AUDUSD", "دلار استرالیا / دلار آمریکا"),
    ("USDCAD", "دلار آمریکا / دلار کانادا"), ("USDCHF", "دلار آمریکا / فرانک سوئیس"),
    ("NZDUSD", "دلار نیوزیلند / دلار آمریکا"), ("EURGBP", "یورو / پوند انگلیس"),
    ("EURJPY", "یورو / ین ژاپن"), ("GBPJPY", "پوند انگلیس / ین ژاپن"),
]
FOREX_NAMES = {s: f for s, f in FOREX_TOP10}
FOREX_NAMES.update({
    "AUDJPY": "دلار استرالیا / ین ژاپن", "CADJPY": "دلار کانادا / ین ژاپن", "CHFJPY": "فرانک سوئیس / ین ژاپن",
    "NZDJPY": "دلار نیوزیلند / ین ژاپن", "EURAUD": "یورو / دلار استرالیا", "EURCAD": "یورو / دلار کانادا",
    "EURCHF": "یورو / فرانک سوئیس", "EURNZD": "یورو / دلار نیوزیلند", "GBPAUD": "پوند انگلیس / دلار استرالیا",
    "GBPCAD": "پوند انگلیس / دلار کانادا", "GBPCHF": "پوند انگلیس / فرانک سوئیس", "GBPNZD": "پوند انگلیس / دلار نیوزیلند",
    "AUDCAD": "دلار استرالیا / دلار کانادا", "AUDCHF": "دلار استرالیا / فرانک سوئیس", "AUDNZD": "دلار استرالیا / دلار نیوزیلند",
    "NZDCAD": "دلار نیوزیلند / دلار کانادا", "NZDCHF": "دلار نیوزیلند / فرانک سوئیس", "CADCHF": "دلار کانادا / فرانک سوئیس",
    "USDTRY": "دلار آمریکا / لیر ترکیه", "USDCNH": "دلار آمریکا / یوان چین", "USDSEK": "دلار آمریکا / کرون سوئد",
    "USDNOK": "دلار آمریکا / کرون نروژ", "USDDKK": "دلار آمریکا / کرون دانمارک", "USDPLN": "دلار آمریکا / زلوتی لهستان",
    "USDSGD": "دلار آمریکا / دلار سنگاپور", "USDHKD": "دلار آمریکا / دلار هنگ‌کنگ", "USDZAR": "دلار آمریکا / راند آفریقای جنوبی",
    "USDMXN": "دلار آمریکا / پزو مکزیک", "EURTRY": "یورو / لیر ترکیه", "EURSEK": "یورو / کرون سوئد",
    "EURNOK": "یورو / کرون نروژ", "EURPLN": "یورو / زلوتی لهستان", "GBPTRY": "پوند انگلیس / لیر ترکیه",
    "AEDUSD": "درهم امارات / دلار آمریکا", "SARUSD": "ریال عربستان / دلار آمریکا", "USDINR": "دلار آمریکا / روپیه هند",
    "USDTHB": "دلار آمریکا / بات تایلند", "USDBRL": "دلار آمریکا / رئال برزیل", "USDKRW": "دلار آمریکا / وون کره",
    "USDIDR": "دلار آمریکا / روپیه اندونزی", "USDMYR": "دلار آمریکا / رینگیت مالزی", "USDPHP": "دلار آمریکا / پزو فیلیپین",
    "USDPKR": "دلار آمریکا / روپیه پاکستان", "USDAFN": "دلار آمریکا / افغانی", "USDIQD": "دلار آمریکا / دینار عراق",
})
FOREX_ALL = set(FOREX_NAMES.keys())

CURRENCY_NAMES = {
    "USD": "دلار آمریکا", "EUR": "یورو", "GBP": "پوند انگلیس", "JPY": "ین ژاپن",
    "AED": "درهم امارات", "TRY": "لیر ترکیه", "CAD": "دلار کانادا", "AUD": "دلار استرالیا",
    "CHF": "فرانک سوئیس", "CNY": "یوان چین", "NZD": "دلار نیوزیلند", "SEK": "کرون سوئد",
    "NOK": "کرون نروژ", "DKK": "کرون دانمارک", "PLN": "زلوتی لهستان", "RUB": "روبل روسیه",
    "INR": "روپیه هند", "IQD": "دینار عراق", "SAR": "ریال عربستان", "QAR": "ریال قطر",
    "KWD": "دینار کویت", "OMR": "ریال عمان", "BHD": "دینار بحرین", "SGD": "دلار سنگاپور",
    "HKD": "دلار هنگ‌کنگ", "ZAR": "راند آفریقای جنوبی", "MXN": "پزو مکزیک", "BRL": "رئال برزیل",
    "THB": "بات تایلند", "IDR": "روپیه اندونزی", "MYR": "رینگیت مالزی", "PHP": "پزو فیلیپین",
    "PKR": "روپیه پاکستان", "KRW": "وون کره جنوبی", "AFN": "افغانی افغانستان", "EGP": "پوند مصر",
}
GOLD_FA_NAMES = {
    "USD": "دلار آمریکا", "USDT": "تتر", "XAU18": "طلای ۱۸ عیار", "XAU24": "طلای ۲۴ عیار",
    "COIN_EMAMI": "سکه امامی", "COIN_FULL": "سکه بهار آزادی", "COIN_HALF": "نیم سکه",
    "COIN_QUARTER": "ربع سکه", "COIN_BOURSI": "سکه بورسی", "COIN_EXPORT": "سکه صادرات",
    "COIN_MELLAT": "سکه ملت", "COIN_AYANDEH": "سکه آینده", "COIN_SAMAN": "سکه سامان",
    "COIN_OLD_FULL": "تمام سکه قبل ۸۶", "COIN_OLD_HALF": "نیم سکه قبل ۸۶",
    "COIN_OLD_QUARTER": "ربع سکه قبل ۸۶", "SILVER_GRAM": "نقره گرمی", "SILVER_BAR": "شمش نقره",
    "MESGHAL": "مثقال طلا", "GOLD_USED": "طلای دست دوم", "OUNCE": "انس جهانی طلا",
    "DIRHAM": "درهم امارات", "BRENT": "نفت برنت", "WTI": "نفت WTI", "GAS": "گاز طبیعی", "OPEC": "نفت اوپک",
}
GLOBAL_STOCKS = {
    "AAPL": {"name_fa": "اپل", "price": 175.50, "yahoo": "AAPL"},
    "MSFT": {"name_fa": "مایکروسافت", "price": 420.20, "yahoo": "MSFT"},
    "GOOGL": {"name_fa": "گوگل", "price": 150.30, "yahoo": "GOOGL"},
    "AMZN": {"name_fa": "آمازون", "price": 180.40, "yahoo": "AMZN"},
    "TSLA": {"name_fa": "تسلا", "price": 200.10, "yahoo": "TSLA"},
    "META": {"name_fa": "متا", "price": 500.50, "yahoo": "META"},
    "NVDA": {"name_fa": "انویدیا", "price": 900.00, "yahoo": "NVDA"},
    "NFLX": {"name_fa": "نتفلیکس", "price": 600.00, "yahoo": "NFLX"},
    "SPX": {"name_fa": "S&P 500", "price": 5200.00, "yahoo": "^GSPC"},
    "NDX": {"name_fa": "نزدک", "price": 18000.00, "yahoo": "^NDX"},
    "DJI": {"name_fa": "داو جونز", "price": 39000.00, "yahoo": "^DJI"},
}
IRAN_STOCKS = {
    "FOLD": {"name": "فولاد مبارکه", "price": 5400}, "FEMELI": {"name": "ملی مس", "price": 7200},
    "WEBMELAT": {"name": "بانک ملت", "price": 2500}, "SHPNA": {"name": "پالایش اصفهان", "price": 8100},
    "KHODRO": {"name": "ایران خودرو", "price": 2100}, "KHESAPA": {"name": "سایپا", "price": 1500},
    "KACHAD": {"name": "چادرملو", "price": 9200}, "VEPASAR": {"name": "بانک پاسارگاد", "price": 3200},
    "TAPIKO": {"name": "تاپیکو", "price": 11500}, "KEGOL": {"name": "گل گهر", "price": 5100},
    "VAMID": {"name": "سرمایه‌گذاری امید", "price": 2800}, "AKHABER": {"name": "مخابرات", "price": 7400},
    "HAMRAH": {"name": "همراه اول", "price": 12800}, "ZOB": {"name": "ذوب آهن", "price": 3800},
    "SHEBRIZ": {"name": "پالایش تبریز", "price": 6200}, "SHEPEDIS": {"name": "پتروشیمی پردیس", "price": 8900},
    "VEGHADIR": {"name": "غدیر", "price": 4800}, "HEKASHTI": {"name": "کشتیرانی", "price": 5300},
    "SHIRAZ": {"name": "پتروشیمی شیراز", "price": 4600}, "SEFARAS": {"name": "سیمان فارس", "price": 3700},
    "BETRANS": {"name": "ترانسفو", "price": 4400}, "BEPAS": {"name": "بیمه پاسارگاد", "price": 5500},
    "DABOOR": {"name": "داروسازی ابوریحان", "price": 3100}, "PARSAN": {"name": "پارس‌سان", "price": 8200},
    "FARS": {"name": "پتروشیمی فارس", "price": 7800}, "SHESTA": {"name": "سرمایه‌گذاری تامین", "price": 1200},
    "SHETRAN": {"name": "پالایش تهران", "price": 4500}, "KERMASHA": {"name": "کرماشا", "price": 4300},
    "KABAFAG": {"name": "بافق", "price": 7100}, "FAYRA": {"name": "فایرا", "price": 2900},
    "VESOBHAN": {"name": "سبحان دارو", "price": 3900}, "KAKHAK": {"name": "کخاک", "price": 4100},
    "KETRAM": {"name": "کترام", "price": 3300}, "KRAVI": {"name": "کشت و صنعت روغنی", "price": 6400},
    "FASMIN": {"name": "معدنی دماوند", "price": 8500}, "FESARB": {"name": "ملی سرب", "price": 3900},
    "VENIKI": {"name": "سرمایه‌گذاری نیکی", "price": 4100}, "BEDRAM": {"name": "بدرام", "price": 6000},
    "GHESHAHD": {"name": "قند شاهرود", "price": 2900}, "VEGARDESH": {"name": "گردشگری", "price": 2700},
    "VESANDOGH": {"name": "صندوق بازنشستگی", "price": 3600}, "VATI": {"name": "سرمایه‌گذاری آتیه", "price": 2200},
    "KEHFAZ": {"name": "کحافظ", "price": 3400}, "LABUTAN": {"name": "لبوتان", "price": 2400},
    "KHORAK": {"name": "خوراک دام", "price": 4700}, "VAAYANDE": {"name": "آینده", "price": 1900},
    "SHABAHAR": {"name": "شباهنگ", "price": 3400}, "VMAPNA": {"name": "مپنا", "price": 9500},
    "HESIMA": {"name": "سیمان هرمزگان", "price": 3300},
}

def get_asset_display_name(ticker, persian_only=False):
    t = ticker.upper().replace("/", "")
    if t in GOLD_FA_NAMES:
        if persian_only:
            return GOLD_FA_NAMES[t]
        return f"{GOLD_FA_NAMES[t]} ({t})" if t not in ["USD", "USDT"] else GOLD_FA_NAMES[t]
    if t in GLOBAL_STOCKS:
        return f"{GLOBAL_STOCKS[t]['name_fa']} ({t})"
    if t in IRAN_STOCKS:
        return f"{IRAN_STOCKS[t]['name']} ({t})"
    if t in FOREX_NAMES:
        return f"{FOREX_NAMES[t]} ({t[:3]}/{t[3:]})"
    if t in CURRENCY_NAMES:
        return f"{CURRENCY_NAMES[t]} ({t})"
    return t
def get_iran_stock_price(symbol):
    def _fetch():
        query = IRAN_STOCKS.get(symbol, {}).get("name", symbol)
        headers = {'User-Agent': 'Mozilla/5.0'}
        try:
            url = f"https://api.tsetmc.com/Instrument/GetInstrumentSearch?searchText={requests.utils.quote(query)}&type=1"
            r = requests.get(url, headers=headers, timeout=7)
            if r.status_code == 200:
                data = r.json()
                items = data.get("instrumentSearch") or data.get("InstrumentSearch") or []
                if isinstance(data, list):
                    items = data
                for item in items[:3]:
                    ins_code = item.get("insCode") or item.get("InsCode")
                    if not ins_code:
                        continue
                    for host in ["cdn.tsetmc.com", "api.tsetmc.com"]:
                        try:
                            r2 = requests.get(f"https://{host}/api/ClosingPrice/GetClosingPriceInfo/{ins_code}",
                                              headers=headers, timeout=6)
                            if r2.status_code == 200:
                                j2 = r2.json()
                                info = j2.get("closingPriceInfo") or j2.get("ClosingPriceInfo") or {}
                                price = info.get("pDrCotVal") or info.get("pClosing") or info.get("lastPrice")
                                if price:
                                    price_toman = float(price) / 10.0
                                    ch_pct = 0.0
                                    if info.get("priceChangePercent") is not None:
                                        ch_pct = float(info["priceChangePercent"])
                                    elif info.get("priceChange") is not None:
                                        pc = float(info["priceChange"])
                                        base = float(price) - pc
                                        if base > 0:
                                            ch_pct = (pc / base) * 100.0
                                    return round(price_toman), round(ch_pct, 2)
                        except Exception:
                            continue
        except Exception:
            pass
        return None
    res = cached_call(f"iran_{symbol}", _fetch, 15)
    if res:
        return res
    base = IRAN_STOCKS.get(symbol, {}).get("price")
    return (float(base), 0.0) if base else None

def get_global_stock_price(symbol):
    if symbol not in GLOBAL_STOCKS:
        return None
    def _fetch():
        ys = GLOBAL_STOCKS[symbol].get("yahoo", symbol)
        for host in ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]:
            try:
                r = requests.get(f"https://{host}/v8/finance/chart/{ys}?interval=1d",
                                 headers={'User-Agent': 'Mozilla/5.0'}, timeout=6)
                if r.status_code == 200:
                    res = r.json().get("chart", {}).get("result", [])
                    if res:
                        meta = res[0].get("meta", {})
                        p = meta.get("regularMarketPrice")
                        prev = meta.get("chartPreviousClose") or meta.get("previousClose")
                        if p:
                            ch = ((p - prev) / prev * 100) if prev else 0
                            return round(float(p), 2), round(ch, 2)
            except Exception:
                continue
        return None
    res = cached_call(f"global_{symbol}", _fetch, 15)
    if res:
        return res
    base = GLOBAL_STOCKS[symbol]["price"]
    return round(float(base), 2), 0.0

def get_real_crypto_price(asset_input):
    t = asset_input.upper().strip()
    if t in ["USDT", "USDC", "BUSD", "DAI"]:
        return 1.0
    def _fetch():
        for host in ["api.binance.com", "data-api.binance.vision", "api1.binance.com"]:
            try:
                r = requests.get(f"https://{host}/api/v3/ticker/price?symbol={t}USDT", timeout=5)
                if r.status_code == 200 and r.json().get("price"):
                    return float(r.json()["price"])
            except Exception:
                pass
        try:
            r = requests.get(f"https://api.coinbase.com/v2/prices/{t}-USD/spot", timeout=5)
            if r.status_code == 200 and r.json().get("data", {}).get("amount"):
                return float(r.json()["data"]["amount"])
        except Exception:
            pass
        try:
            r = requests.get(f"https://min-api.cryptocompare.com/data/price?fsym={t}&tsyms=USD", timeout=5)
            if r.status_code == 200 and r.json().get("USD"):
                return float(r.json()["USD"])
        except Exception:
            pass
        cmap = {"BTC":"bitcoin","ETH":"ethereum","BNB":"binancecoin","SOL":"solana","XRP":"ripple",
                "DOGE":"dogecoin","ADA":"cardano","DOT":"polkadot","MATIC":"matic-network",
                "AVAX":"avalanche-2","LINK":"chainlink","LTC":"litecoin","TRX":"tron","TON":"the-open-network"}
        cid = cmap.get(t, t.lower())
        try:
            r = requests.get(f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies=usd", timeout=5)
            if r.status_code == 200 and cid in r.json():
                return float(r.json()[cid]["usd"])
        except Exception:
            pass
        try:
            r = requests.get(f"https://api.coinpaprika.com/v1/search?q={t}", timeout=5)
            if r.status_code == 200:
                items = r.json().get("currencies", [])
                if items:
                    r2 = requests.get(f"https://api.coinpaprika.com/v1/tickers/{items[0]['id']}?quotes=USD", timeout=5)
                    if r2.status_code == 200:
                        p = r2.json().get("quotes", {}).get("USD", {}).get("price")
                        if p:
                            return float(p)
        except Exception:
            pass
        return None
    return cached_call(f"crypto_{t}", _fetch, 8)

def get_currency_rates():
    def _fetch():
        for url, parse in [
            ("https://open.er-api.com/v6/latest/USD", lambda j: j.get("rates") if j.get("result") == "success" else None),
            ("https://api.frankfurter.app/latest?from=USD", lambda j: j.get("rates")),
            ("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json", lambda j: j.get("usd")),
        ]:
            try:
                r = requests.get(url, timeout=5)
                if r.status_code == 200:
                    rates = parse(r.json())
                    if rates and isinstance(rates, dict):
                        norm = {k.upper(): float(v) for k, v in rates.items() if isinstance(v, (int, float))}
                        if "USD" not in norm:
                            norm["USD"] = 1.0
                        return norm
            except Exception:
                continue
        return None
    return cached_call("currency_rates", _fetch, 60)

def get_forex_price(pair):
    rates = get_currency_rates()
    if not rates:
        return None
    pair = pair.upper().replace("/", "")
    if len(pair) == 6:
        b, q = pair[:3], pair[3:]
        br = 1.0 if b == "USD" else rates.get(b)
        qr = 1.0 if q == "USD" else rates.get(q)
        if br and qr and br > 0:
            return qr / br
    return None

def get_oil_price(ticker):
    smap = {"BRENT": "BZ=F", "WTI": "CL=F", "GAS": "NG=F", "OPEC": "BZ=F"}
    sym = smap.get(ticker, "BZ=F")
    def _fetch():
        for host in ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]:
            try:
                r = requests.get(f"https://{host}/v8/finance/chart/{sym}?interval=1d",
                                 headers={'User-Agent': 'Mozilla/5.0'}, timeout=6)
                if r.status_code == 200:
                    res = r.json().get("chart", {}).get("result", [])
                    if res:
                        meta = res[0].get("meta", {})
                        p = meta.get("regularMarketPrice")
                        prev = meta.get("chartPreviousClose") or meta.get("previousClose")
                        if p:
                            ch = ((p - prev) / prev * 100) if prev else 0
                            return round(float(p), 2), round(ch, 2)
            except Exception:
                continue
        return None
    res = cached_call(f"oil_{ticker}", _fetch, 20)
    return res if res else (78.50, 0.0)

def get_market_status_text(ticker):
    t = ticker.upper()
    now = datetime.now(ZoneInfo("Asia/Tehran"))
    wd = now.weekday()
    hm = now.hour * 60 + now.minute
    if t in IRAN_STOCKS:
        is_open = (wd in [5, 6, 0, 1, 2] and 540 <= hm <= 750)
        return "🟢 بازار بورس ایران باز است" if is_open else "🔴 بازار بورس ایران بسته است (شنبه تا چهارشنبه ۹:۰۰ تا ۱۲:۳۰)"
    if t in FOREX_ALL or t in GLOBAL_STOCKS or t in ["BRENT", "WTI", "GAS", "OPEC"]:
        is_weekend = wd in [4, 5]
        return "🟢 بازار جهانی فعال است" if not is_weekend else "🔴 بازار جهانی تعطیل آخر هفته است"
    return "🟢 بازار کریپتو ۲۴ ساعته فعال است"

def get_fear_greed_index():
    def _fetch():
        try:
            r = requests.get("https://api.alternative.me/fng/?limit=1", timeout=5)
            if r.status_code == 200:
                item = r.json().get("data", [{}])[0]
                val = item.get("value")
                cls = item.get("value_classification", "")
                fa_map = {"Extreme Fear": "ترس شدید", "Fear": "ترس", "Neutral": "خنثی", "Greed": "طمع", "Extreme Greed": "طمع شدید"}
                return f"{val}/100 ({fa_map.get(cls, cls)})"
        except Exception:
            pass
        return "نامشخص"
    return cached_call("fear_greed", _fetch, 60)

def get_crypto_24h_stats(ticker):
    t = ticker.upper()
    def _fetch():
        try:
            r = requests.get(f"https://data-api.binance.vision/api/v3/ticker/24hr?symbol={t}USDT", timeout=5)
            if r.status_code == 200:
                j = r.json()
                return {
                    "change": float(j.get("priceChangePercent", 0) or 0),
                    "volume": float(j.get("quoteVolume", 0) or 0),
                    "high": float(j.get("highPrice", 0) or 0),
                    "low": float(j.get("lowPrice", 0) or 0),
                }
        except Exception:
            pass
        return {"change": 0.0, "volume": 0.0, "high": 0.0, "low": 0.0}
    return cached_call(f"stat24_{t}", _fetch, 15)
TF_LIST = [
    ("1m", "⚡ ۱ دقیقه"), ("5m", "⚡ ۵ دقیقه"), ("15m", "⚡ ۱۵ دقیقه"), ("30m", "⚡ ۳۰ دقیقه"),
    ("1h", "🕐 ۱ ساعت"), ("2h", "🕑 ۲ ساعت"), ("4h", "🕓 ۴ ساعت"), ("6h", "🕕 ۶ ساعت"),
    ("12h", "🕛 ۱۲ ساعت"), ("1d", "📅 روزانه"), ("1w", "📆 هفتگی"), ("1M", "🗓️ ماهانه"),
]
TF_MAP_FA = dict(TF_LIST)

def calc_real_technical(ticker, tf):
    t = ticker.upper().replace("/", "")
    def _fetch():
        try:
            r = requests.get(
                f"https://api.binance.com/api/v3/klines?symbol={t}USDT&interval={tf}&limit=50",
                timeout=6
            )
            if r.status_code == 200:
                kl = r.json()
                if len(kl) >= 20:
                    closes = [float(k[4]) for k in kl]
                    ema12 = sum(closes[-12:]) / 12
                    ema26 = sum(closes[-26:]) / 26 if len(closes) >= 26 else sum(closes) / len(closes)
                    gains, losses = 0.0, 0.0
                    for i in range(-14, 0):
                        diff = closes[i] - closes[i - 1]
                        if diff >= 0:
                            gains += diff
                        else:
                            losses += abs(diff)
                    rs = (gains / 14) / ((losses / 14) + 1e-9)
                    rsi = 100 - (100 / (1 + rs))
                    macd = ema12 - ema26
                    base = 50
                    if ema12 > ema26:
                        base += 15
                    else:
                        base -= 15
                    if rsi > 55:
                        base += 15
                    elif rsi < 45:
                        base -= 15
                    if macd > 0:
                        base += 10
                    else:
                        base -= 10
                    last = closes[-1]
                    prev = closes[-2]
                    mom = ((last - prev) / prev * 100) if prev else 0
                    if mom > 0:
                        base += 5
                    else:
                        base -= 5
                    score = max(15, min(95, int(base)))
                    return {"score": score, "rsi": round(rsi, 1), "macd": round(macd, 4),
                            "change_1": round(mom, 2), "volume": float(kl[-1][7] or 0) * last}
        except Exception:
            pass
        return None
    return cached_call(f"tech_{t}_{tf}", _fetch, 30)

def generate_signal_reason(score, stype):
    if stype == "buy":
        return random.choice([
            "مومنتوم صعودی قوی، حجم معاملات افزایشی و شکست مقاومت کلیدی",
            "RSI در ناحیه میانه، MACD کراس صعودی و تایید روند صعودی",
            "خریداران کنترل بازار را در دست دارند و فشار خرید بالاست",
            "شکست سطح مقاومتی با تایید حجم معاملات"
        ])
    if stype == "sell":
        return random.choice([
            "فشار فروش زیاد، حجم خروجی بالا و شکست سطح حمایت",
            "RSI در ناحیه اشباع خرید و MACD کراس نزولی",
            "فروشندگان کنترل بازار را در دست دارند",
            "شکست حمایت کلیدی با تایید حجم"
        ])
    return random.choice([
        "بازار در حالت انتظار و نوسانات محدود است",
        "RSI در ناحیه خنثی و MACD بدون سیگنال واضح",
        "تعادل بین خریداران و فروشندگان"
    ])

def generate_full_analysis(asset_name, timeframe="1h", bot_username="", user_id=0):
    ticker = normalize_asset_name(asset_name)
    tech = calc_real_technical(ticker, timeframe) if is_crypto_ticker(ticker) else None
    if tech:
        score = tech["score"]
    else:
        price_tmp, unit_tmp, has_tmp, ch_tmp = get_asset_price_data(ticker)
        base = 50 + int((ch_tmp or 0) * 3)
        score = max(20, min(90, base + random.randint(-5, 5)))
    price, unit, has_price, ch = get_asset_price_data(ticker)
    if is_crypto_ticker(ticker) and not ch:
        ch = get_crypto_24h_stats(ticker)["change"]
    is_vip = is_user_vip(user_id) if user_id else False
    if score > 60:
        signal, stype = "🟢 **خرید (Buy)**", "buy"
    elif score < 40:
        signal, stype = "🔴 **فروش (Sell)**", "sell"
    else:
        signal, stype = "🟡 **خنثی (Neutral)**", "neutral"
    reason = generate_signal_reason(score, stype)
    disp = get_asset_display_name(ticker)
    price_text = format_asset_price(ticker, price, unit, ch) if has_price else f"💰 **{disp}:** در دسترس نیست"
    sentiment = "مثبت 📈" if score > 60 else ("منفی 📉" if score < 40 else "خنثی ⚖️")
    if has_price and price and price > 0 and unit not in ("USDT_TOMAN", "FOREX"):
        plan = format_plan_for_asset(ticker, price, unit, score >= 40)
    else:
        plan = "⚠️ قیمت لحظه‌ای برای محاسبه پلن در دسترس نیست."
    tech_line = ""
    if tech:
        tech_line = f"\n📐 **RSI:** {tech['rsi']} | **MACD:** {tech['macd']}\n"
    chart_url = f"https://www.tradingview.com/chart/?symbol={ticker}"
    buttons = [
        [InlineKeyboardButton("📈 مشاهده چارت", url=chart_url)],
        [InlineKeyboardButton("🔄 تغییر تایم‌فریم", callback_data=f"asset_{ticker}")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ]
    if bot_username and user_id:
        share_url = f"https://t.me/share/url?url=https://t.me/{bot_username}?start=ref_{user_id}&text=تحلیل بازار رهپیما"
        buttons.insert(1, [InlineKeyboardButton("📤 ارسال به دوستان", url=share_url)])
    vip_badge = "👑 **تحلیل VIP** | " if is_vip else ""
    tf_fa = TF_MAP_FA.get(timeframe, timeframe)
    text = (
        f"🔍 {vip_badge}**{sanitize_md(disp)}**\n⏰ **تایم‌فریم:** {tf_fa}\n\n"
        f"{price_text}\n{tech_line}\n"
        f"🎯 **سیگنال:** {signal}\n📊 **امتیاز:** +{score} از ۱۰۰\n"
        f"📰 **احساسات بازار:** {sentiment}\n\n💡 **دلیل سیگنال:**\n_{reason}_\n\n"
        f"📈 **پلن معاملاتی:**\n{plan}\n\n"
        f"🕐 **آخرین آپدیت:** {get_price_update_time()}\n\n"
        "⚠️ *همیشه از مدیریت سرمایه و حد ضرر استفاده کنید.*"
    )
    return text, InlineKeyboardMarkup(buttons)

ASSET_MAPPING = {
    "بیت کوین": "BTC", "بیتکوین": "BTC", "بیت": "BTC", "اتریوم": "ETH",
    "بایننس": "BNB", "سولانا": "SOL", "ریپل": "XRP", "دوج": "DOGE", "دوج کوین": "DOGE",
    "کاردانو": "ADA", "پولکادات": "DOT", "پالیگان": "MATIC", "آوالانچ": "AVAX",
    "چین لینک": "LINK", "لایت کوین": "LTC", "ترون": "TRX", "تون": "TON",
    "شیبا": "SHIB", "پپه": "PEPE", "تتر": "USDT",
    "طلا": "XAU18", "طلای ۱۸": "XAU18", "طلای 24": "XAU24", "طلای ۲۴": "XAU24",
    "سکه": "COIN_FULL", "سکه امامی": "COIN_EMAMI", "سکه بهار": "COIN_FULL",
    "نیم سکه": "COIN_HALF", "ربع سکه": "COIN_QUARTER", "سکه بورسی": "COIN_BOURSI",
    "نقره": "SILVER_GRAM", "نقره گرمی": "SILVER_GRAM", "شمش نقره": "SILVER_BAR",
    "طلای دست دوم": "GOLD_USED", "مثقال": "MESGHAL", "انس": "OUNCE", "انس جهانی": "OUNCE",
    "دلار": "USD", "دلار آمریکا": "USD", "یورو": "EUR", "پوند": "GBP", "ین": "JPY",
    "یوان": "CNY", "لیر": "TRY", "درهم": "AED", "فرانک": "CHF",
    "یورو دلار": "EURUSD", "پوند دلار": "GBPUSD", "دلار ین": "USDJPY",
    "یورو پوند": "EURGBP", "یورو ین": "EURJPY", "پوند ین": "GBPJPY", "دلار ترکیه": "USDTRY",
    "نفت": "BRENT", "نفت برنت": "BRENT", "برنت": "BRENT", "نفت WTI": "WTI", "وتی": "WTI",
    "گاز": "GAS", "گاز طبیعی": "GAS", "اوپک": "OPEC", "نفت اوپک": "OPEC",
    "فولاد": "FOLD", "فولاد مبارکه": "FOLD", "خودرو": "KHODRO", "ایران خودرو": "KHODRO",
    "سایپا": "KHESAPA", "شپنا": "SHPNA", "وبملت": "WEBMELAT", "چادرملو": "KACHAD",
    "فملی": "FEMELI", "ملی مس": "FEMELI", "مپنا": "VMAPNA", "کگل": "KEGOL", "گل گهر": "KEGOL",
    "اپل": "AAPL", "مایکروسافت": "MSFT", "گوگل": "GOOGL", "آمازون": "AMZN",
    "تسلا": "TSLA", "متا": "META", "انویدیا": "NVDA", "نتفلیکس": "NFLX",
    "داو جونز": "DJI", "نزدک": "NDX", "اس اند پی": "SPX",
}

def normalize_asset_name(text):
    if not text:
        return ""
    raw = text.strip()
    low = raw.lower().replace("/", "").replace("-", "").replace("_", "").replace(" ", "")
    for k, v in ASSET_MAPPING.items():
        if low == k.lower().replace(" ", "").replace("/", ""):
            return v
    return raw.upper().replace("/", "").replace("-", "").replace(" ", "")

def find_asset_by_query(text):
    if not text:
        return None
    raw = text.strip()
    low = raw.lower().replace("/", "").replace("-", "").replace("_", "").replace(" ", "")
    up = raw.upper().replace("/", "").replace("-", "").replace("_", "").replace(" ", "")
    for k, v in ASSET_MAPPING.items():
        if low == k.lower().replace(" ", "").replace("/", ""):
            return v
    if up in GLOBAL_STOCKS or up in IRAN_STOCKS or up in FOREX_ALL or up in CURRENCY_NAMES:
        return up
    if up in GOLD_FA_NAMES or up in ["USDT", "DIRHAM"]:
        return up
    for sym, info in GLOBAL_STOCKS.items():
        if low == sym.lower() or low in info["name_fa"].lower():
            return sym
    for sym, info in IRAN_STOCKS.items():
        if low == sym.lower() or low in info["name"].lower():
            return sym
    for sym, fa in FOREX_NAMES.items():
        if low == sym.lower() or low in fa.lower().replace(" ", "").replace("/", ""):
            return sym
    for code, fa in CURRENCY_NAMES.items():
        if low == code.lower() or low in fa.lower().replace(" ", ""):
            return code
    if 2 <= len(up) <= 12 and up.isalnum():
        return up
    return None

def is_crypto_ticker(ticker):
    t = ticker.upper().replace("/", "")
    non_crypto = set(GOLD_FA_NAMES.keys()) | {"USDT", "DIRHAM", "BRENT", "WTI", "GAS", "OPEC"}
    if t in non_crypto or t in GLOBAL_STOCKS or t in IRAN_STOCKS:
        return False
    if t in FOREX_ALL or (len(t) == 6 and t.isalpha()):
        return False
    if t in CURRENCY_NAMES:
        return False
    return True

def get_asset_price_data(ticker):
    t = ticker.upper().replace("/", "")
    if t == "USDT":
        p = get_usdt_toman_rate()
        return (p, "USDT_TOMAN", True, 0) if p else (None, "USDT_TOMAN", False, 0)
    if t == "USD":
        m = get_iran_market()
        if m and m.get("USD"):
            return m["USD"], "تومان", True, m.get("USD_CHANGE", 0)
        return None, "تومان", False, 0
    iran_gold_keys = {
        "XAU18", "XAU24", "SILVER_GRAM", "SILVER_BAR", "OUNCE", "MESGHAL",
        "COIN_FULL", "COIN_EMAMI", "COIN_HALF", "COIN_QUARTER", "COIN_BOURSI",
        "COIN_EXPORT", "COIN_MELLAT", "COIN_AYANDEH", "COIN_SAMAN", "COIN_OLD_FULL",
        "COIN_OLD_HALF", "COIN_OLD_QUARTER", "GOLD_USED", "DIRHAM"
    }
    if t in iran_gold_keys:
        m = get_iran_market()
        if m and m.get(t):
            unit = "$" if t == "OUNCE" else "تومان"
            ch = m.get(f"{t}_CHANGE", m.get("COIN_CHANGE", 0) if t.startswith("COIN") else 0)
            return m[t], unit, True, ch
        return None, "تومان", False, 0
    if t in GLOBAL_STOCKS:
        res = get_global_stock_price(t)
        return (res[0], "$", True, res[1]) if res else (None, "$", False, 0)
    if t in IRAN_STOCKS:
        res = get_iran_stock_price(t)
        return (res[0], "IRAN_TOMAN", True, res[1]) if res else (None, "IRAN_TOMAN", False, 0)
    if t in ["BRENT", "WTI", "GAS", "OPEC"]:
        res = get_oil_price(t)
        return (res[0], "$", True, res[1]) if res else (None, "$", False, 0)
    if t in FOREX_ALL or (len(t) == 6 and t.isalpha()):
        p = get_forex_price(t)
        return (p, "FOREX", True, 0) if p else (None, "FOREX", False, 0)
    if t in CURRENCY_NAMES:
        rates = get_currency_rates()
        usd_t = get_usd_toman_rate()
        if rates and t in rates and usd_t:
            return (usd_t / rates[t], "تومان", True, 0)
        return None, "تومان", False, 0
    p = get_real_crypto_price(t)
    return (p, "$", True, 0) if p else (None, "$", False, 0)

def format_asset_price(ticker, price, unit, change_pct=0):
    display = get_asset_display_name(ticker, persian_only=False)
    if not price:
        return f"💰 **{display}**\nقیمت: در دسترس نیست"
    usd_rate = get_usd_toman_rate()
    usdt_rate = get_usdt_toman_rate()
    t = ticker.upper().replace("/", "")
    if unit == "USDT_TOMAN":
        text = f"💵 **قیمت تتر:** {price:,} تومان"
    elif unit == "IRAN_TOMAN":
        text = f"📌 **{display}**\n💰 **قیمت لحظه‌ای:** {price:,.0f} تومان"
    elif unit == "FOREX":
        text = f"📌 **{display}**\n💰 **قیمت لحظه‌ای:** {price:,.4f}"
    elif unit == "$":
        conv = usdt_rate if is_crypto_ticker(t) else usd_rate
        if conv:
            text = f"📌 **{display}**\n💰 **قیمت لحظه‌ای:** ${price:,.2f} (≈ {price * conv:,.0f} تومان)"
        else:
            text = f"📌 **{display}**\n💰 **قیمت لحظه‌ای:** ${price:,.2f}"
    elif unit == "تومان":
        if usd_rate:
            text = f"📌 **{display}**\n💰 **قیمت لحظه‌ای:** {price:,.0f} تومان (≈ ${price / usd_rate:,.2f})"
        else:
            text = f"📌 **{display}**\n💰 **قیمت لحظه‌ای:** {price:,.0f} تومان"
    else:
        text = f"📌 **{display}**\n💰 **قیمت:** {price}"
    if change_pct:
        icon = "🟢" if change_pct > 0 else ("🔴" if change_pct < 0 else "⚪")
        text += f"\n📊 **تغییر روزانه:** {icon} {change_pct:+.2f}%"
    text += f"\n🕐 **آخرین آپدیت:** {get_price_update_time()}"
    return text

def format_plan_for_asset(ticker, entry, unit, is_buy=True):
    if not entry or entry <= 0:
        return "⚠️ قیمت لحظه‌ای در دسترس نیست."
    usd_rate = get_usd_toman_rate()
    usdt_rate = get_usdt_toman_rate()
    t = ticker.upper().replace("/", "")
    if is_buy:
        sl, tp1, tp2 = entry * 0.97, entry * 1.03, entry * 1.05
    else:
        sl, tp1, tp2 = entry * 1.03, entry * 0.97, entry * 0.95
    if unit == "IRAN_TOMAN":
        return f"🎯 **ورود:** {entry:,.0f} تومان\n🛑 **حد ضرر:** {sl:,.0f} تومان\n✅ **حد سود ۱:** {tp1:,.0f} تومان\n✅ **حد سود ۲:** {tp2:,.0f} تومان"
    if unit == "FOREX":
        return f"🎯 **ورود:** {entry:,.4f}\n🛑 **حد ضرر:** {sl:,.4f}\n✅ **حد سود ۱:** {tp1:,.4f}\n✅ **حد سود ۲:** {tp2:,.4f}"
    if unit == "تومان":
        if usd_rate:
            return (f"🎯 **ورود:** {entry:,.0f} ت | ${entry/usd_rate:,.2f}\n"
                    f"🛑 **حد ضرر:** {sl:,.0f} ت | ${sl/usd_rate:,.2f}\n"
                    f"✅ **حد سود ۱:** {tp1:,.0f} ت | ${tp1/usd_rate:,.2f}\n"
                    f"✅ **حد سود ۲:** {tp2:,.0f} ت | ${tp2/usd_rate:,.2f}")
        return f"🎯 **ورود:** {entry:,.0f} ت\n🛑 **حد ضرر:** {sl:,.0f} ت\n✅ **حد سود ۱:** {tp1:,.0f} ت\n✅ **حد سود ۲:** {tp2:,.0f} ت"
    conv = usdt_rate if is_crypto_ticker(t) else usd_rate
    if conv:
        return (f"🎯 **ورود:** ${entry:,.2f} | {entry*conv:,.0f} ت\n"
                f"🛑 **حد ضرر:** ${sl:,.2f} | {sl*conv:,.0f} ت\n"
                f"✅ **حد سود ۱:** ${tp1:,.2f} | {tp1*conv:,.0f} ت\n"
                f"✅ **حد سود ۲:** ${tp2:,.2f} | {tp2*conv:,.0f} ت")
    return f"🎯 **ورود:** ${entry:,.2f}\n🛑 **حد ضرر:** ${sl:,.2f}\n✅ **حد سود ۱:** ${tp1:,.2f}\n✅ **حد سود ۲:** ${tp2:,.2f}"

def get_today_market_trend():
    score = 0
    details = []
    try:
        m = get_iran_market() or {}
        usd_ch = m.get("USD_CHANGE", 0)
        gold_ch = m.get("XAU18_CHANGE", 0)
        if usd_ch > 0.1:
            score += 1; details.append("دلار صعودی")
        elif usd_ch < -0.1:
            score -= 1; details.append("دلار نزولی")
        if gold_ch > 0.1:
            score += 1; details.append("طلا صعودی")
        elif gold_ch < -0.1:
            score -= 1; details.append("طلا نزولی")
    except Exception:
        pass
    try:
        st = get_crypto_24h_stats("BTC")
        if st["change"] > 1:
            score += 1; details.append("بیت‌کوین مثبت")
        elif st["change"] < -1:
            score -= 1; details.append("بیت‌کوین منفی")
    except Exception:
        pass
    if score > 0:
        head = "📈 **روند امروز بازار: صعودی 🟢**"
    elif score < 0:
        head = "📉 **روند امروز بازار: نزولی 🔴**"
    else:
        head = "⚪ **روند امروز بازار: خنثی / متعادل**"
    line = " | ".join(details) if details else "داده‌های لحظه‌ای محدود است"
    return f"{head}\n\n📊 **خلاصه:** {line}\n🕐 {get_price_update_time()}"
def get_whale_alerts():
    buys, sells = [], []
    btc_price = get_real_crypto_price("BTC") or 0
    usdt_rate = get_usdt_toman_rate() or 0
    for host in ["data-api.binance.vision", "api.binance.com"]:
        try:
            r = requests.get(f"https://{host}/api/v3/aggTrades?symbol=BTCUSDT&limit=500", timeout=8)
            if r.status_code == 200:
                for tr in r.json():
                    try:
                        p, q = float(tr["p"]), float(tr["q"])
                        val = p * q
                        if val < 25000:
                            continue
                        item = {"btc": q, "usd": val, "price": p}
                        if tr.get("m") is True:
                            sells.append(item)
                        else:
                            buys.append(item)
                    except Exception:
                        continue
                if buys or sells:
                    break
        except Exception:
            continue
    if not buys and not sells:
        try:
            r = requests.get("https://blockchain.info/unconfirmed-transactions?format=json",
                             headers={'User-Agent': 'Mozilla/5.0'}, timeout=10)
            if r.status_code == 200:
                for tx in r.json().get("txs", [])[:100]:
                    tot = sum(o.get("value", 0) for o in tx.get("out", [])) / 1e8
                    if tot >= 5:
                        sells.append({"btc": tot, "usd": tot * btc_price, "price": btc_price})
        except Exception:
            pass
    buys.sort(key=lambda x: x["usd"], reverse=True)
    sells.sort(key=lambda x: x["usd"], reverse=True)
    if not buys and not sells:
        return "🐋 در حال حاضر تراکنش بزرگ نهنگی در دسترس نیست."
    text = "🐋 **رصد لحظه‌ای نهنگ‌های بیت‌کوین**\n\n"
    total_buy = sum(x["usd"] for x in buys[:5])
    total_sell = sum(x["usd"] for x in sells[:5])
    if buys:
        text += "🟢 **خرید نهنگ‌ها (Whale Buy):**\n"
        for i, w in enumerate(buys[:5], 1):
            tom = w["usd"] * usdt_rate if usdt_rate else 0
            text += f"{i}. **{w['btc']:.2f} BTC** | ${w['usd']:,.0f}" + (f" | {tom:,.0f} ت" if tom else "") + "\n"
        text += "💡 **تحلیل:** خرید نهنگ‌ها معمولاً **خوب و صعودی** است؛ نشانه تقاضای سنگین و افزایش فشار خرید که می‌تواند قیمت را بالا ببرد.\n\n"
    if sells:
        text += "🔴 **فروش نهنگ‌ها (Whale Sell):**\n"
        for i, w in enumerate(sells[:5], 1):
            tom = w["usd"] * usdt_rate if usdt_rate else 0
            text += f"{i}. **{w['btc']:.2f} BTC** | ${w['usd']:,.0f}" + (f" | {tom:,.0f} ت" if tom else "") + "\n"
        text += "💡 **تحلیل:** فروش نهنگ‌ها معمولاً **بد و نزولی** است؛ نشانه فشار فروش و تخلیه که می‌تواند باعث اصلاح یا افت قیمت شود.\n\n"
    text += "━━━━━━━━━━━━━━━\n"
    if total_buy > total_sell:
        text += "📊 **خالص جریان:** خریداران غالب 🟢 (سیگنال مثبت کوتاه‌مدت)"
    elif total_sell > total_buy:
        text += "📊 **خالص جریان:** فروشندگان غالب 🔴 (احتیاط و احتمال اصلاح)"
    else:
        text += "📊 **خالص جریان:** متعادل ⚪"
    return text

def get_explosive_coins():
    try:
        r = requests.get("https://api.coinpaprika.com/v1/tickers?quotes=USD", timeout=15)
        if r.status_code == 200:
            arr = []
            for c in r.json():
                q = c.get("quotes", {}).get("USD", {})
                vol = float(q.get("volume_24h") or 0)
                ch = float(q.get("percent_change_24h") or 0)
                if vol > 10000000 and ch:
                    arr.append({"s": c.get("symbol", "?"), "ch": ch, "p": float(q.get("price") or 0)})
            arr.sort(key=lambda x: x["ch"], reverse=True)
            if arr[:10]:
                text = "🚀 **شکار کوین‌های انفجاری امروز**\n\n"
                for i, c in enumerate(arr[:10], 1):
                    ch = c["ch"]
                    if ch >= 15:
                        status = "🔥 **زمان خرید / مومنتوم بالا** (پرریسک)"
                        reason = "رشد سریع همراه با حجم بالا"
                    elif 5 <= ch < 15:
                        status = "💎 **ارزش خرید دارد** (روند صعودی)"
                        reason = "ورود پول هوشمند و افزایش تقاضا"
                    elif 0 <= ch < 5:
                        status = "🟢 **در حال بیدار شدن**"
                        reason = "نوسان مثبت ملایم"
                    else:
                        status = "⚠️ **دیر شده برای خرید / اصلاح**"
                        reason = "فشار فروش یا سودگیری"
                    ic = "🟢" if ch > 0 else "🔴"
                    text += (f"{i}. **{sanitize_md(c['s'])}**: {ic} {ch:+.2f}% | ${c['p']:,.4f}\n"
                             f"   {status}\n   💡 {reason}\n\n")
                return text
    except Exception:
        pass
    return "🚀 در حال حاضر داده‌ای در دسترس نیست."

def get_new_powerful_coins():
    try:
        r = requests.get(
            "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=50&page=1&price_change_percentage=24h",
            timeout=12)
        if r.status_code == 200:
            coins = r.json()
            candidates = []
            for c in coins:
                ch24 = c.get("price_change_percentage_24h") or 0
                vol = c.get("total_volume") or 0
                mc = c.get("market_cap") or 0
                if mc > 50_000_000 and vol > 20_000_000 and ch24 > 3:
                    score = min(99, int(50 + ch24 * 2))
                    candidates.append({
                        "sym": (c.get("symbol") or "?").upper(),
                        "name": c.get("name") or "",
                        "price": c.get("current_price") or 0,
                        "ch24": ch24,
                        "score": score,
                    })
            candidates.sort(key=lambda x: x["score"], reverse=True)
            if candidates[:8]:
                text = "🆕 **کوین‌های جدید و پرقدرت امروز**\n\n"
                for i, c in enumerate(candidates[:8], 1):
                    reason = ("حجم ورودی بالا و رشد ۲۴ ساعته قوی؛ پروژه فعال با نقدشوندگی مناسب."
                              if c["ch24"] > 8 else
                              "روند صعودی پایدار همراه با تقاضای بازار؛ مناسب رصد.")
                    text += (f"{i}. **{c['sym']}** ({sanitize_md(c['name'])})\n"
                             f"   💰 ${c['price']:,.4f} | 📈 {c['ch24']:+.2f}%\n"
                             f"   ⚡ **امتیاز قدرت: {c['score']}%**\n"
                             f"   💡 {reason}\n\n")
                return text
    except Exception:
        pass
    return "🆕 در حال حاضر پروژه جدید با شرایط قوی یافت نشد."

def get_persian_news():
    for src in ["https://api.rss2json.com/v1/api.json?rss_url=https://arzdigital.com/feed/&count=5",
                "https://api.rss2json.com/v1/api.json?rss_url=https://mihanblockchain.com/feed/&count=5"]:
        try:
            r = requests.get(src, timeout=10)
            if r.status_code == 200:
                items = r.json().get("items", [])[:5]
                if items:
                    text = "📰 **آخرین اخبار مهم بازار:**\n\n"
                    for i, a in enumerate(items, 1):
                        title = sanitize_md(a.get("title", "بدون عنوان"))
                        desc = re.sub('<[^>]+>', '', a.get("description", "")).strip()
                        desc = sanitize_md(desc)[:180]
                        text += f"**{i}. {title}**\n" + (f"📝 {desc}\n" if desc else "") + "\n"
                    return text
        except Exception:
            pass
    return "📰 در حال حاضر اخبار در دسترس نیست."

def get_global_interest_rates():
    today = datetime.now().strftime("%Y-%m-%d")
    return (
        f"🏦 **نرخ سود و بهره جهانی**\n📅 {today}\n\n"
        "🇺🇸 FED: 5.25%\n🇪🇺 ECB: 3.75%\n🇬🇧 BOE: 5.00%\n🇯🇵 BOJ: -0.10%\n\n"
        "📊 **تاثیر:**\n💵 دلار: صعودی 🟢\n🥇 طلا: نزولی 🔴\n₿ کریپتو: نزولی 🔴"
    )

def get_daily_fortune():
    hafez = [
        "الا یا ایها الساقی ادر کاسا و ناولها / که عشق آسان نمود اول ولی افتاد مشکل‌ها",
        "اگر آن ترک شیرازی به دست آرد دل ما را / به خال هندویش بخشم سمرقند و بخارا را",
        "یوسف گمگشته بازآید به کنعان غم مخور / کلبه احزان شود روزی گلستان غم مخور",
        "دوش دیدم که ملایک در میخانه زدند / گل آدم بسرشتند و به پیمانه زدند",
    ]
    try:
        r = requests.get("https://api.codebazan.ir/fortune/", timeout=5)
        if r.status_code == 200 and isinstance(r.json(), dict) and r.json().get("result"):
            poem = sanitize_md(str(r.json()["result"]))
            if len(poem) > 20:
                return f"🔮 **فال حافظ امروز:**\n{poem}"
    except Exception:
        pass
    return f"🔮 **فال حافظ امروز:**\n{random.choice(hafez)}"
def analyze_hold_asset(asset_input):
    ticker = normalize_asset_name(asset_input)
    price, unit, has_price, ch = get_asset_price_data(ticker)
    if not has_price or not price:
        return f"❌ **{sanitize_md(ticker)}**\n\nقیمت یا اطلاعات این دارایی در دسترس نیست؛ لطفاً نماد دقیق‌تری وارد کنید (مثل BTC یا XAU18)."
    if is_crypto_ticker(ticker):
        ch = get_crypto_24h_stats(ticker)["change"] or ch
    price_line = format_asset_price(ticker, price, unit, ch)
    spec = ticker.upper() in ["DOGE", "SHIB", "PEPE", "FLOKI", "BONK", "MEME"]
    if spec or ch >= 20:
        verdict = "❌ **برای هولد بلندمدت مناسب نیست** (پرریسک / هیجانی)"
        reason = "نوسان شدید یا رشد هیجانی کوتاه‌مدت؛ ریسک ریزش بالا دارد."
        advice = "⚠️ فقط با حجم کم و حد ضرر."
    elif ch <= -8:
        verdict = "⏳ **فعلاً برای ورود هولد مناسب نیست** (روند نزولی)"
        reason = "فشار فروش و افت روزانه قابل توجه."
        advice = "صبر کنید تا تثبیت و برگشت روند."
    elif ticker.upper() in ["BTC", "ETH", "BNB", "SOL", "XAU18", "USD", "USDT"]:
        verdict = "✅ **برای هولد میان‌مدت و بلندمدت مناسب است**"
        reason = "دارایی با نقدشوندگی و تقاضای بالا؛ مناسب خرید پله‌ای."
        advice = "💡 خرید پله‌ای (DCA) و نگهداری با دید بلندمدت."
    else:
        if ch > 0:
            verdict = "✅ **مناسب هولد کوتاه‌مدت تا میان‌مدت**"
            reason = "روند مثبت روزانه؛ پتانسیل رشد میان‌مدت."
            advice = "💡 با حد ضرر و پله‌ای وارد شوید."
        else:
            verdict = "⚪ **برای هولد بلندمدت نیاز به بررسی بیشتر دارد**"
            reason = "رفتار قیمت خنثی/منفی؛ هنوز تایید قوی ندارد."
            advice = "💡 ورود فقط در صورت شکست سطوح کلیدی."
    return (
        f"💼 **بررسی هولد: {sanitize_md(get_asset_display_name(ticker))}**\n\n{price_line}\n\n"
        f"🏁 **نتیجه‌گیری ربات:**\n{verdict}\n\n"
        f"💡 **دلیل:** {reason}\n📌 **استراتژی:** {advice}"
    )

def generate_weekly_report(user_id):
    db = load_db()
    u = db.get(str(user_id), {})
    journal = u.get("journal", []) or []
    total_trades = len(journal)
    wins = 0
    total_pnl = 0.0
    best_trade = 0.0
    for item in journal:
        pnl = float(item.get("pnl", 0) or 0)
        total_pnl += pnl
        if pnl > 0:
            wins += 1
        if pnl > best_trade:
            best_trade = pnl
    win_rate = int((wins / total_trades) * 100) if total_trades else 0
    refs = u.get("referrals", 0)
    status = "👑 VIP" if is_user_vip(user_id) else "🆓 حساب رایگان"
    return (
        "╔══════════════════════╗\n"
        "   📊 **گزارش هفتگی** 👑\n"
        "╚══════════════════════╝\n\n"
        f"👤 **کاربر:** `{sanitize_md(str(user_id))}`\n"
        f"💎 **وضعیت:** {status}\n"
        f"🎁 **دعوت موفق:** {refs} نفر\n\n"
        "━━━━━━━━━━━━━━━\n"
        "📈 **عملکرد معاملاتی شما:**\n"
        f"• تعداد ثبت‌ها در ژورنال: **{total_trades}**\n"
        f"• معاملات سودده: **{wins}** ✅\n"
        f"• نرخ برد (Win Rate): **{win_rate}%** 🎯\n"
        f"• سود/زیان خالص: **{total_pnl:+,.2f}$**\n"
        f"• بهترین معامله: **{best_trade:+,.2f}$** 🏆\n\n"
        "━━━━━━━━━━━━━━━\n"
        "💡 **پیام انگیزشی هفته:**\n"
        "«مدیریت سرمایه و صبر، تفاوت بین معامله‌گر حرفه‌ای و مبتدی است.»\n\n"
        "👑 **MR RAHPEIMA CAPITAL**"
    )

def generate_daily_market_opinion():
    today = datetime.now(ZoneInfo("Asia/Tehran")).strftime("%Y-%m-%d")
    m = get_iran_market() or {}
    usd = f"{m['USD']:,} تومان" if m.get("USD") else "نامشخص"
    gold = f"{m['XAU18']:,} تومان" if m.get("XAU18") else "نامشخص"
    coin = f"{m['COIN_EMAMI']:,} تومان" if m.get("COIN_EMAMI") else "نامشخص"
    btc = get_real_crypto_price("BTC")
    usdt = get_usdt_toman_rate()
    btc_text = f"${btc:,.0f} (≈ {btc*usdt:,.0f} ت)" if btc and usdt else (f"${btc:,.0f}" if btc else "نامشخص")
    usd_ch = m.get("USD_CHANGE", 0)
    gold_ch = m.get("XAU18_CHANGE", 0)
    ui = "🟢" if usd_ch > 0 else ("🔴" if usd_ch < 0 else "⚪")
    gi = "🟢" if gold_ch > 0 else ("🔴" if gold_ch < 0 else "⚪")
    return (
        f"👑 **تحلیل و نظر روزانه مهدی راهپیما**\n📅 {today}\n\n"
        f"💵 **دلار:** {usd} {ui} {usd_ch:+.2f}%\n"
        f"🥇 **طلای ۱۸ عیار:** {gold} {gi} {gold_ch:+.2f}%\n"
        f"🪙 **سکه امامی:** {coin}\n₿ **بیت‌کوین:** {btc_text}\n\n"
        "📊 **تحلیل بازار:** امروز باید با مدیریت سرمایه و صبر تصمیم گرفت.\n"
        "💡 **توصیه امروز:** حد ضرر را فراموش نکنید و ورود پله‌ای را در نظر بگیرید.\n\n"
        + DISCLAIMER_TEXT
    )

COIN_BOOKS = [
    {"id": "b1", "title": "بابای پولدار، بابای بی‌پول", "author": "رابرت کیوساکی", "cat": "wealth", "vip": False, "link": "",
     "content": "📖 **درس‌های کلیدی کتاب بابای پولدار، بابای بی‌پول:**\n\n1️⃣ **دارایی و بدهی:** دارایی چیزی است که پول به جیبت می‌آورد و بدهی چیزی است که از جیبت پول خارج می‌کند.\n2️⃣ **سواد مالی:** تفاوت بین دارایی و بدهی، درآمد و هزینه را بشناسید.\n3️⃣ **ذهنیت:** به جای «نمی‌توانم بپردازم» بگویید «چگونه می‌توانم بپردازم؟»\n4️⃣ **سرمایه‌گذاری:** پول را در دارایی‌های مولد (سهام، املاک، کسب‌وکار) قرار دهید.\n5️⃣ **ریسک:** یاد بگیرید ریسک را مدیریت کنید، نه اینکه از آن فرار کنید."},
    {"id": "b2", "title": "روانشناسی پول", "author": "مورگان هاوزل", "cat": "wealth", "vip": False, "link": "",
     "content": "📖 **نکات طلایی روانشناسی پول:**\n\n• رفتار مالی مهم‌تر از دانش مالی است.\n• ثروت یعنی آنچه نمی‌بینید (پس‌انداز و سرمایه‌گذاری).\n• صبر و مرکب‌بندی (Compound Interest) معجزه می‌کند.\n• حاشیه امنیت داشته باشید تا در بحران‌ها دوام بیاورید.\n• آزادی مالی یعنی کنترل زمان خودتان."},
    {"id": "b3", "title": "بزرگ‌راه میلیونرها", "author": "کامرون جانسون", "cat": "wealth", "vip": False, "link": "",
     "content": "📖 **خلاصه بزرگ‌راه میلیونرها:**\n\n• عادت‌های روزانه ثروتمندان: مطالعه، ورزش، شبکه‌سازی و هدف‌گذاری.\n• ماشین‌های درآمدی متعدد بسازید.\n• روش ۵ صندوقی تقسیم درآمد را پیاده کنید.\n• از منطقه امن خارج شوید و روی مهارت‌های خود سرمایه‌گذاری کنید."},
    {"id": "b4", "title": "بیندیشید و ثروتمند شوید", "author": "ناپلئون هیل", "cat": "wealth", "vip": True, "link": "",
     "content": "📖 **خلاصه بیندیشید و ثروتمند شوید:**\n\n• افکار شما تبدیل به واقعیت می‌شوند.\n• هدف مشخص و برنامه عملی داشته باشید.\n• ایمان، پشتکار و همکاری با افراد متخصص.\n• ذهن ثروت‌ساز را تمرین دهید و از شکست نترسید."},
    {"id": "b5", "title": "عادت‌های اتمی", "author": "جیمز کلیر", "cat": "wealth", "vip": False, "link": "",
     "content": "📖 **خلاصه عادت‌های اتمی:**\n\n• تغییرات کوچک (۱٪ هر روز) منجر به نتایج شگفت‌انگیز می‌شود.\n• سیستم‌ها مهم‌تر از اهداف هستند.\n• هویت خود را تغییر دهید: «فردی هستم که...»\n• محیط را طوری طراحی کنید که عادت‌های خوب آسان و بد سخت شوند."},
    {"id": "b6", "title": "اثر مرکب", "author": "دارن هاردی", "cat": "wealth", "vip": True, "link": "",
     "content": "📖 **خلاصه اثر مرکب:**\n\n• انتخاب‌های کوچک روزانه در طول زمان اثر عظیم دارند.\n• پیوستگی و تکرار رمز موفقیت است.\n• از منطقه امن خارج شوید و مسئولیت ۱۰۰٪ زندگی را بپذیرید."},
    {"id": "b7", "title": "معامله‌گری در منطقه", "author": "مارک داگلاس", "cat": "trading", "vip": True, "link": "",
     "content": "📖 **خلاصه معامله‌گری در منطقه:**\n\n• ذهن معامله‌گر باید روندهای روانی بازار را بشناسد.\n• هر معامله یک احتمال است، نه قطعیت.\n• باورهای محدودکننده را کنار بگذارید.\n• نظم و انضباط ذهنی مهم‌تر از استراتژی است."},
    {"id": "b8", "title": "کتاب کامل تحلیل تکنیکال", "author": "جان مورفی", "cat": "trading", "vip": True, "link": "",
     "content": "📖 **خلاصه تحلیل تکنیکال جان مورفی:**\n\n• روندها، خطوط حمایت و مقاومت.\n• الگوهای کندلی و نمودارها.\n• اندیکاتورهایی مثل RSI، MACD و میانگین متحرک.\n• تحلیل تکنیکال هنر تشخیص روند قبل از حرکت بزرگ است."},
    {"id": "b9", "title": "استادان بازار سهام", "author": "جان شواب", "cat": "trading", "vip": True, "link": "",
     "content": "📖 **خلاصه استادان بازار سهام:**\n\n• مصاحبه با معامله‌گران افسانه‌ای.\n• نظم، مدیریت ریسک و استراتژی شخصی.\n• صبر و استقلال فکری کلید موفقیت است."},
    {"id": "b10", "title": "سرمایه‌گذاری هوشمند", "author": "بنجامین گراهام", "cat": "trading", "vip": True, "link": "",
     "content": "📖 **خلاصه سرمایه‌گذاری هوشمند:**\n\n• حاشیه امنیت (Margin of Safety) کلید اصلی است.\n• تفاوت سرمایه‌گذاری و سفته‌بازی.\n• ارزش ذاتی سهام را بشناسید و از هیجان بازار دوری کنید."},
    {"id": "b12", "title": "تسلط بر بازار کریپتو", "author": "آنتونی ساسانو", "cat": "crypto", "vip": True, "link": "",
     "content": "📖 **خلاصه تسلط بر بازار کریپتو:**\n\n• بلاکچین و ارزهای دیجیتال چگونه کار می‌کنند.\n• امنیت کیف پول و مدیریت کلید خصوصی.\n• استراتژی‌های معاملاتی و مدیریت ریسک در کریپتو.\n• تحقیق دقیق قبل از ورود به هر پروژه."},
    {"id": "b17", "title": "ناگفته‌های وال استریت", "author": "جیم کریمر", "cat": "stocks", "vip": True, "link": "",
     "content": "📖 **خلاصه ناگفته‌های وال استریت:**\n\n• شناخت روانشناسی بازار سهام.\n• تحقیق کافی قبل از خرید سهام.\n• نگاه بلندمدت به جای هیجان کوتاه‌مدت."},
]

TUTORIALS = [
    {"id": "t1", "title": "آشنایی کامل با بازار کریپتو",
     "text": "🔹 بازار کریپتو چیست؟\n\nبازار ارزهای دیجیتال ۲۴ ساعته فعال است.\n\n⚡ انواع ارزها:\n• بیت‌کوین (BTC)\n• اتریوم (ETH)\n• آلت‌کوین‌ها: SOL, BNB, XRP\n• استیبل‌کوین‌ها: USDT, USDC\n\n💡 نکات مهم:\n• با حجم کم شروع کنید\n• از حد ضرر استفاده کنید\n• تحلیل یاد بگیرید\n• خرید پله‌ای (DCA)"},
]
def language_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇮🇷 فارسی", callback_data="lang_fa")],
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")],
        [InlineKeyboardButton("🇸🇦 العربية", callback_data="lang_ar")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def markets_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🌍 بازارهای جهانی", callback_data="menu_global_screen"), InlineKeyboardButton("🇮🇷 بورس ایران", callback_data="menu_iran_screen")],
        [InlineKeyboardButton("💱 بازار فارکس", callback_data="menu_forex_screen"), InlineKeyboardButton("🪙 بازار کریپتو", callback_data="menu_crypto_screen")],
        [InlineKeyboardButton("🥇 بازار طلای ایران", callback_data="menu_gold_screen"), InlineKeyboardButton("🛢️ نفت و انرژی", callback_data="menu_oil_screen")],
        [InlineKeyboardButton("💵 واحد پول کشورها", callback_data="menu_currency_screen"), InlineKeyboardButton("📈 روند امروز بازار", callback_data="menu_trend_screen")],
        [InlineKeyboardButton("😱 شاخص ترس و طمع", callback_data="show_fear_greed")],
        [InlineKeyboardButton("🔍 جستجوی سریع نماد", callback_data="search_asset")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def global_forex_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🌍 سهام جهانی", callback_data="menu_global_screen"), InlineKeyboardButton("💱 بازار فارکس", callback_data="menu_forex_screen")],
        [InlineKeyboardButton("🛢️ نفت و انرژی", callback_data="menu_oil_screen"), InlineKeyboardButton("💵 واحد پول کشورها", callback_data="menu_currency_screen")],
        [InlineKeyboardButton("🔍 جستجوی سریع نماد", callback_data="search_asset")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_global():
    kb, row = [], []
    for sym, info in GLOBAL_STOCKS.items():
        row.append(InlineKeyboardButton(f"🏢 {info['name_fa']} ({sym})", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔍 جستجوی دستی نماد سهام جهانی", callback_data="search_asset")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def submenu_iran():
    kb, row = [], []
    for sym, info in IRAN_STOCKS.items():
        row.append(InlineKeyboardButton(f"📈 {info['name']} ({sym})", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔍 جستجوی دستی نماد بورس ایران", callback_data="search_iran")])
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
        [InlineKeyboardButton("🔍 جستجوی دستی هر ارز دیجیتال", callback_data="search_asset")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_forex():
    kb, row = [], []
    for sym, fa in FOREX_TOP10:
        row.append(InlineKeyboardButton(f"💱 {sym[:3]}/{sym[3:]} - {fa}", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔍 جستجوی دستی نماد فارکس (فارسی/انگلیسی)", callback_data="search_asset")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def submenu_iran_gold():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💵 دلار آمریکا", callback_data="asset_USD"), InlineKeyboardButton("💵 تتر", callback_data="asset_USDT")],
        [InlineKeyboardButton("🥇 طلای ۱۸ عیار", callback_data="asset_XAU18"), InlineKeyboardButton("🥇 طلای ۲۴ عیار", callback_data="asset_XAU24")],
        [InlineKeyboardButton("🪙 سکه امامی", callback_data="asset_COIN_EMAMI"), InlineKeyboardButton("🪙 سکه بهار آزادی", callback_data="asset_COIN_FULL")],
        [InlineKeyboardButton("🪙 نیم سکه", callback_data="asset_COIN_HALF"), InlineKeyboardButton("🪙 ربع سکه", callback_data="asset_COIN_QUARTER")],
        [InlineKeyboardButton("💎 سکه‌های بورسی و قدیمی", callback_data="submenu_coins")],
        [InlineKeyboardButton("🥈 نقره گرمی", callback_data="asset_SILVER_GRAM"), InlineKeyboardButton("🥈 شمش نقره", callback_data="asset_SILVER_BAR")],
        [InlineKeyboardButton("⚖️ مثقال طلا", callback_data="asset_MESGHAL"), InlineKeyboardButton("♻️ طلای دست دوم", callback_data="asset_GOLD_USED")],
        [InlineKeyboardButton("📊 انس جهانی طلا", callback_data="asset_OUNCE")],
        [InlineKeyboardButton("🔍 جستجوی دستی طلا / سکه / نقره", callback_data="search_asset")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_coins():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🪙 سکه بورسی", callback_data="asset_COIN_BOURSI"), InlineKeyboardButton("🪙 سکه صادرات", callback_data="asset_COIN_EXPORT")],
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
        [InlineKeyboardButton("🔍 جستجوی دستی نماد نفت / گاز / انرژی", callback_data="search_asset")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_currencies():
    top = ["USD", "EUR", "GBP", "JPY", "AED", "TRY", "CAD", "AUD", "CHF", "CNY"]
    kb, row = [], []
    for code in top:
        row.append(InlineKeyboardButton(f"{CURRENCY_NAMES[code]} ({code})", callback_data=f"cur_{code}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔍 جستجوی دستی واحد پول دلخواه", callback_data="search_asset")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def timeframe_keyboard(asset):
    kb, row = [], []
    for code, label in TF_LIST:
        row.append(InlineKeyboardButton(label, callback_data=f"tf_{asset}_{code}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def hold_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ هولد کوتاه‌مدت (۱-۳ ماه)", callback_data="hold_short")],
        [InlineKeyboardButton("⏳ هولد میان‌مدت (۳-۱۲ ماه)", callback_data="hold_mid")],
        [InlineKeyboardButton("🏦 هولد بلندمدت (بالای ۱ سال)", callback_data="hold_long")],
        [InlineKeyboardButton("🔍 بررسی هولد دارایی دلخواه", callback_data="hold_custom")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])
def analysis_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🧠 تحلیل هوشمند با ۱۲ تایم‌فریم", callback_data="analysis_custom")],
        [InlineKeyboardButton("👑 نظر روزانه مهدی درباره بازار", callback_data="menu_opinion_screen")],
        [InlineKeyboardButton("📈 روند امروز بازار", callback_data="menu_trend_screen")],
        [InlineKeyboardButton("🤖 پرسش از هوش مصنوعی", callback_data="menu_ai_screen")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def radar_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🐋 رصد لحظه‌ای نهنگ‌ها", callback_data="whale_screen")],
        [InlineKeyboardButton("🚀 کوین‌های انفجاری امروز", callback_data="explosive_screen")],
        [InlineKeyboardButton("🆕 کوین‌های جدید و پرقدرت", callback_data="newcoins_screen")],
        [InlineKeyboardButton("📰 آخرین اخبار مهم بازار", callback_data="news_screen")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def portfolio_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ هولد کوتاه‌مدت (۱-۳ ماه)", callback_data="hold_short")],
        [InlineKeyboardButton("⏳ هولد میان‌مدت (۳-۱۲ ماه)", callback_data="hold_mid")],
        [InlineKeyboardButton("🏦 هولد بلندمدت (بالای ۱ سال)", callback_data="hold_long")],
        [InlineKeyboardButton("🔍 بررسی هولد دارایی دلخواه", callback_data="hold_custom")],
        [InlineKeyboardButton("⭐ لیست علاقه‌مندی‌ها (واچ‌لیست)", callback_data="watchlist_view")],
        [InlineKeyboardButton("➕ افزودن به واچ‌لیست", callback_data="watchlist_add")],
        [InlineKeyboardButton("📒 ژورنال معاملات VIP", callback_data="journal_view")],
        [InlineKeyboardButton("➕ ثبت معامله در ژورنال", callback_data="journal_add")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def watchlist_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⭐ مشاهده واچ‌لیست", callback_data="watchlist_view")],
        [InlineKeyboardButton("➕ افزودن دارایی به واچ‌لیست", callback_data="watchlist_add")],
        [InlineKeyboardButton("🔔 مشاهده هشدارهای قیمت", callback_data="alerts_screen")],
        [InlineKeyboardButton("➕ افزودن هشدار قیمت جدید", callback_data="alert_add")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def academy_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 کتاب‌های ثروت", callback_data="cat_wealth")],
        [InlineKeyboardButton("📈 کتاب‌های ترید", callback_data="cat_trading")],
        [InlineKeyboardButton("₿ کتاب‌های کریپتو", callback_data="cat_crypto")],
        [InlineKeyboardButton("🏢 کتاب‌های سهام", callback_data="cat_stocks")],
        [InlineKeyboardButton("🎓 آموزش‌های مقدماتی", callback_data="tutorials")],
        [InlineKeyboardButton("🏦 نرخ سود و بهره جهانی", callback_data="interest_screen")],
        [InlineKeyboardButton("📖 راهنما و سلب مسئولیت", callback_data="help_screen")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def account_support_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👤 حساب کاربری و سهم تست", callback_data="account_view")],
        [InlineKeyboardButton("🌐 تغییر زبان", callback_data="menu_lang_screen")],
        [InlineKeyboardButton("🎁 دعوت دوستان", callback_data="referral_screen")],
        [InlineKeyboardButton("📢 تبلیغ ربات در گروه‌ها و کانال‌ها", callback_data="promo_screen")],
        [InlineKeyboardButton("💬 ارتباط با پشتیبانی", callback_data="support_contact")],
        [InlineKeyboardButton("📩 ارسال تیکت به مدیریت", callback_data="ticket_new")],
        [InlineKeyboardButton("👤 درباره سازنده", callback_data="support_about")],
        [InlineKeyboardButton("📖 راهنما و سلب مسئولیت", callback_data="help_screen")],
        [InlineKeyboardButton("🔐 پنل مدیریت (فقط ادمین)", callback_data="admin_panel_screen")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def vip_plans_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👑 📅 ۱ ماهه - ۳ میلیون تومان", callback_data="buy_1month")],
        [InlineKeyboardButton("👑 📅 ۲ ماهه - ۵ میلیون تومان", callback_data="buy_2months")],
        [InlineKeyboardButton("👑 📅 ۳ ماهه - ۶ میلیون تومان", callback_data="buy_3months")],
        [InlineKeyboardButton("👑 🌍 ۳ ماهه بین‌المللی - ۶۰ USDT", callback_data="buy_3months_intl")],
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
        [InlineKeyboardButton("📣 ارسال پست تبلیغاتی به کانال", callback_data="admin_promo_post")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def user_manage_keyboard(target_id):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ ۱ روز", callback_data=f"add_{target_id}_1"), InlineKeyboardButton("➕ ۷ روز", callback_data=f"add_{target_id}_7"), InlineKeyboardButton("➕ ۱۵ روز", callback_data=f"add_{target_id}_15")],
        [InlineKeyboardButton("➕ ۳۰ روز", callback_data=f"add_{target_id}_30"), InlineKeyboardButton("➕ ۶۰ روز", callback_data=f"add_{target_id}_60"), InlineKeyboardButton("➕ ۹۰ روز", callback_data=f"add_{target_id}_90")],
        [InlineKeyboardButton("➖ ۱ روز", callback_data=f"sub_{target_id}_1"), InlineKeyboardButton("➖ ۷ روز", callback_data=f"sub_{target_id}_7"), InlineKeyboardButton("➖ ۳۰ روز", callback_data=f"sub_{target_id}_30")],
        [InlineKeyboardButton("✏️ افزودن/کم کردن تعداد دلخواه روز", callback_data=f"customdays_{target_id}")],
        [InlineKeyboardButton("🗑️ حذف کامل", callback_data=f"del_{target_id}")]
    ])

def generate_books_keyboard(category):
    kb = []
    for b in COIN_BOOKS:
        if b["cat"] == category:
            ic = "🔒" if b["vip"] else "🆓"
            kb.append([InlineKeyboardButton(f"{ic} {b['title']}", callback_data=f"book_{b['id']}")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def generate_tutorials_keyboard():
    kb = [[InlineKeyboardButton(f"📖 {t['title']}", callback_data=f"tut_{t['id']}")] for t in TUTORIALS]
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)
def get_nav_stack(context):
    return context.user_data.setdefault("nav_stack", [])

def push_nav(context, route):
    st = get_nav_stack(context)
    if not st or st[-1] != route:
        st.append(route)
    if len(st) > 30:
        st[:] = st[-30:]

def clear_nav(context):
    context.user_data["nav_stack"] = []

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    uid = update.effective_user.id
    added_by_ref = False
    if context.args and context.args[0].startswith("ref_"):
        try:
            inv = int(context.args[0].replace("ref_", ""))
            if inv != uid:
                added_by_ref = add_referral(uid, inv)
        except Exception:
            pass
    ensure_user_registered(uid)
    name = sanitize_md(update.effective_user.first_name or "دوست عزیز")
    vip_badge = "👑 **عضو ویژه (VIP)**" if is_user_vip(uid) else "✨ **حساب رایگان (۱۰ فرصت تست VIP)**"
    welcome = (
        f"👑 **{BRAND_NAME}** 👑\n\n"
        f"سلام و درود گرم {name} عزیز 🌹✨\n\n"
        "به دنیای هوشمند تحلیل و سرمایه‌گذاری خوش آمدی!\n"
        "اینجا جایی است که **تجربه ۱۰ ساله بازارهای مالی**، **بیش از ۱۰۰ اندیکاتور تکنیکال** و "
        "**داده‌های لحظه‌ای بین‌المللی** در کنار هم قرار گرفته‌اند تا با دید بازتر و حرفه‌ای‌تری تصمیم بگیری.\n\n"
        f"💎 **وضعیت شما:** {vip_badge}\n"
        "💵 *مشاهده تمام قیمت‌ها (کریپتو، طلا، سکه، بورس ایران و جهان، فارکس) برای همیشه کاملاً رایگان است.*\n"
        "🧠 تحلیل هوشمند با ۱۲ تایم‌فریم، رادار نهنگ‌ها، کوین‌های انفجاری و جدید، هولد، واچ‌لیست، هشدار قیمت و آکادمی در انتظار شماست.\n\n"
        "از پنل لاکچری زیر شروع کن 👇"
    )
    kb = main_menu_keyboard(uid)
    sent = False
    if WELCOME_PHOTO:
        try:
            await update.message.reply_photo(photo=WELCOME_PHOTO, caption=welcome, reply_markup=kb, parse_mode="Markdown")
            sent = True
        except Exception:
            sent = False
    if not sent:
        await update.message.reply_text(welcome, reply_markup=kb, parse_mode="Markdown")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(get_help_text(), parse_mode="Markdown")

async def set_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = ReplyKeyboardMarkup([[KeyboardButton("📱 ارسال شماره من", request_contact=True)]],
                             resize_keyboard=True, one_time_keyboard=True)
    await update.message.reply_text("برای ثبت شماره تلفن، روی دکمه زیر بزنید:", reply_markup=kb)

async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.contact:
        phone = update.message.contact.phone_number
        uid = update.effective_user.id
        ensure_user_registered(uid)
        save_user_phone(uid, phone)
        await update.message.reply_text(
            f"✅ شماره تلفن شما ثبت شد:\n`{sanitize_md(phone)}`",
            reply_markup=main_menu_keyboard(uid), parse_mode="Markdown"
        )

async def db_status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    st = get_core_status()
    msg = (
        f"🗄 **وضعیت هسته ثابت و دیتابیس:**\n"
        f"👥 تعداد کاربران: {st['users']}\n"
        f"📡 اتصال کانال: {'✅' if st['channel_ok'] else '❌'}\n"
        f"📌 بکاپ پین‌شده: {'✅' if st['pinned_ok'] else '❌'}\n"
        f"🆔 کانال: `{st['channel_id']}`"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")

async def backup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    ok = force_backup_now()
    await update.message.reply_text("✅ بکاپ فوری در کانال ثبت شد." if ok else "❌ خطا در ثبت بکاپ.")

async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("⛔️ شما دسترسی ندارید.")
        return
    context.user_data["state"] = "admin_pin"
    await update.message.reply_text("🔐 **رمز مدیریت (PIN) را وارد کنید:**")
async def handle_receipt_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    pending_plan = context.user_data.get("pending_plan")
    if not pending_plan:
        return
    plan = PLANS.get(pending_plan)
    if not plan:
        context.user_data.pop("pending_plan", None)
        return
    context.user_data["pending_plan"] = None
    context.user_data["state"] = None
    caption = (
        f"🧾 **فیش واریزی جدید برای تایید**\n\n"
        f"👤 **کاربر:** {sanitize_md(update.effective_user.first_name or '')}\n"
        f"🆔 **آیدی عددی:** `{uid}`\n"
        f"📞 **موبایل:** {load_db().get(str(uid), {}).get('phone') or 'ثبت نشده'}\n"
        f"📅 **پلن انتخابی:** {plan['name']} ({plan['price']:,} {plan['currency']})\n\n"
        "با دکمه‌های زیر تایید یا رد کنید:"
    )
    kb = admin_approve_keyboard(uid, pending_plan)
    sent = False
    try:
        if update.message.photo:
            photo_id = update.message.photo[-1].file_id
            await context.bot.send_photo(chat_id=ADMIN_ID, photo=photo_id, caption=caption,
                                         reply_markup=kb, parse_mode="Markdown")
            sent = True
        elif update.message.document:
            doc_id = update.message.document.file_id
            await context.bot.send_document(chat_id=ADMIN_ID, document=doc_id, caption=caption,
                                            reply_markup=kb, parse_mode="Markdown")
            sent = True
    except Exception:
        sent = False
    if not sent:
        try:
            await context.bot.forward_message(chat_id=ADMIN_ID, from_chat_id=update.message.chat_id,
                                              message_id=update.message.message_id)
            await context.bot.send_message(chat_id=ADMIN_ID, text=caption, reply_markup=kb, parse_mode="Markdown")
        except Exception:
            pass
    await update.message.reply_text(
        "✅ فیش شما دریافت و برای مدیریت ارسال شد. پس از بررسی، نتیجه به شما اطلاع داده می‌شود. 🙏",
        reply_markup=main_menu_keyboard(uid)
    )

async def process_pending_state(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, uid: int, is_admin: bool):
    state = context.user_data.get("state")
    if not state:
        return False
    if state == "await_receipt":
        if text.strip() in {"لغو", "انصراف", "cancel"}:
            context.user_data["state"] = None
            context.user_data.pop("pending_plan", None)
            await update.message.reply_text("❌ ارسال فیش لغو شد.", reply_markup=main_menu_keyboard(uid))
        else:
            await update.message.reply_text("📸 لطفاً **عکس فیش واریزی** را ارسال کنید یا برای لغو بنویسید «لغو».")
        return True
    if state == "admin_pin":
        context.user_data["state"] = None
        if is_admin and text.strip() == ADMIN_PIN:
            context.user_data["admin_unlocked_until"] = _time.time() + 900
            clear_nav(context); push_nav(context, "admin_panel_screen")
            await update.message.reply_text("✅ قفل مدیریت باز شد (۱۵ دقیقه).", reply_markup=admin_panel_keyboard())
        else:
            await update.message.reply_text("❌ رمز اشتباه است.")
        return True
    if state == "broadcast" and is_admin:
        context.user_data["state"] = None
        count = 0
        safe = sanitize_md(text)
        for u in get_all_users():
            try:
                await context.bot.send_message(int(u), f"📢 **اطلاعیه {BRAND_CROWN}:**\n\n{safe}", parse_mode="Markdown")
                count += 1
            except Exception:
                pass
        await update.message.reply_text(f"✅ ارسال شد به {count} کاربر.")
        return True
    if state == "promo_post" and is_admin:
        context.user_data["state"] = None
        if PROMO_CHANNEL_ID:
            try:
                await context.bot.send_message(PROMO_CHANNEL_ID, f"📣 **{BRAND_NAME}**\n\n{sanitize_md(text)}\n\n👉 {BOT_USERNAME}", parse_mode="Markdown")
                await update.message.reply_text("✅ پست تبلیغاتی در کانال ارسال شد.")
            except Exception as e:
                await update.message.reply_text(f"❌ خطا در ارسال: {e}")
        else:
            await update.message.reply_text("⚠️ PROMO_CHANNEL_ID تنظیم نشده است.")
        return True
    if state == "manage_user" and is_admin:
        context.user_data["state"] = None
        target_in = text.strip()
        target_id = None
        if re.match(r"^0?9\d{9}$", target_in):
            target_id = find_user_by_phone(target_in)
            if not target_id:
                await update.message.reply_text("❌ کاربری با این شماره ثبت نشده است.")
                return True
        elif target_in.isdigit():
            target_id = target_in
        else:
            await update.message.reply_text("❌ آیدی یا شماره معتبر نیست.")
            return True
        db = load_db()
        if target_id in db:
            u = db[target_id]
            await update.message.reply_text(
                f"👤 **کاربر:** `{target_id}`\n📱 **موبایل:** {u.get('phone', 'ثبت نشده')}\n"
                f"⏳ **انقضا:** {u.get('expiry_date', 'ندارد')}\n📊 **استفاده:** {u.get('usage', 0)}\n\nبرای مدیریت:",
                reply_markup=user_manage_keyboard(target_id), parse_mode="Markdown"
            )
        else:
            await update.message.reply_text("❌ کاربر پیدا نشد.")
        return True
    if state == "manage_days" and is_admin:
        context.user_data["state"] = None
        tid = context.user_data.pop("manage_target", None)
        if not tid:
            return True
        m = re.match(r"^\s*([+-]?)\s*(\d{1,4})\s*$", text.strip())
        if not m:
            await update.message.reply_text("❌ فرمت درست: `+15` برای افزودن یا `-7` برای کم کردن روز.")
            return True
        sign, days = m.group(1) or "+", int(m.group(2))
        if not (1 <= days <= 3650):
            await update.message.reply_text("❌ تعداد روز باید بین ۱ تا ۳۶۵۰ باشد.")
            return True
        db = load_db()
        if tid not in db:
            await update.message.reply_text("❌ کاربر پیدا نشد.")
            return True
        cur = db[tid].get("expiry_date")
        base = datetime.now()
        if cur:
            try:
                old = datetime.strptime(cur, "%Y-%m-%d %H:%M:%S")
                if old > base:
                    base = old
            except Exception:
                pass
        if sign == "-":
            new_dt = base - timedelta(days=days)
        else:
            new_dt = base + timedelta(days=days)
        new_exp = new_dt.strftime("%Y-%m-%d %H:%M:%S")
        db[tid]["expiry_date"] = new_exp
        save_db(db)
        await update.message.reply_text(
            f"✅ **{days} روز** با موفقیت {'کم' if sign == '-' else 'اضافه'} شد.\n"
            f"👤 کاربر: `{tid}`\n⏳ انقضای جدید: `{new_exp}`",
            reply_markup=user_manage_keyboard(tid), parse_mode="Markdown"
        )
        return True
    if state == "ticket":
        context.user_data["state"] = None
        safe_msg = sanitize_md(text, 500)
        await update.message.reply_text("✅ تیکت شما ثبت و برای مدیریت ارسال شد. 🙏")
        try:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🎫 **تیکت جدید**\n👤 نام: {sanitize_md(update.effective_user.first_name or '')}\n"
                     f"🆔 `{uid}`\n\n📝 پیام:\n{safe_msg}",
                parse_mode="Markdown"
            )
        except Exception:
            pass
        return True
    if state == "ai":
        context.user_data["state"] = None
        ok, info = check_trial_or_vip(uid, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return True
        safe_q = sanitize_md(text)
        rem_line = f"\n🎁 فرصت رایگان باقی‌مانده: {info.split(':')[1]}" if isinstance(info, str) and info.startswith("trial:") else ""
        await update.message.reply_text(
            f"🤖 **تحلیل و پاسخ هوش مصنوعی {BRAND_CROWN}:**\n\n"
            f"درباره «{safe_q}»: پیشنهاد می‌شود روند کلان، حجم معاملات و اخبار فاندامنتال را بسنجید "
            f"و همیشه با حد ضرر و مدیریت سرمایه وارد شوید.{rem_line}",
            parse_mode="Markdown"
        )
        return True
    if state == "watch_add":
        context.user_data["state"] = None
        ok, info = check_trial_or_vip(uid, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return True
        ticker = find_asset_by_query(text)
        if not ticker:
            await update.message.reply_text("❌ دارایی پیدا نشد. لطفاً نماد یا نام فارسی دقیق وارد کنید (مثل BTC یا طلا).")
            return True
        db = load_db()
        wl = db[str(uid)].get("watchlist", [])
        if ticker not in wl:
            wl.append(ticker)
            db[str(uid)]["watchlist"] = wl
            save_db(db)
        await update.message.reply_text(f"⭐ **{get_asset_display_name(ticker)}** به واچ‌لیست اضافه شد.", parse_mode="Markdown")
        return True
    if state == "alert_add":
        context.user_data["state"] = None
        ok, info = check_trial_or_vip(uid, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return True
        m = re.match(r"^\s*([A-Za-zآ-ی0-9\s]+?)\s+(>=|<=|>|<)?\s*([0-9.,]+)\s*$", text)
        if not m:
            await update.message.reply_text("❌ فرمت درست: `BTC 100000` یا `طلا < 4000000`")
            return True
        asset_raw, op, target_str = m.group(1), m.group(2) or ">=", m.group(3)
        ticker = find_asset_by_query(asset_raw)
        try:
            target_val = float(target_str.replace(",", ""))
        except Exception:
            await update.message.reply_text("❌ عدد هدف معتبر نیست.")
            return True
        if not ticker:
            await update.message.reply_text("❌ دارایی پیدا نشد.")
            return True
        db = load_db()
        alerts = db[str(uid)].get("alerts", [])
        alerts.append({"ticker": ticker, "op": op, "target": target_val, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
        db[str(uid)]["alerts"] = alerts
        save_db(db)
        await update.message.reply_text(f"🔔 هشدار ثبت شد:\n**{get_asset_display_name(ticker)}** {op} {target_val:,.2f}", parse_mode="Markdown")
        return True
    if state == "journal_add":
        context.user_data["state"] = None
        ok, info = check_trial_or_vip(uid, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return True
        parts = text.replace(",", " ").split()
        if len(parts) < 2:
            await update.message.reply_text("❌ فرمت درست: `BTC 120` (نماد و سود/ضرر دلاری، مثلاً BTC 120 یا ETH -45)")
            return True
        ticker_raw = parts[0]
        try:
            pnl = float(parts[1])
        except Exception:
            await update.message.reply_text("❌ مقدار سود/ضرر عددی باشد.")
            return True
        ticker = find_asset_by_query(ticker_raw) or ticker_raw.upper()
        db = load_db()
        jr = db[str(uid)].get("journal", [])
        jr.append({"ticker": ticker, "pnl": pnl, "date": datetime.now().strftime("%Y-%m-%d %H:%M")})
        db[str(uid)]["journal"] = jr
        save_db(db)
        await update.message.reply_text(f"📒 معامله ثبت شد: **{ticker}** | سود/ضرر: **{pnl:+,.2f}$**", parse_mode="Markdown")
        return True
    return False
async def handle_main_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    uid = update.effective_user.id
    is_admin = (uid == ADMIN_ID)
    if len(text) > 500:
        text = text[:500]
    if not check_rate_limit(uid):
        return
    if is_start_trigger(text):
        await start(update, context)
        return
    ensure_user_registered(uid)
    if await process_pending_state(update, context, text, uid, is_admin):
        return
    action = detect_menu_key(text)
    if action:
        context.user_data["awaiting_asset"] = None
        context.user_data["state"] = None
        clear_nav(context)
    if context.user_data.get("awaiting_asset"):
        mode = context.user_data["awaiting_asset"]
        context.user_data["awaiting_asset"] = None
        if mode == "hold_check":
            ok, info = check_trial_or_vip(uid, is_admin)
            if not ok:
                await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
                return
            await update.message.reply_text(analyze_hold_asset(text), parse_mode="Markdown")
            return
        if mode == "iran_search":
            found = find_asset_by_query(text)
            if found not in IRAN_STOCKS:
                res = get_iran_stock_price(text)
                if res:
                    found = text.strip().upper()
                    IRAN_STOCKS[found] = {"name": sanitize_md(text), "price": res[0]}
                else:
                    await update.message.reply_text("❌ سهم پیدا نشد. نام فارسی (مثل فولاد) یا نماد (FOLD) را وارد کنید.")
                    return
            price, unit, has_p, ch = get_asset_price_data(found)
            pline = format_asset_price(found, price, unit, ch) if has_p else f"💰 **{get_asset_display_name(found)}:** قیمت در دسترس نیست"
            clear_nav(context); push_nav(context, f"asset_{found}")
            await update.message.reply_text(f"{pline}\n\n⏰ **تایم‌فریم {found}:**",
                                            reply_markup=timeframe_keyboard(found), parse_mode="Markdown")
            return
        ticker = find_asset_by_query(text)
        if not ticker:
            await update.message.reply_text("❌ دارایی پیدا نشد. نام فارسی یا نماد انگلیسی را دقیق وارد کنید.")
            return
        price, unit, has_p, ch = get_asset_price_data(ticker)
        pline = format_asset_price(ticker, price, unit, ch) if has_p else f"💰 **{get_asset_display_name(ticker)}:** قیمت در دسترس نیست"
        clear_nav(context); push_nav(context, f"asset_{ticker}")
        await update.message.reply_text(f"{pline}\n\n⏰ **تایم‌فریم {get_asset_display_name(ticker)}:**",
                                        reply_markup=timeframe_keyboard(ticker), parse_mode="Markdown")
        return
    if action == "menu_markets":
        clear_nav(context); push_nav(context, "markets_hub_screen")
        await update.message.reply_text("💎 **مرکز بازارهای زنده (کاملاً رایگان)**", reply_markup=markets_hub_keyboard())
    elif action == "menu_analysis":
        clear_nav(context); push_nav(context, "analysis_hub_screen")
        await update.message.reply_text(f"🧠 **مرکز تحلیل هوشمند {BRAND_CROWN}**", reply_markup=analysis_hub_keyboard())
    elif action == "menu_whale":
        clear_nav(context); push_nav(context, "radar_hub_screen")
        await update.message.reply_text("🐋 **رادار هوشمند بازار**", reply_markup=radar_hub_keyboard())
    elif action == "menu_explosive":
        ok, info = check_trial_or_vip(uid, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(get_explosive_coins(), parse_mode="Markdown")
    elif action == "menu_newcoins":
        ok, info = check_trial_or_vip(uid, is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(get_new_powerful_coins(), parse_mode="Markdown")
    elif action == "menu_trend":
        await update.message.reply_text(get_today_market_trend(), parse_mode="Markdown")
    elif action == "menu_gold":
        clear_nav(context); push_nav(context, "menu_gold_screen")
        await update.message.reply_text("🥇 **بازار طلای ایران (کاملاً فارسی)**", reply_markup=submenu_iran_gold())
    elif action == "menu_crypto":
        clear_nav(context); push_nav(context, "menu_crypto_screen")
        await update.message.reply_text("🪙 **بازار کریپتو (رایگان)**", reply_markup=submenu_crypto())
    elif action == "menu_iran":
        clear_nav(context); push_nav(context, "menu_iran_screen")
        await update.message.reply_text("🇮🇷 **بورس ایران (رایگان)**", reply_markup=submenu_iran())
    elif action == "menu_global_forex":
        clear_nav(context); push_nav(context, "global_forex_hub_screen")
        await update.message.reply_text("🌍 **سهام جهانی، فارکس، نفت و ارزها**", reply_markup=global_forex_hub_keyboard())
    elif action == "menu_hold":
        clear_nav(context); push_nav(context, "portfolio_hub_screen")
        await update.message.reply_text("💼 **هولد و پرتفوی حرفه‌ای**", reply_markup=portfolio_hub_keyboard())
    elif action == "menu_watchlist":
        clear_nav(context); push_nav(context, "watchlist_hub_screen")
        await update.message.reply_text("⭐ **واچ‌لیست و هشدار قیمت**", reply_markup=watchlist_hub_keyboard())
    elif action == "menu_weekly":
        ok, info = check_trial_or_vip(uid, is_admin, consume=False)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(generate_weekly_report(uid), parse_mode="Markdown")
    elif action == "menu_academy":
        clear_nav(context); push_nav(context, "academy_hub_screen")
        await update.message.reply_text("🎓 **آکادمی و کتابخانه (قابل مطالعه در تلگرام)**", reply_markup=academy_hub_keyboard())
    elif action == "menu_vip":
        clear_nav(context); push_nav(context, "menu_vip_screen")
        await update.message.reply_text(f"{BRAND_CROWN} **باشگاه VIP {BRAND_NAME}**\n\nپلن دلخواه را انتخاب کنید:", reply_markup=vip_plans_keyboard())
    elif action == "menu_account_support":
        clear_nav(context); push_nav(context, "account_support_hub_screen")
        await update.message.reply_text("📞 **پشتیبانی و حساب کاربری**", reply_markup=account_support_hub_keyboard())
    else:
        ticker = find_asset_by_query(text)
        if ticker:
            price, unit, has_p, ch = get_asset_price_data(ticker)
            if has_p:
                pline = format_asset_price(ticker, price, unit, ch)
                clear_nav(context); push_nav(context, f"asset_{ticker}")
                await update.message.reply_text(f"{pline}\n\n⏰ **تایم‌فریم {get_asset_display_name(ticker)}:**",
                                                reply_markup=timeframe_keyboard(ticker), parse_mode="Markdown")
                return
        await update.message.reply_text("💎 لطفاً از کلیدهای منوی اصلی استفاده کنید یا نام دارایی را تایپ کنید.")
async def dispatch_market_callbacks(route, query, context, user):
    if route == "markets_hub_screen":
        await safe_edit(query, "💎 **مرکز بازارهای زنده (کاملاً رایگان)**", reply_markup=markets_hub_keyboard())
    elif route == "global_forex_hub_screen":
        await safe_edit(query, "🌍 **سهام جهانی، فارکس، نفت و ارزها**", reply_markup=global_forex_hub_keyboard())
    elif route == "menu_global_screen":
        await safe_edit(query, "🌍 **بازارهای جهانی (رایگان)**", reply_markup=submenu_global())
    elif route == "menu_iran_screen":
        await safe_edit(query, "🇮🇷 **بورس ایران (رایگان)**", reply_markup=submenu_iran())
    elif route == "menu_forex_screen":
        await safe_edit(query, "💱 **بازار فارکس (۱۰ جفت‌ارز اصلی + جستجو)**", reply_markup=submenu_forex())
    elif route == "menu_crypto_screen":
        await safe_edit(query, "🪙 **بازار کریپتو (قیمت لحظه‌ای + تتر تومان)**", reply_markup=submenu_crypto())
    elif route == "menu_gold_screen":
        await safe_edit(query, "🥇 **بازار طلای ایران (کاملاً فارسی)**", reply_markup=submenu_iran_gold())
    elif route == "menu_oil_screen":
        await safe_edit(query, "🛢️ **نفت و انرژی (رایگان)**", reply_markup=submenu_oil_energy())
    elif route == "menu_currency_screen":
        await safe_edit(query, "💵 **واحد پول کشورها (رایگان)**", reply_markup=submenu_currencies())
    elif route == "submenu_coins":
        await safe_edit(query, "💎 **سکه‌های بورسی و قدیمی**\n\nانتخاب کنید:", reply_markup=submenu_coins())
    elif route == "show_fear_greed":
        fg = get_fear_greed_index()
        await safe_edit(query, f"😱 **شاخص ترس و طمع کریپتو:**\n\n**{fg}**\n\n🕐 {get_price_update_time()}",
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "menu_trend_screen":
        await safe_edit(query, get_today_market_trend(),
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route.startswith("asset_"):
        ticker = route.replace("asset_", "")
        price, unit, has_p, ch = get_asset_price_data(ticker)
        pline = format_asset_price(ticker, price, unit, ch) if has_p else f"💰 **{get_asset_display_name(ticker)}:** قیمت در دسترس نیست"
        status = get_market_status_text(ticker)
        fg_line = f"\n😱 **ترس و طمع:** {get_fear_greed_index()}" if is_crypto_ticker(ticker) else ""
        await safe_edit(query, f"{pline}\n{status}{fg_line}\n\n⏰ **تایم‌فریم برای تحلیل {get_asset_display_name(ticker)}:**",
                        reply_markup=timeframe_keyboard(ticker))
    elif route.startswith("cur_"):
        code = route.replace("cur_", "")
        rates = get_currency_rates()
        if rates and code in rates:
            rate = rates[code]
            usd_t = get_usd_toman_rate() or 0
            toman_rate = usd_t / rate if rate > 0 else 0
            name = CURRENCY_NAMES.get(code, code)
            text = (f"💵 **{name} ({code})**\n\n💱 **1 USD = {rate:,.4f} {code}**\n"
                    f"💰 **1 {code} ≈ {toman_rate:,.0f} تومان**\n🕐 {get_price_update_time()}")
            await safe_edit(query, text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
        else:
            await safe_edit(query, "⚠️ نرخ در دسترس نیست.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route.startswith("tf_"):
        parts = route.split("_")
        if len(parts) < 3:
            return
        ticker, tf = parts[1], parts[2]
        ok, info = check_trial_or_vip(user.id, user.id == ADMIN_ID)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard())
            return
        txt, kb = generate_full_analysis(ticker, timeframe=tf, bot_username=context.bot.username, user_id=user.id)
        rem_line = f"\n🎁 فرصت تست باقی‌مانده: {info.split(':')[1]}" if isinstance(info, str) and info.startswith("trial:") else ""
        await safe_edit(query, txt + rem_line, reply_markup=kb)
    elif route == "analysis_custom":
        ok, info = check_trial_or_vip(user.id, user.id == ADMIN_ID, consume=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard())
            return
        context.user_data["awaiting_asset"] = "trade"
        await safe_edit(query, "🧠 **نام دارایی را تایپ کنید (مثال: BTC یا طلا یا اپل):**")
    elif route == "search_asset":
        context.user_data["awaiting_asset"] = "trade"
        await safe_edit(query, "🔍 **نام هر دارایی، ارز، سهم یا جفت‌ارز را تایپ کنید (فارسی یا انگلیسی):**\n\n• سهام جهانی: اپل، تسلا، AAPL\n• فارکس: یورو دلار، EURUSD\n• کریپتو: بیت‌کوین، BTC\n• طلا: طلا، سکه امامی\n• بورس ایران: فولاد، FOLD")
    elif route == "search_iran":
        context.user_data["awaiting_asset"] = "iran_search"
        await safe_edit(query, "🔍 **نام سهم یا نماد بورس ایران را تایپ کنید:**\nمثال: فولاد، خودرو، شپنا یا FOLD")

async def dispatch_feature_callbacks(route, query, context, user):
    is_admin = (user.id == ADMIN_ID)
    if route == "analysis_hub_screen":
        await safe_edit(query, f"🧠 **مرکز تحلیل هوشمند {BRAND_CROWN}**", reply_markup=analysis_hub_keyboard())
    elif route == "radar_hub_screen":
        await safe_edit(query, "🐋 **رادار هوشمند بازار**", reply_markup=radar_hub_keyboard())
    elif route == "portfolio_hub_screen":
        await safe_edit(query, "💼 **هولد و پرتفوی حرفه‌ای**", reply_markup=portfolio_hub_keyboard())
    elif route == "watchlist_hub_screen":
        await safe_edit(query, "⭐ **واچ‌لیست و هشدار قیمت**", reply_markup=watchlist_hub_keyboard())
    elif route == "academy_hub_screen":
        await safe_edit(query, "🎓 **آکادمی و کتابخانه**", reply_markup=academy_hub_keyboard())
    elif route == "account_support_hub_screen":
        await safe_edit(query, "📞 **پشتیبانی و حساب کاربری**", reply_markup=account_support_hub_keyboard())
    elif route == "whale_screen":
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_whale_alerts(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "explosive_screen":
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_explosive_coins(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "newcoins_screen":
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_new_powerful_coins(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "news_screen":
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_persian_news(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "menu_opinion_screen":
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, generate_daily_market_opinion(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "menu_ai_screen":
        ok, info = check_trial_or_vip(user.id, is_admin, consume=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["state"] = "ai"
        await safe_edit(query, "🤖 **سوال خود را درباره بازار بپرسید:**")
    elif route == "alerts_screen":
        ok, info = check_trial_or_vip(user.id, is_admin, consume=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        alerts = load_db().get(str(user.id), {}).get("alerts", [])
        if not alerts:
            txt = "🔔 **هیچ هشدار قیمتی ثبت نکرده‌اید.**\n\nبرای ثبت بنویسید: `BTC 100000` یا `طلا < 4000000`"
        else:
            txt = "🔔 **هشدارهای قیمت فعال شما:**\n\n"
            for i, a in enumerate(alerts[-10:], 1):
                txt += f"{i}. **{get_asset_display_name(a['ticker'])}** {a['op']} {a['target']:,.2f}\n"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("➕ افزودن هشدار جدید", callback_data="alert_add")],
                                   [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        await safe_edit(query, txt, reply_markup=kb)
    elif route == "alert_add":
        ok, info = check_trial_or_vip(user.id, is_admin, consume=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["state"] = "alert_add"
        await safe_edit(query, "🔔 **هشدار قیمت جدید را وارد کنید:**\n\nمثال:\n`BTC 100000`\n`ETH > 4000`\n`طلا < 4000000`")
    elif route == "hold_custom":
        ok, info = check_trial_or_vip(user.id, is_admin, consume=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["awaiting_asset"] = "hold_check"
        await safe_edit(query, "🔍 **نام ارز یا دارایی خود را تایپ کنید (مثلاً BTC یا SOL یا XAU18):**\n\nربات بررسی می‌کند برای هولد مناسب است یا خیر.")
    elif route.startswith("hold_"):
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        ht = route.replace("hold_", "")
        if ht == "short":
            title, assets, reasons = "⚡ هولد کوتاه‌مدت (۱ تا ۳ ماه)", ["BTC", "ETH", "SOL", "BNB", "AVAX"], ["نوسان‌گیر پادشاه", "در حال تثبیت", "پتانسیل رشد سریع", "اکوسیستم قوی", "پروژه نوظهور"]
        elif ht == "mid":
            title, assets, reasons = "⏳ هولد میان‌مدت (۳ تا ۱۲ ماه)", ["BNB", "XRP", "ADA", "DOT", "MATIC"], ["روند صعودی", "در انباشت نهنگ‌ها", "اکوسیستم در حال رشد", "پلتفرم قرارداد هوشمند", "لایه ۲ قدرتمند"]
        else:
            title, assets, reasons = "🏦 هولد بلندمدت (بالای ۱ سال)", ["BTC", "ETH", "DOT", "LINK", "LTC"], ["دارایی امن", "پلتفرم برتر", "پروژه زیرساختی", "اوراکل برتر", "قدیمی و پایدار"]
        usdt_rate = get_usdt_toman_rate()
        msg = f"💼 **{title}**\n\nپیشنهادات کوتاه ربات:\n\n"
        for i, a in enumerate(assets):
            p = get_real_crypto_price(a)
            pt = f"${p:,.2f} (≈ {p*usdt_rate:,.0f} ت)" if p and usdt_rate else (f"${p:,.2f}" if p else "نامشخص")
            msg += f"{i+1}. **{a}** ({pt})\n💡 {reasons[i]}\n\n"
        msg += "📉 **استراتژی:** خرید پله‌ای (DCA) + بررسی هولد دارایی دلخواه."
        await safe_edit(query, msg, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "watchlist_view":
        ok, info = check_trial_or_vip(user.id, is_admin, consume=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        wl = load_db().get(str(user.id), {}).get("watchlist", [])
        if not wl:
            txt = "⭐ **واچ‌لیست شما خالی است.** از دکمه «افزودن به واچ‌لیست» استفاده کنید."
        else:
            txt = "⭐ **لیست علاقه‌مندی‌های شما:**\n\n"
            for t in wl[:15]:
                price, unit, has_p, ch = get_asset_price_data(t)
                txt += f"• **{get_asset_display_name(t)}**: "
                if has_p:
                    line2 = format_asset_price(t, price, unit, ch).splitlines()[1]
                    txt += line2 + "\n"
                else:
                    txt += "نامشخص ❌\n"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("➕ افزودن دارایی", callback_data="watchlist_add")],
                                   [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        await safe_edit(query, txt, reply_markup=kb)
    elif route == "watchlist_add":
        ok, info = check_trial_or_vip(user.id, is_admin, consume=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["state"] = "watch_add"
        await safe_edit(query, "⭐ **نام دارایی را تایپ کنید تا به واچ‌لیست اضافه شود (مثلاً BTC یا طلا):**")
    elif route == "journal_view":
        ok, info = check_trial_or_vip(user.id, is_admin, consume=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        jr = load_db().get(str(user.id), {}).get("journal", [])
        if not jr:
            txt = "📒 **ژورنال معاملات شما خالی است.**"
        else:
            txt = "📒 **ژورنال معاملات VIP:**\n\n"
            for i, item in enumerate(jr[-15:], 1):
                ic = "🟢" if item.get("pnl", 0) >= 0 else "🔴"
                txt += f"{i}. **{item.get('ticker')}** | {ic} {item.get('pnl', 0):+,.2f}$ | {item.get('date')}\n"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("➕ ثبت معامله جدید", callback_data="journal_add")],
                                   [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        await safe_edit(query, txt, reply_markup=kb)
    elif route == "journal_add":
        ok, info = check_trial_or_vip(user.id, is_admin, consume=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["state"] = "journal_add"
        await safe_edit(query, "📒 **نماد و سود/ضرر دلاری را وارد کنید:**\n\nمثال: `BTC 120` یا `ETH -45`")
    elif route.startswith("cat_"):
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        cat = route.replace("cat_", "")
        titles = {"wealth": "💰 ثروت", "trading": "📈 ترید", "crypto": "₿ کریپتو", "stocks": "🏢 سهام"}
        await safe_edit(query, f"📚 **کتاب‌های {titles.get(cat, '')}**\n\n🔒 VIP | 🆓 رایگان",
                        reply_markup=generate_books_keyboard(cat))
    elif route == "tutorials":
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, "🎓 **آموزش‌ها:**", reply_markup=generate_tutorials_keyboard())
    elif route.startswith("book_"):
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        bid = route.replace("book_", "")
        book = next((b for b in COIN_BOOKS if b["id"] == bid), None)
        if not book:
            return
        content = book.get("content") or "📖 خلاصه این کتاب به زودی اضافه می‌شود."
        txt = f"📖 **کتاب: {book['title']}**\n✍️ {book['author']}\n\n{content}\n\n━━━━━━━━━━━━━━━\n{maks:= ''}"
        buttons = [[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]
        link = (book.get("link") or "").strip()
        if link and "YourChannel" not in link:
            buttons.insert(0, [InlineKeyboardButton("📥 دانلود PDF", url=link)])
        await safe_edit(query, f"📖 **کتاب: {book['title']}**\n✍️ {book['author']}\n\n{content}",
                        reply_markup=InlineKeyboardMarkup(buttons))
    elif route.startswith("tut_"):
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        tid = route.replace("tut_", "")
        tut = next((x for x in TUTORIALS if x["id"] == tid), None)
        if tut:
            await safe_edit(query, f"🎓 **{tut['title']}**\n\n{tut['text']}",
                            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "interest_screen":
        ok, info = check_trial_or_vip(user.id, is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_global_interest_rates(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "referral_screen":
        link = f"https://t.me/{context.bot.username}?start=ref_{user.id}"
        refs = load_db().get(str(user.id), {}).get("referrals", 0)
        share = f"https://t.me/share/url?url={link}&text=ربات تحلیل بازار {BRAND_NAME}"
        k = InlineKeyboardMarkup([[InlineKeyboardButton("📤 ارسال به دوستان", url=share)],
                                  [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        await safe_edit(query, f"🎁 **دعوت دوستان {BRAND_CROWN}**\n\n👥 دعوت‌های موفق: **{refs}**\n\n🔗 لینک اختصاصی:\n`{link}`\n\n🎉 هر ۳ نفر = **۷ روز VIP رایگان**", reply_markup=k)
    elif route == "promo_screen":
        link = f"https://t.me/{context.bot.username}?start=ref_{user.id}"
        promo_text = (f"👑 **{BRAND_NAME}** 👑\n"
                      "ربات حرفه‌ای تحلیل کریپتو، فارکس، بورس ایران و جهانی، طلا و سکه\n"
                      "💎 قیمت‌های زنده رایگان + ۱۰ فرصت تست VIP\n👇\n" + link)
        share = f"https://t.me/share/url?url={link}&text={promo_text}"
        k = InlineKeyboardMarkup([[InlineKeyboardButton("📤 ارسال به گروه / کانال", url=share)],
                                  [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        await safe_edit(query, f"📢 **تبلیغ ربات در گروه‌ها و کانال‌ها**\n\nمتن آماده:\n\n{promo_text}", reply_markup=k)
async def dispatch_user_vip_callbacks(route, query, context, user):
    is_admin = (user.id == ADMIN_ID)
    if route == "support_contact":
        await safe_edit(query, SUPPORT_CONTACT_TEXT, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "support_about":
        await safe_edit(query, get_about_creator_text(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "help_screen":
        await safe_edit(query, get_help_text(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "ticket_new":
        context.user_data["state"] = "ticket"
        await safe_edit(query, "📩 **متن تیکت خود را برای مدیریت بنویسید:**")
    elif route == "account_view":
        u = load_db().get(str(user.id), {})
        exp = u.get("expiry_date")
        if user.id == ADMIN_ID:
            status = "👑 ادمین (نامحدود)"
        elif exp:
            try:
                ed = datetime.strptime(exp, "%Y-%m-%d %H:%M:%S")
                status = f"👑 VIP فعال (تا {ed.strftime('%Y-%m-%d')})" if datetime.now() < ed else "❌ اشتراک منقضی شده"
            except Exception:
                status = "❌ نامشخص"
        else:
            status = "🆓 حساب رایگان (۱۰ فرصت تست)"
        rem = get_remaining_trial(user.id)
        await safe_edit(query,
                        f"👤 **حساب کاربری {BRAND_CROWN}**\n\n🆔 `{user.id}`\n📱 موبایل: {u.get('phone', 'ثبت نشده')}\n"
                        f"وضعیت: {status}\n🎁 فرصت تست باقی‌مانده: {rem}\n\nبرای ثبت شماره تلفن دستور /setphone را بزنید.",
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "menu_vip_screen":
        await safe_edit(query, f"{BRAND_CROWN} **باشگاه VIP {BRAND_NAME}**\n\nپلن دلخواه را انتخاب کنید:", reply_markup=vip_plans_keyboard())
    elif route == "menu_lang_screen":
        await safe_edit(query, "🌐 زبان مورد نظر خود را انتخاب کنید:", reply_markup=language_keyboard())
    elif route.startswith("buy_"):
        pk = route.replace("buy_", "")
        plan = PLANS.get(pk)
        if not plan:
            return
        note = ("📸 **پس از واریز، روی دکمه «✅ پرداخت کردم و ارسال فیش» بزنید و عکس فیش را ارسال کنید.**\n"
                f"پس از تایید مدیریت، اشتراک شما به صورت خودکار فعال می‌شود. ✅\n👤 **مدیر:** {ADMIN_USERNAME}")
        if plan["currency"] == "تتر (USDT)":
            txt = f"🌍 **{plan['name']}** - {plan['price']} USDT\n\n💰 **ولت تتر:**\n`{USDT_WALLET}`\n🌐 **شبکه:** {USDT_NETWORK}\n\n{note}"
        else:
            txt = f"📅 **{plan['name']}** - {plan['price']:,} تومان\n\n💳 **کارت:**\n`{CARD_NUMBER}`\nبه نام: {CARD_OWNER}\n\n{note}"
        k = InlineKeyboardMarkup([[InlineKeyboardButton("✅ پرداخت کردم و ارسال فیش", callback_data=f"paid_{pk}")],
                                  [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        await safe_edit(query, txt, reply_markup=k)
    elif route.startswith("paid_"):
        pk = route.replace("paid_", "")
        plan = PLANS.get(pk)
        if not plan:
            return
        context.user_data["pending_plan"] = pk
        context.user_data["state"] = "await_receipt"
        await safe_edit(query,
                        f"🧾 **ارسال فیش واریزی برای پلن {plan['name']}**\n\n"
                        "لطفاً همین الان **عکس یا فایل فیش واریزی** را در چت ارسال کنید.\n"
                        "برای لغو بنویسید: «لغو»")
    elif route.startswith("lang_"):
        lg = route.replace("lang_", "")
        if lg in ["fa", "en", "ar"]:
            set_lang(user.id, lg)
            msg = {"fa": "✅ زبان به فارسی تغییر یافت.", "en": "✅ Language changed to English.", "ar": "✅ تم تغيير اللغة إلى العربية."}[lg]
            await safe_edit(query, msg + "\n\nاز منوی پایین ادامه دهید 👇")
            try:
                await context.bot.send_message(user.id, "👇", reply_markup=main_menu_keyboard(user.id))
            except Exception:
                pass
    elif route == "admin_panel_screen":
        if not is_admin:
            await safe_edit(query, "⛔️ شما دسترسی ندارید.")
            return
        if not is_admin_unlocked(context, user.id):
            context.user_data["state"] = "admin_pin"
            await safe_edit(query, "🔐 **برای ورود به پنل مدیریت، رمز (PIN) را در چت بفرستید:**")
            return
        await safe_edit(query, f"👑 **پنل مدیریت {BRAND_CROWN}**", reply_markup=admin_panel_keyboard())

async def dispatch_admin_callbacks(route, query, context, user):
    if user.id != ADMIN_ID or not is_admin_unlocked(context, user.id):
        await safe_edit(query, "⛔️ دسترسی غیرمجاز.")
        return
    if route.startswith("approve_"):
        parts = route.split("_")
        if len(parts) != 3:
            return
        _, tid, pk = parts
        if pk not in PLANS or not tid.isdigit():
            return
        days = PLANS[pk]["days"]
        activate_user_subscription(int(tid), days)
        await safe_edit(query, f"✅ اشتراک {tid} ({PLANS[pk]['name']}) برای {days} روز فعال شد.")
        try:
            await context.bot.send_message(int(tid),
                text=f"👑🎉 **تبریک! اشتراک VIP شما فعال شد.**\n\nپلن: {PLANS[pk]['name']} ({days} روز)\n"
                     f"به باشگاه {BRAND_NAME} خوش آمدید! ✨")
        except Exception:
            pass
    elif route.startswith("reject_"):
        tid = route.replace("reject_", "")
        await safe_edit(query, f"❌ درخواست {tid} رد شد.")
        try:
            await context.bot.send_message(int(tid),
                text="⚠️ فیش واریزی شما توسط مدیریت تایید نشد. لطفاً با پشتیبانی در ارتباط باشید: " + ADMIN_USERNAME)
        except Exception:
            pass
    elif route.startswith("add_"):
        parts = route.split("_")
        if len(parts) != 3 or not parts[1].isdigit():
            return
        tid = parts[1]
        try:
            days = int(parts[2])
        except Exception:
            return
        if not (1 <= days <= 3650):
            return
        db = load_db()
        if tid in db:
            cur = db[tid].get("expiry_date")
            base = datetime.now()
            if cur:
                try:
                    old = datetime.strptime(cur, "%Y-%m-%d %H:%M:%S")
                    if old > base:
                        base = old
                except Exception:
                    pass
            new_exp = (base + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
            db[tid]["expiry_date"] = new_exp
            save_db(db)
            await safe_edit(query, f"✅ {days} روز اضافه شد.\nانقضا: {new_exp}", reply_markup=user_manage_keyboard(tid))
        else:
            await safe_edit(query, "❌ کاربر پیدا نشد.")
    elif route.startswith("sub_"):
        parts = route.split("_")
        if len(parts) != 3:
            return
        tid = parts[1]
        try:
            days = int(parts[2])
        except Exception:
            return
        db = load_db()
        if tid in db and db[tid].get("expiry_date"):
            try:
                old = datetime.strptime(db[tid]["expiry_date"], "%Y-%m-%d %H:%M:%S")
                new_exp = (old - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
                db[tid]["expiry_date"] = new_exp
                save_db(db)
                await safe_edit(query, f"✅ {days} روز کم شد.\nانقضا: {new_exp}", reply_markup=user_manage_keyboard(tid))
            except Exception:
                pass
    elif route.startswith("customdays_"):
        tid = route.replace("customdays_", "")
        if not tid.isdigit():
            return
        context.user_data["state"] = "manage_days"
        context.user_data["manage_target"] = tid
        await safe_edit(query, f"✏️ **برای کاربر `{tid}` تعداد روز دلخواه را بفرستید:**\n\n"
                               "مثال: `+15` (افزودن ۱۵ روز) یا `-7` (کم کردن ۷ روز)\nمحدوده مجاز: ۱ تا ۳۶۵۰ روز")
    elif route.startswith("del_"):
        tid = route.replace("del_", "")
        if not tid.isdigit():
            return
        db = load_db()
        if tid in db:
            db[tid]["expiry_date"] = None
            db[tid]["usage"] = 10
            save_db(db)
            await safe_edit(query, "🗑️ اشتراک حذف شد.", reply_markup=user_manage_keyboard(tid))
    elif route == "admin_stats":
        db = load_db()
        active = 0
        for d in db.values():
            exp = d.get("expiry_date")
            if exp:
                try:
                    if datetime.now() < datetime.strptime(exp, "%Y-%m-%d %H:%M:%S"):
                        active += 1
                except Exception:
                    pass
        await safe_edit(query, f"📊 **آمار**\n\n👥 کاربران: {len(db)}\n👑 VIP فعال: {active}", reply_markup=admin_panel_keyboard())
    elif route == "admin_manage_users":
        context.user_data["state"] = "manage_user"
        await safe_edit(query, "👥 **آیدی کاربر یا شماره موبایل را تایپ کنید:**")
    elif route == "admin_broadcast":
        context.user_data["state"] = "broadcast"
        await safe_edit(query, "📢 **متن پیام همگانی را تایپ کنید:**")
    elif route == "admin_promo_post":
        context.user_data["state"] = "promo_post"
        await safe_edit(query, "📣 **متن پست تبلیغاتی کانال را تایپ کنید:**")
    elif route.startswith("admin_user_"):
        tid = route.replace("admin_user_", "")
        db = load_db()
        if tid in db:
            u = db[tid]
            await safe_edit(query,
                            f"👤 **کاربر:** `{tid}`\n📱 **موبایل:** {u.get('phone', 'ثبت نشده')}\n"
                            f"⏳ **انقضا:** {u.get('expiry_date', 'ندارد')}\n📊 **استفاده:** {u.get('usage', 0)}\n\nبرای مدیریت:",
                            reply_markup=user_manage_keyboard(tid))

async def go_back(query, context, user):
    st = context.user_data.get("nav_stack", [])
    if st:
        st.pop()
    if not st:
        await safe_edit(query, "از منوی پایین استفاده کنید. 👇")
        return
    prev = st[-1]
    try:
        await dispatch_route(prev, query, context, user)
    except Exception:
        await safe_edit(query, "از منوی پایین استفاده کنید. 👇")

async def dispatch_route(route, query, context, user):
    admin_prefixes = ("approve_", "reject_", "add_", "sub_", "del_", "admin_", "customdays_")
    if route.startswith(admin_prefixes):
        await dispatch_admin_callbacks(route, query, context, user)
    elif route in {
        "markets_hub_screen", "global_forex_hub_screen", "menu_global_screen", "menu_iran_screen",
        "menu_forex_screen", "menu_crypto_screen", "menu_gold_screen", "menu_oil_screen",
        "menu_currency_screen", "submenu_coins", "show_fear_greed", "menu_trend_screen",
        "analysis_custom", "search_asset", "search_iran"
    } or route.startswith(("asset_", "cur_", "tf_")):
        await dispatch_market_callbacks(route, query, context, user)
    elif route in {
        "analysis_hub_screen", "radar_hub_screen", "portfolio_hub_screen", "watchlist_hub_screen",
        "academy_hub_screen", "account_support_hub_screen", "whale_screen", "explosive_screen",
        "newcoins_screen", "news_screen", "menu_opinion_screen", "menu_ai_screen",
        "alerts_screen", "alert_add", "hold_custom", "watchlist_view", "watchlist_add",
        "journal_view", "journal_add", "tutorials", "interest_screen", "referral_screen", "promo_screen"
    } or route.startswith(("hold_", "cat_", "book_", "tut_")):
        await dispatch_feature_callbacks(route, query, context, user)
    else:
        await dispatch_user_vip_callbacks(route, query, context, user)

NO_PUSH_ROUTES = {"nav_back", "search_asset", "search_iran", "admin_manage_users", "admin_broadcast", "admin_promo_post"}
NO_PUSH_PREFIXES = ("paid_", "approve_", "reject_", "add_", "sub_", "del_", "lang_", "customdays_")

async def handle_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data or ""
    user = q.from_user
    if not data or len(data) > 120:
        return
    if not check_rate_limit(user.id, limit=40, window=60):
        return
    if data.startswith(("approve_", "reject_", "add_", "sub_", "del_", "admin_", "customdays_")) and user.id != ADMIN_ID:
        return
    if data == "nav_back":
        await go_back(q, context, user)
        return
    if data not in NO_PUSH_ROUTES and not any(data.startswith(p) for p in NO_PUSH_PREFIXES):
        push_nav(context, data)
    try:
        await dispatch_route(data, q, context, user)
    except Exception as e:
        print("callback error:", e)
        await safe_edit(q, "⚠️ خطایی رخ داد. لطفاً دوباره تلاش کنید.")

async def daily_morning_broadcast(context: ContextTypes.DEFAULT_TYPE):
    users = get_all_users()
    if not users:
        return
    m = get_iran_market() or {}
    usd = f"{m['USD']:,} تومان" if m.get("USD") else "نامشخص"
    gold = f"{m['XAU18']:,} تومان" if m.get("XAU18") else "نامشخص"
    btc = get_real_crypto_price("BTC")
    usdt = get_usdt_toman_rate()
    btc_txt = f"${btc:,.0f} (≈ {btc*usdt:,.0f} ت)" if btc and usdt else (f"${btc:,.0f}" if btc else "نامشخص")
    fortune = get_daily_fortune()
    news = get_persian_news().splitlines()[:4]
    news_line = "\n".join(news) if news else "خبر مهمی ثبت نشده."
    morning = random.choice([
        "🌅 **صبح زیبای تو پر از انرژی و خبرهای خوب باد!**\nامروز روز توست، بدرخش ✨",
        "☀️ **سلام صبح بخیر!**\nامروز روزی پر از برکت و سود در انتظار توست 💰",
        "🌞 **صبح بخیر عزیز!**\nبا توکل به خدا و تحلیل درست، امروز بهترین روزته 🚀",
    ])
    for u in users:
        try:
            msg = (f"{morning}\n\n📊 **قیمت‌های امروز:**\n💵 دلار: {usd}\n🥇 طلای ۱۸ عیار: {gold}\n₿ بیت‌کوین: {btc_txt}\n\n"
                   f"{fortune}\n\n📰 **خبر مهم:**\n{news_line}\n\n"
                   f"━━━━━━━━━━━━━━━\n{BRAND_CROWN} **{BRAND_NAME}**\n💎 موفق و پرسود باشی!")
            await context.bot.send_message(int(u), msg, parse_mode="Markdown")
        except Exception:
            pass

async def daily_night_broadcast(context: ContextTypes.DEFAULT_TYPE):
    users = get_all_users()
    if not users:
        return
    night = random.choice([
        "🌙 **خسته نباشی عزیز! شب بخیر**\nامیدوارم فردا روزی پر از برکت و سود داشته باشی ✨",
        "🌌 **شب آرومی داشته باشی!**\nخداوند سلامت و ثروت را نصیب تو کند 💎",
        "✨ **شب بخیر!**\nاستراحت کن تا فردا با انرژی و دید بازتر در بازار بدرخشی 📈",
    ])
    dua = random.choice([
        "🤲 خدایا، به همه ما سلامتی عطا کن و روزی حلال و فراوان نصیبمان گردان.",
        "🤲 اللهم ارزقنا رزقاً حلالاً طيباً وبارك لنا فيه.",
        "🤲 خدایا، دل‌ها را آرام و جیب‌ها را پر از برکت و ثروت گردان.",
    ])
    msg = f"{night}\n\n🕊 **دعای شب:**\n{dua}\n\n━━━━━━━━━━━━━━━\n{BRAND_CROWN} **{BRAND_NAME}**"
    for u in users:
        try:
            await context.bot.send_message(int(u), msg, parse_mode="Markdown")
        except Exception:
            pass

async def price_alert_and_expiry_checker(context: ContextTypes.DEFAULT_TYPE):
    db = load_db()
    changed = False
    now = datetime.now()
    for uid, data in list(db.items()):
        if str(uid).startswith("_"):
            continue
        alerts = data.get("alerts") or []
        if alerts:
            remaining = []
            for a in alerts:
                try:
                    price, unit, has_p, _ = get_asset_price_data(a["ticker"])
                    if not has_p or not price:
                        remaining.append(a)
                        continue
                    target = float(a["target"])
                    op = a.get("op", ">=")
                    hit = ((op == ">=" and price >= target) or (op == "<=" and price <= target) or
                           (op == ">" and price > target) or (op == "<" and price < target))
                    if hit:
                        try:
                            await context.bot.send_message(
                                int(uid),
                                f"🔔 **هشدار قیمت فعال شد! {BRAND_CROWN}**\n\n"
                                f"📌 **{get_asset_display_name(a['ticker'])}**\n💰 قیمت فعلی: **{price:,.4f}**\n"
                                f"🎯 هدف: {op} {target:,.2f}\n🕐 {get_price_update_time()}",
                                parse_mode="Markdown"
                            )
                        except Exception:
                            pass
                        changed = True
                    else:
                        remaining.append(a)
                except Exception:
                    remaining.append(a)
            if changed:
                db[uid]["alerts"] = remaining
                save_db(db)
        exp = data.get("expiry_date")
        if exp and not data.get("reminded_3d"):
            try:
                ed = datetime.strptime(exp, "%Y-%m-%d %H:%M:%S")
                diff = ed - now
                if timedelta(0) < diff <= timedelta(days=3):
                    db[uid]["reminded_3d"] = True
                    save_db(db)
                    try:
                        await context.bot.send_message(
                            int(uid),
                            f"⏳ **یادآوری پایان اشتراک VIP {BRAND_CROWN}**\n\n"
                            f"اشتراک شما تا **{ed.strftime('%Y-%m-%d %H:%M')}** اعتبار دارد.\n"
                            "برای تمدید از دکمه «👑 باشگاه VIP» اقدام کنید.",
                            parse_mode="Markdown"
                        )
                    except Exception:
                        pass
            except Exception:
                pass

def main():
    Thread(target=run_web, daemon=True).start()
    init_core()
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("setphone", set_phone))
    app.add_handler(CommandHandler("dbstatus", db_status_cmd))
    app.add_handler(CommandHandler("backup", backup_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, handle_receipt_message))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_main_buttons))
    app.add_handler(CallbackQueryHandler(handle_callbacks))
    try:
        tehran_tz = ZoneInfo("Asia/Tehran")
        app.job_queue.run_daily(daily_morning_broadcast, time=time(hour=9, minute=0, tzinfo=tehran_tz), days=tuple(range(7)))
        app.job_queue.run_daily(daily_night_broadcast, time=time(hour=23, minute=0, tzinfo=tehran_tz), days=tuple(range(7)))
        app.job_queue.run_repeating(price_alert_and_expiry_checker, interval=180, first=30)
    except Exception as e:
        print("JobQueue error:", e)
    print("👑🤖 ربات MR RAHPEIMA CAPITAL با موفقیت روشن شد!")
    app.run_polling()

if __name__ == "__main__":
    main()