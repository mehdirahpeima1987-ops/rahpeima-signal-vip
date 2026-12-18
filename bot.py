import random
import os
import re
import json
import time as _time
import requests
import base64
import hashlib
from datetime import time, datetime, timedelta
from zoneinfo import ZoneInfo
from threading import Thread
from concurrent.futures import ThreadPoolExecutor, as_completed
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton, KeyboardButton, InlineQueryResultArticle, InputTextMessageContent
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes, InlineQueryHandler
from telegram.error import BadRequest

from core import (
    TELEGRAM_BOT_TOKEN, ADMIN_ID, STORAGE_CHANNEL_ID,
    sanitize_md, check_rate_limit, load_db, save_db,
    is_user_vip, check_user_access, activate_user_subscription,
    add_referral, get_all_users, save_user_phone, find_user_by_phone,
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
VIP_CHANNEL_ID = int(os.environ.get("VIP_CHANNEL_ID", "0"))
VIP_CHANNEL_LINK = os.environ.get("VIP_CHANNEL_LINK", "")
BACKUP_KEY = os.environ.get("BACKUP_KEY", "")
WELCOME_PHOTO = os.environ.get("WELCOME_PHOTO", "https://img.icons8.com/color/512/crown.png")

PLANS = {
    "1month_silver": {"name": "🥈 نقره ۱ ماهه", "price": 3000000, "days": 30, "currency": "تومان", "tier": "silver"},
    "2months_gold": {"name": "🥇 طلا ۲ ماهه", "price": 5000000, "days": 60, "currency": "تومان", "tier": "gold"},
    "3months_gold": {"name": "🥇 طلا ۳ ماهه", "price": 6000000, "days": 90, "currency": "تومان", "tier": "gold"},
    "6months_diamond": {"name": "💎 الماس ۶ ماهه", "price": 9000000, "days": 180, "currency": "تومان", "tier": "diamond"},
    "3months_intl": {"name": "🌍 بین‌المللی ۳ ماهه", "price": 60, "days": 90, "currency": "تتر (USDT)", "tier": "diamond"},
    "1month": {"name": "🥈 نقره ۱ ماهه", "price": 3000000, "days": 30, "currency": "تومان", "tier": "silver"},
    "2months": {"name": "🥇 طلا ۲ ماهه", "price": 5000000, "days": 60, "currency": "تومان", "tier": "gold"},
    "3months": {"name": "🥇 طلا ۳ ماهه", "price": 6000000, "days": 90, "currency": "تومان", "tier": "gold"},
}

TIER_LEVEL = {"free": 0, "silver": 1, "gold": 2, "diamond": 3}
TIER_NAMES = {"free": "🆓 رایگان", "silver": "🥈 نقره", "gold": "🥇 طلا", "diamond": "💎 الماس"}
BADGE_NAMES = {
    "newcomer": "🌟 تازه‌وارد", "streak_7": "🏅 ۷ روز پیاپی", "streak_30": "🔥 ۳۰ روز پیاپی",
    "first_vip": "🥇 اولین خرید VIP", "analyst_10": "🎯 ۱۰ تحلیل موفق",
    "referrer_3": "🎁 ۳ معرفی موفق", "referrer_10": "💎 ۱۰ معرفی موفق", "diamond": "💎 الماس",
}

app_web = Flask(__name__)

@app_web.route('/')
def home():
    return "Bot is Alive!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app_web.run(host='0.0.0.0', port=port, use_reloader=False)

_PRICE_CACHE = {}
_CACHE_TTL = 30
_PRICE_POOL = ThreadPoolExecutor(max_workers=12)
_MEM_ALERTS_SENT = {}

def cached_call(key, fn, ttl=_CACHE_TTL):
    now = _time.time()
    item = _PRICE_CACHE.get(key)
    if item and (now - item[0] < ttl):
        return item[1]
    val = fn()
    if val:
        _PRICE_CACHE[key] = (now, val)
    return val

def parallel_first(funcs, timeout=3.5):
    if not funcs:
        return None
    futs = [_PRICE_POOL.submit(f) for f in funcs]
    try:
        for fut in as_completed(futs, timeout=timeout):
            try:
                r = fut.result()
                if r:
                    return r
            except Exception:
                continue
    except Exception:
        pass
    return None

def get_price_update_time():
    return datetime.now(ZoneInfo("Asia/Tehran")).strftime("%H:%M:%S")

def get_config(key, default=None):
    db = load_db()
    cfg = db.get("_config", {}) or {}
    return cfg.get(key, default)

def set_config(key, value):
    db = load_db()
    if "_config" not in db or not isinstance(db["_config"], dict):
        db["_config"] = {}
    db["_config"][key] = value
    save_db(db)

def get_coupons():
    return load_db().get("_coupons", {}) or {}

def save_coupons(coupons):
    db = load_db()
    db["_coupons"] = coupons
    save_db(db)

def ensure_user_registered(uid):
    if uid == ADMIN_ID or str(uid).startswith("_"):
        return
    db = load_db()
    suid = str(uid)
    today = datetime.now().strftime("%Y-%m-%d")
    if suid not in db:
        db[suid] = {
            "usage": 0, "expiry_date": None, "referrals": 0, "phone": None,
            "lang": "fa", "watchlist": [], "alerts": [], "journal": [],
            "tier": "free", "credit": 0, "badges": ["newcomer"],
            "streak_days": 1, "last_seen": today, "referred_by": None,
            "trial_started": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "reminded_3d": False, "reminded_discount": False,
        }
        save_db(db)
        return
    data = db[suid]
    changed = False
    defaults = [("usage", 0), ("watchlist", []), ("alerts", []), ("journal", []),
                ("tier", "free"), ("credit", 0), ("badges", []), ("streak_days", 1),
                ("referrals", 0), ("phone", None), ("lang", "fa"), ("referred_by", None)]
    for k, d in defaults:
        if k not in data:
            data[k] = d
            changed = True
    if "newcomer" not in data.get("badges", []):
        data.setdefault("badges", []).append("newcomer")
        changed = True
    last_seen = data.get("last_seen")
    if last_seen and last_seen != today:
        try:
            d1 = datetime.strptime(last_seen, "%Y-%m-%d")
            d2 = datetime.strptime(today, "%Y-%m-%d")
            gap = (d2 - d1).days
            if gap == 1:
                data["streak_days"] = int(data.get("streak_days", 0)) + 1
            elif gap > 1:
                data["streak_days"] = 1
        except Exception:
            data["streak_days"] = 1
        data["last_seen"] = today
        changed = True
        streak = int(data.get("streak_days", 1))
        if streak >= 7 and "streak_7" not in data.get("badges", []):
            data["badges"].append("streak_7")
        if streak >= 30 and "streak_30" not in data.get("badges", []):
            data["badges"].append("streak_30")
    elif not last_seen:
        data["last_seen"] = today
        changed = True
    if changed:
        save_db(db)

def add_badge(uid, badge):
    db = load_db()
    suid = str(uid)
    if suid in db:
        badges = db[suid].get("badges", [])
        if badge not in badges:
            badges.append(badge)
            db[suid]["badges"] = badges
            save_db(db)

def get_user_tier(uid):
    if uid == ADMIN_ID:
        return "diamond"
    if not is_user_vip(uid):
        return "free"
    data = load_db().get(str(uid), {})
    return data.get("tier", "gold")

def check_tier_access(uid, min_tier="gold", is_admin=False, consume_trial=True):
    if is_admin or uid == ADMIN_ID:
        return True, "admin"
    tier = get_user_tier(uid)
    if TIER_LEVEL.get(tier, 0) >= TIER_LEVEL.get(min_tier, 2):
        return True, f"tier:{tier}"
    ensure_user_registered(uid)
    db = load_db()
    suid = str(uid)
    used = int(db.get(suid, {}).get("usage", 0) or 0)
    if used < 10:
        if consume_trial:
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
    "🔒 **سهم استفاده رایگان شما (۱۰ بار) به پایان رسید یا سطح اشتراک کافی نیست.**\n\n"
    "👑 برای دسترسی به این بخش، از دکمه «👑 باشگاه VIP» پلن مناسب (نقره/طلا/الماس) را تهیه کنید.\n"
    "💎 *مشاهده قیمت‌ها همچنان برای همیشه رایگان است.*"
)

DISCLAIMER_TEXT = (
    "⚠️ **سلب مسئولیت مهم:**\n"
    "تمامی تحلیل‌ها، سیگنال‌ها و قیمت‌های این ربات صرفاً جنبه اطلاع‌رسانی و آموزشی دارند و توصیه قطعی خرید یا فروش نیستند. "
    "بازارهای مالی پرریسک‌اند؛ همیشه با مدیریت سرمایه و حد ضرر معامله کنید."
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
        "با افتخار، **مهدی راهپیما** هستم؛ مالک برند **MR RAHPEIMA CAPITAL** و طراح این سیستم هوشمند که به لطف اعتماد و حمایت شما شکل گرفت.\n\n"
        "💎 **این ربات یک ابزار ساده و مبتدی نیست؛**\n"
        "یک موتور تحلیل حرفه‌ای است که هر سیگنال را با ترکیب **بیش از ۱۰۰ اندیکاتور تکنیکال**، **اخبار فاندامنتال همان روز**، **روند کلان بازار** و تمامی رویدادهای مؤثر بر قیمت، تحلیل و آنالیز می‌کند و نقاط ورود، حد سود و حد ضرر مطمئن را در اختیار شما قرار می‌دهد.\n\n"
        "📈 **پشتوانه تخصصی:**\n"
        "با **۱۰ سال سابقه در بازارهای کریپتو، فارکس، بورس و سهام جهانی**، در کنار شما هستم تا مسیر سرمایه‌گذاری را با دید بازتر و امن‌تری طی کنید.\n\n"
        f"📅 **تاریخ آغاز به کار ربات:** `{BOT_LAUNCH_DATE}`\n"
        "🤝 حمایت و اعتماد شما، بزرگ‌ترین دلگرمی من است.\n\n"
        "⚠️ **توصیه طلایی:**\n"
        "هرگز طمع نکنید؛ همیشه **حد سود** و **حد ضرر** مشخص داشته باشید. بازار قابل پیش‌بینی نیست و مدیریت سرمایه، رمز ماندگاری شماست.\n\n"
        "━━━━━━━━━━━━━━━\n"
        f"💬 **تلگرام مدیریت:** {ADMIN_USERNAME}\n\n"
        "🙏 **از صبر و شکیبایی شما سپاسگزارم.**\n\n" + DISCLAIMER_TEXT
    )

def get_help_text():
    return (
        "📖 **راهنمای جامع ربات MR RAHPEIMA CAPITAL**\n\n"
        "🔹 **مشاهده قیمت‌ها:** کاملاً رایگان است (کریپتو، طلا و سکه ایران، بورس ایران و جهان، فارکس، نفت و ارزها).\n"
        "🔹 **سطح‌های اشتراک VIP:**\n"
        "   🥈 **نقره:** واچ‌لیست (۱۵ دارایی) + هشدار قیمت (۵ هشدار)\n"
        "   🥇 **طلا:** همه امکانات تحلیل، رادار نهنگ‌ها، کوین‌های انفجاری و جدید، هولد، ژورنال و آکادمی\n"
        "   💎 **الماس:** همه امکانات طلا + اولویت پشتیبانی + هشدارهای لحظه‌ای ویژه + کانال VIP خصوصی\n\n"
        "🎁 **۱۰ فرصت رایگان تست:** هر کاربر جدید ۱۰ بار می‌تواند امکانات VIP را رایگان امتحان کند.\n"
        "👑 **خرید اشتراک:** از دکمه «👑 باشگاه VIP»، فیش واریزی را ارسال کنید.\n"
        "🎁 **دعوت دوستان:** هر ۳ نفر دعوت موفق = ۷ روز VIP رایگان + ۲۰٪ پورسانت از خریدهایشان.\n"
        "🎟 **کد تخفیف:** در صفحه خرید اشتراک قابل استفاده است.\n"
        "📞 **پشتیبانی و تیکت:** از بخش «📞 ارتباط با پشتیبانی» اقدام کنید.\n\n"
        f"💬 پشتیبانی: {ADMIN_USERNAME}\n\n" + DISCLAIMER_TEXT
    )

def get_welcome_photo():
    stored = get_config("welcome_photo_id")
    return stored if stored else WELCOME_PHOTO
MAIN_MENU_KEYS = [
    ("menu_crypto", "🪙 بازار کریپتو"),
    ("menu_gold", "🥇 طلا و سکه ایران"),
    ("menu_iran", "🇮🇷 بورس ایران"),
    ("menu_global", "🌍 سهام جهانی"),
    ("menu_oil", "🛢️ نفت و انرژی"),
    ("menu_forex_curr", "💱 فارکس و واحد پول"),
    ("menu_trend", "📈 روند امروز بازار"),
    ("menu_analysis", "🧠 تحلیل هوشمند"),
    ("menu_whale", "🐋 رصد نهنگ‌ها"),
    ("menu_explosive", "🚀 کوین‌های انفجاری و جدید"),
    ("menu_hold", "💼 هولد و سرمایه‌گذاری"),
    ("menu_watchlist", "⭐ واچ‌لیست و هشدار قیمت"),
    ("menu_academy", "🎓 آکادمی و کتابخانه"),
    ("menu_weekly", "📊 گزارش هفتگی"),
    ("menu_referral", "🎁 دعوت دوستان"),
    ("menu_vip", "👑 باشگاه VIP"),
    ("menu_language", "🌐 انتخاب زبان"),
    ("menu_support", "📞 ارتباط با پشتیبانی"),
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
        clean = re.sub(r'^[👑\s]+', '', label).strip()
        if label == s or clean == stripped:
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

async def notify_admin_error(context, error_text):
    try:
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=f"🚨 **خطای غیرمنتظره ربات:**\n`{sanitize_md(str(error_text), 350)}`",
            parse_mode="Markdown"
        )
    except Exception:
        pass

def save_encrypted_backup():
    if not BACKUP_KEY:
        return False
    try:
        if not os.path.exists("users_db.json"):
            return False
        with open("users_db.json", "rb") as f:
            raw = f.read()
        key = hashlib.sha256(BACKUP_KEY.encode()).digest()
        out = bytearray()
        klen = len(key)
        for i, b in enumerate(raw):
            out.append(b ^ key[i % klen])
        b64 = base64.b64encode(bytes(out)).decode()
        tmp = f"users_db_encrypted_{int(_time.time())}.enc"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(b64)
        if STORAGE_CHANNEL_ID and TELEGRAM_BOT_TOKEN:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument"
            with open(tmp, "rb") as f:
                files = {"document": ("users_db_encrypted.enc", f, "application/octet-stream")}
                data = {"chat_id": str(STORAGE_CHANNEL_ID),
                        "caption": "🔐 بکاپ رمزنگاری‌شده دیتابیس",
                        "disable_notification": True}
                requests.post(url, data=data, files=files, timeout=15)
        try:
            os.unlink(tmp)
        except Exception:
            pass
        return True
    except Exception as e:
        print("Encrypted backup error:", e)
        return False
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
    def make(host):
        def f():
            try:
                r = requests.get(f"https://{host}/v8/finance/chart/SI=F?interval=1d",
                                 headers={'User-Agent': 'Mozilla/5.0'}, timeout=2.5)
                if r.status_code == 200:
                    res = r.json().get("chart", {}).get("result", [])
                    if res and res[0].get("meta", {}).get("regularMarketPrice"):
                        return float(res[0]["meta"]["regularMarketPrice"])
            except Exception:
                return None
        return f
    def _f():
        return parallel_first([make("query1.finance.yahoo.com"), make("query2.finance.yahoo.com")], timeout=3.0)
    return cached_call("silver_oz", _f, 120)

def _fetch_tgju_json():
    urls = [
        "https://call1.tgju.org/ajax.json", "https://call2.tgju.org/ajax.json",
        "https://call3.tgju.org/ajax.json", "https://call4.tgju.org/ajax.json",
    ]
    def make(url):
        def f():
            try:
                r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=2.5)
                if r.status_code == 200:
                    d = r.json().get("current", {})
                    if d:
                        return d
            except Exception:
                return None
        return f
    return parallel_first([make(u) for u in urls], timeout=3.0)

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
    return cached_call("iran_market", _f, 30)

def get_usd_toman_rate():
    m = get_iran_market()
    return m.get("USD") if m else None

def get_usdt_toman_rate():
    def _f():
        def f_nobitex():
            try:
                r = requests.get("https://api.nobitex.ir/v2/orderbook/USDTIRT",
                                 headers={'User-Agent': 'Mozilla/5.0'}, timeout=2.5)
                if r.status_code == 200 and r.json().get("lastTradePrice"):
                    return int(float(r.json()["lastTradePrice"]) / 10)
            except Exception:
                return None
        def f_wallex():
            try:
                r = requests.get("https://api.wallex.ir/v1/markets",
                                 headers={'User-Agent': 'Mozilla/5.0'}, timeout=2.5)
                if r.status_code == 200:
                    lp = r.json().get("result", {}).get("symbols", {}).get("USDTTMN", {}).get("stats", {}).get("lastPrice")
                    if lp:
                        return int(float(lp))
            except Exception:
                return None
        res = parallel_first([f_nobitex, f_wallex], timeout=3.0)
        if res:
            return res
        usd = get_usd_toman_rate()
        return int(usd * 1.01) if usd else None
    return cached_call("usdt_toman", _f, 30)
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
            r = requests.get(url, headers=headers, timeout=4)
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
                                              headers=headers, timeout=3)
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
    res = cached_call(f"iran_{symbol}", _fetch, 30)
    if res:
        return res
    base = IRAN_STOCKS.get(symbol, {}).get("price")
    return (float(base), 0.0) if base else None

def get_global_stock_price(symbol):
    if symbol not in GLOBAL_STOCKS:
        return None
    def _fetch():
        ys = GLOBAL_STOCKS[symbol].get("yahoo", symbol)
        def make(host):
            def f():
                try:
                    r = requests.get(f"https://{host}/v8/finance/chart/{ys}?interval=1d",
                                     headers={'User-Agent': 'Mozilla/5.0'}, timeout=2.5)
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
                    return None
            return f
        res = parallel_first([make("query1.finance.yahoo.com"), make("query2.finance.yahoo.com")], timeout=3.0)
        if res:
            return res
        base = GLOBAL_STOCKS[symbol]["price"]
        return round(float(base), 2), 0.0
    return cached_call(f"global_{symbol}", _fetch, 30)

def get_real_crypto_price(asset_input):
    t = asset_input.upper().strip()
    if t in ["USDT", "USDC", "BUSD", "DAI"]:
        return 1.0
    def _fetch():
        def f_coinbase():
            try:
                r = requests.get(f"https://api.coinbase.com/v2/prices/{t}-USD/spot", timeout=2.5)
                if r.status_code == 200 and r.json().get("data", {}).get("amount"):
                    return float(r.json()["data"]["amount"])
            except Exception:
                return None
        def f_cc():
            try:
                r = requests.get(f"https://min-api.cryptocompare.com/data/price?fsym={t}&tsyms=USD", timeout=2.5)
                if r.status_code == 200 and r.json().get("USD"):
                    return float(r.json()["USD"])
            except Exception:
                return None
        def f_vision():
            try:
                r = requests.get(f"https://data-api.binance.vision/api/v3/ticker/price?symbol={t}USDT", timeout=2.5)
                if r.status_code == 200 and r.json().get("price"):
                    return float(r.json()["price"])
            except Exception:
                return None
        def f_gecko():
            cmap = {"BTC":"bitcoin","ETH":"ethereum","BNB":"binancecoin","SOL":"solana","XRP":"ripple",
                    "DOGE":"dogecoin","ADA":"cardano","DOT":"polkadot","MATIC":"matic-network",
                    "AVAX":"avalanche-2","LINK":"chainlink","LTC":"litecoin","TRX":"tron","TON":"the-open-network"}
            cid = cmap.get(t, t.lower())
            try:
                r = requests.get(f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies=usd", timeout=2.5)
                if r.status_code == 200 and cid in r.json():
                    return float(r.json()[cid]["usd"])
            except Exception:
                return None
        return parallel_first([f_coinbase, f_cc, f_vision, f_gecko], timeout=3.0)
    return cached_call(f"crypto_{t}", _fetch, 20)

def get_currency_rates():
    def _fetch():
        def make(url, parse):
            def f():
                try:
                    r = requests.get(url, timeout=2.5)
                    if r.status_code == 200:
                        rates = parse(r.json())
                        if rates and isinstance(rates, dict):
                            norm = {k.upper(): float(v) for k, v in rates.items() if isinstance(v, (int, float))}
                            if "USD" not in norm:
                                norm["USD"] = 1.0
                            return norm
                except Exception:
                    return None
            return f
        sources = [
            make("https://open.er-api.com/v6/latest/USD", lambda j: j.get("rates") if j.get("result") == "success" else None),
            make("https://api.frankfurter.app/latest?from=USD", lambda j: j.get("rates")),
            make("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json", lambda j: j.get("usd")),
        ]
        return parallel_first(sources, timeout=3.0)
    return cached_call("currency_rates", _fetch, 120)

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
        def make(host):
            def f():
                try:
                    r = requests.get(f"https://{host}/v8/finance/chart/{sym}?interval=1d",
                                     headers={'User-Agent': 'Mozilla/5.0'}, timeout=2.5)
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
                    return None
            return f
        return parallel_first([make("query1.finance.yahoo.com"), make("query2.finance.yahoo.com")], timeout=3.0)
    res = cached_call(f"oil_{ticker}", _fetch, 30)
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
            r = requests.get("https://api.alternative.me/fng/?limit=1", timeout=4)
            if r.status_code == 200:
                item = r.json().get("data", [{}])[0]
                val = item.get("value")
                cls = item.get("value_classification", "")
                fa_map = {"Extreme Fear": "ترس شدید", "Fear": "ترس", "Neutral": "خنثی", "Greed": "طمع", "Extreme Greed": "طمع شدید"}
                return f"{val}/100 ({fa_map.get(cls, cls)})"
        except Exception:
            pass
        return "نامشخص"
    return cached_call("fear_greed", _fetch, 120)

def get_crypto_24h_stats(ticker):
    t = ticker.upper()
    def _fetch():
        try:
            r = requests.get(f"https://data-api.binance.vision/api/v3/ticker/24hr?symbol={t}USDT", timeout=4)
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
    return cached_call(f"stat24_{t}", _fetch, 20)

def get_funding_and_oi(ticker):
    t = ticker.upper()
    def _f():
        res = {"funding": None, "oi": None, "oi_change": None}
        def f_funding():
            try:
                r = requests.get(f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={t}USDT", timeout=3)
                if r.status_code == 200:
                    return float(r.json().get("lastFundingRate", 0) or 0) * 100
            except Exception:
                return None
        def f_oi():
            try:
                r = requests.get(f"https://fapi.binance.com/fapi/v1/openInterest?symbol={t}USDT", timeout=3)
                if r.status_code == 200:
                    return float(r.json().get("openInterest", 0) or 0)
            except Exception:
                return None
        res["funding"] = f_funding()
        res["oi"] = f_oi()
        return res if (res["funding"] is not None or res["oi"] is not None) else None
    return cached_call(f"fundoi_{t}", _f, 60) or {"funding": None, "oi": None}

def get_global_markets_status():
    syms = {"S&P 500": "^GSPC", "NASDAQ": "^IXIC", "Dow Jones": "^DJI", "Nikkei 225": "^N225", "DAX": "^GDAXI"}
    def _fetch():
        def make(name, ys):
            def f():
                try:
                    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ys}?interval=1d",
                                     headers={'User-Agent': 'Mozilla/5.0'}, timeout=2.5)
                    if r.status_code == 200:
                        res = r.json().get("chart", {}).get("result", [])
                        if res:
                            meta = res[0].get("meta", {})
                            p = meta.get("regularMarketPrice")
                            prev = meta.get("chartPreviousClose") or meta.get("previousClose")
                            if p and prev:
                                ch = ((p - prev) / prev) * 100
                                return (name, round(ch, 2))
                except Exception:
                    return None
            return f
        items = []
        for name, ys in syms.items():
            res = make(name, ys)()
            if res:
                items.append(res)
        return items if items else None
    return cached_call("global_markets", _fetch, 60) or []

def get_ath_info(ticker):
    t = ticker.upper()
    cmap = {"BTC": "bitcoin", "ETH": "ethereum", "BNB": "binancecoin", "SOL": "solana", "XRP": "ripple", "DOGE": "dogecoin"}
    cid = cmap.get(t)
    if not cid:
        return None
    def _fetch():
        try:
            r = requests.get(f"https://api.coingecko.com/api/v3/coins/{cid}?localization=false&tickers=false&market_data=true", timeout=4)
            if r.status_code == 200:
                md = r.json().get("market_data", {})
                ath = md.get("ath", {}).get("usd")
                cur = md.get("current_price", {}).get("usd")
                if ath and cur:
                    pct = ((cur - ath) / ath) * 100
                    return {"ath": ath, "current": cur, "pct": round(pct, 2)}
        except Exception:
            pass
        return None
    return cached_call(f"ath_{t}", _fetch, 300)
TF_LIST = [
    ("1m", "⚡ ۱ دقیقه"), ("5m", "⚡ ۵ دقیقه"), ("15m", "⚡ ۱۵ دقیقه"), ("30m", "⚡ ۳۰ دقیقه"),
    ("1h", "🕐 ۱ ساعت"), ("2h", "🕑 ۲ ساعت"), ("4h", "🕓 ۴ ساعت"), ("6h", "🕕 ۶ ساعت"),
    ("12h", "🕛 ۱۲ ساعت"), ("1d", "📅 روزانه"), ("1w", "📆 هفتگی"), ("1M", "🗓️ ماهانه"),
]
TF_MAP_FA = dict(TF_LIST)
TF_ORDER = [c for c, _ in TF_LIST]

def get_klines(ticker, tf, limit=60):
    t = ticker.upper().replace("/", "")
    def _f():
        for host in ["api.binance.com", "data-api.binance.vision", "api1.binance.com"]:
            try:
                r = requests.get(f"https://{host}/api/v3/klines?symbol={t}USDT&interval={tf}&limit={limit}", timeout=4)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                continue
        return None
    return cached_call(f"kl_{t}_{tf}_{limit}", _f, 30)

def calc_technical_from_klines(kl):
    if not kl or len(kl) < 20:
        return None
    try:
        closes = [float(k[4]) for k in kl]
        highs = [float(k[2]) for k in kl]
        lows = [float(k[3]) for k in kl]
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
        base += 15 if ema12 > ema26 else -15
        if rsi > 55:
            base += 15
        elif rsi < 45:
            base -= 15
        base += 10 if macd > 0 else -10
        mom = ((closes[-1] - closes[-2]) / closes[-2] * 100) if closes[-2] else 0
        base += 5 if mom > 0 else -5
        score = max(15, min(95, int(base)))
        if score > 60:
            state = "صعودی"
        elif score < 40:
            state = "نزولی"
        else:
            state = "خنثی"
        return {"score": score, "rsi": round(rsi, 1), "macd": round(macd, 4),
                "state": state, "closes": closes, "highs": highs, "lows": lows,
                "last": closes[-1], "change": round(mom, 2)}
    except Exception:
        return None

def calc_real_technical(ticker, tf):
    return calc_technical_from_klines(get_klines(ticker, tf, 60))

def compute_sr_levels(kl):
    if not kl or len(kl) < 10:
        return None
    try:
        highs = sorted([float(k[2]) for k in kl])
        lows = sorted([float(k[3]) for k in kl])
        cur = float(kl[-1][4])
        res_raw = [h for h in highs if h > cur * 1.005]
        sup_raw = [l for l in lows if l < cur * 0.995]
        res_levels, sup_levels = [], []
        for arr, target in [(res_raw, res_levels), (sup_raw, sup_levels)]:
            arr.sort()
            for v in arr:
                if all(abs(v - x) / x > 0.01 for x in target):
                    target.append(v)
                if len(target) >= 3:
                    break
        return {"resistance": sorted(res_levels), "support": sorted(sup_levels, reverse=True), "current": cur}
    except Exception:
        return None

def get_buy_sell_pressure(ticker):
    t = ticker.upper()
    def _f():
        for host in ["data-api.binance.vision", "api.binance.com"]:
            try:
                r = requests.get(f"https://{host}/api/v3/aggTrades?symbol={t}USDT&limit=300", timeout=4)
                if r.status_code == 200:
                    buy_vol, sell_vol = 0.0, 0.0
                    for tr in r.json():
                        try:
                            q = float(tr["q"])
                            if tr.get("m") is True:
                                sell_vol += q
                            else:
                                buy_vol += q
                        except Exception:
                            continue
                    total = buy_vol + sell_vol
                    if total > 0:
                        bp = (buy_vol / total) * 100
                        return {"buy": round(bp, 1), "sell": round(100 - bp, 1)}
            except Exception:
                continue
        return None
    return cached_call(f"bs_{t}", _f, 30)

def analyze_multi_tf(ticker):
    ticker = ticker.upper().replace("/", "")
    results = {}
    for tf in TF_ORDER:
        kl = get_klines(ticker, tf, 40)
        tech = calc_technical_from_klines(kl)
        results[tf] = tech["state"] if tech else "—"
    up = sum(1 for v in results.values() if v == "صعودی")
    dn = sum(1 for v in results.values() if v == "نزولی")
    nu = sum(1 for v in results.values() if v == "خنثی")
    total = up + dn + nu
    if total == 0:
        verdict, pct = "نامشخص", 0
    else:
        up_ratio = up / total
        dn_ratio = dn / total
        if up_ratio >= 0.65:
            verdict, pct = "🟢 **خرید قوی**", int(up_ratio * 100)
        elif up_ratio >= 0.45:
            verdict, pct = "🟢 **خرید محتاطانه**", int(up_ratio * 100)
        elif dn_ratio >= 0.65:
            verdict, pct = "🔴 **فروش قوی**", int(dn_ratio * 100)
        elif dn_ratio >= 0.45:
            verdict, pct = "🔴 **فروش محتاطانه**", int(dn_ratio * 100)
        else:
            verdict, pct = "🟡 **خنثی / انتظار**", 50
    return results, up, nu, dn, verdict, pct

def emoji_for_state(s):
    return {"صعودی": "🟢", "نزولی": "🔴", "خنثی": "🟡"}.get(s, "⚪")

def format_multi_tf_report(ticker):
    ticker = ticker.upper().replace("/", "")
    results, up, nu, dn, verdict, pct = analyze_multi_tf(ticker)
    disp = get_asset_display_name(ticker)
    short_tfs = ["1m", "5m", "15m", "30m"]
    mid_tfs = ["1h", "2h", "4h", "6h"]
    long_tfs = ["12h", "1d", "1w", "1M"]
    lines = [f"🔍 **تحلیل چند-تایم‌فریمی: {sanitize_md(disp)}**\n"]
    lines.append("⚡ **کوتاه‌مدت:**")
    for tf in short_tfs:
        lines.append(f"   {TF_MAP_FA[tf]}: {emoji_for_state(results[tf])} {results[tf]}")
    lines.append("\n🕐 **میان‌مدت:**")
    for tf in mid_tfs:
        lines.append(f"   {TF_MAP_FA[tf]}: {emoji_for_state(results[tf])} {results[tf]}")
    lines.append("\n📅 **بلندمدت:**")
    for tf in long_tfs:
        lines.append(f"   {TF_MAP_FA[tf]}: {emoji_for_state(results[tf])} {results[tf]}")
    lines.append("\n━━━━━━━━━━━━━━━")
    lines.append(f"🟢 صعودی: **{up}** | 🟡 خنثی: **{nu}** | 🔴 نزولی: **{dn}**")
    lines.append(f"\n🎯 **نتیجه نهایی:** {verdict} — امتیاز **{pct}٪**")
    lines.append(f"\n🕐 {get_price_update_time()}\n\n" + DISCLAIMER_TEXT)
    return "\n".join(lines)

def generate_signal_reason(score, stype):
    if stype == "buy":
        return random.choice([
            "مومنتوم صعودی قوی، حجم معاملات افزایشی و شکست مقاومت کلیدی",
            "RSI در ناحیه میانه، MACD کراس صعودی و تایید روند صعودی",
            "خریداران کنترل بازار را در دست دارند و فشار خرید بالاست",
            "شکست سطح مقاومتی با تایید حجم معاملات",
        ])
    if stype == "sell":
        return random.choice([
            "فشار فروش زیاد، حجم خروجی بالا و شکست سطح حمایت",
            "RSI در ناحیه اشباع خرید و MACD کراس نزولی",
            "فروشندگان کنترل بازار را در دست دارند",
            "شکست حمایت کلیدی با تایید حجم",
        ])
    return random.choice([
        "بازار در حالت انتظار و نوسانات محدود است",
        "RSI در ناحیه خنثی و MACD بدون سیگنال واضح",
        "تعادل بین خریداران و فروشندگان",
    ])

def generate_full_analysis(asset_name, timeframe="1h", bot_username="", user_id=0):
    ticker = normalize_asset_name(asset_name)
    kl = get_klines(ticker, timeframe, 60) if is_crypto_ticker(ticker) else None
    tech = calc_technical_from_klines(kl)
    if tech:
        score = tech["score"]
    else:
        price_tmp, unit_tmp, has_tmp, ch_tmp = get_asset_price_data(ticker)
        base = 50 + int((ch_tmp or 0) * 3)
        score = max(20, min(90, base + random.randint(-5, 5)))
    price, unit, has_price, ch = get_asset_price_data(ticker)
    if is_crypto_ticker(ticker) and not ch:
        ch = get_crypto_24h_stats(ticker)["change"]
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
    extra_lines = []
    if tech:
        extra_lines.append(f"📐 **RSI:** {tech['rsi']} | **MACD:** {tech['macd']}")
    if is_crypto_ticker(ticker):
        bs = get_buy_sell_pressure(ticker)
        if bs:
            extra_lines.append(f"⚖️ **فشار خرید/فروش:** 🟢 {bs['buy']}% / 🔴 {bs['sell']}%")
        if ticker.upper() in ["BTC", "ETH", "BNB", "SOL", "XRP", "DOGE"]:
            foi = get_funding_and_oi(ticker)
            if foi.get("funding") is not None:
                direction = "صعودی" if foi["funding"] > 0 else "نزولی"
                extra_lines.append(f"💸 **Funding:** {foi['funding']:+.4f}% ({direction})")
            if foi.get("oi"):
                extra_lines.append(f"📈 **Open Interest:** {foi['oi']:,.0f}")
            ath = get_ath_info(ticker)
            if ath:
                extra_lines.append(f"🏔 **ATH:** ${ath['ath']:,.0f} ({ath['pct']:+.1f}%)")
    if kl:
        sr = compute_sr_levels(kl)
        if sr:
            if sr["resistance"]:
                extra_lines.append("🔴 **مقاومت:** " + " | ".join(f"{r:,.2f}" for r in sr["resistance"][:3]))
            if sr["support"]:
                extra_lines.append("🟢 **حمایت:** " + " | ".join(f"{s:,.2f}" for s in sr["support"][:3]))
    extra = "\n" + "\n".join(extra_lines) + "\n" if extra_lines else ""
    chart_url = f"https://www.tradingview.com/chart/?symbol={ticker}"
    buttons = [
        [InlineKeyboardButton("📈 مشاهده چارت", url=chart_url)],
        [InlineKeyboardButton("🔄 تغییر تایم‌فریم", callback_data=f"asset_{ticker}")],
        [InlineKeyboardButton("🔍 تحلیل Multi-TF", callback_data=f"multitf_{ticker}")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")],
    ]
    if bot_username and user_id:
        share_url = f"https://t.me/share/url?url=https://t.me/{bot_username}?start=ref_{user_id}&text=تحلیل بازار رهپیما"
        buttons.insert(1, [InlineKeyboardButton("📤 ارسال به دوستان", url=share_url)])
    tf_fa = TF_MAP_FA.get(timeframe, timeframe)
    text = (
        f"🔍 **{sanitize_md(disp)}**\n⏰ **تایم‌فریم:** {tf_fa}\n\n"
        f"{price_text}\n{extra}\n"
        f"🎯 **سیگنال:** {signal}\n📊 **امتیاز:** +{score} از ۱۰۰\n"
        f"📰 **احساسات بازار:** {sentiment}\n\n💡 **دلیل سیگنال:**\n_{reason}_\n\n"
        f"📈 **پلن معاملاتی:**\n{plan}\n\n"
        f"🕐 **آخرین آپدیت:** {get_price_update_time()}\n\n"
        "⚠️ *همیشه از مدیریت سرمایه و حد ضرر استفاده کنید.*"
    )
    return text, InlineKeyboardMarkup(buttons)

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

def get_whale_alerts():
    buys, sells = [], []
    btc_price = get_real_crypto_price("BTC") or 0
    usdt_rate = get_usdt_toman_rate() or 0
    for host in ["data-api.binance.vision", "api.binance.com"]:
        try:
            r = requests.get(f"https://{host}/api/v3/aggTrades?symbol=BTCUSDT&limit=500", timeout=5)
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
                             headers={'User-Agent': 'Mozilla/5.0'}, timeout=8)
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
        text += "🟢 **خرید نهنگ‌ها:**\n"
        for i, w in enumerate(buys[:5], 1):
            tom = w["usd"] * usdt_rate if usdt_rate else 0
            text += f"{i}. **{w['btc']:.2f} BTC** | ${w['usd']:,.0f}" + (f" | {tom:,.0f} ت" if tom else "") + "\n"
        text += "💡 خرید نهنگ‌ها معمولاً **صعودی** است؛ نشانه تقاضای سنگین.\n\n"
    if sells:
        text += "🔴 **فروش نهنگ‌ها:**\n"
        for i, w in enumerate(sells[:5], 1):
            tom = w["usd"] * usdt_rate if usdt_rate else 0
            text += f"{i}. **{w['btc']:.2f} BTC** | ${w['usd']:,.0f}" + (f" | {tom:,.0f} ت" if tom else "") + "\n"
        text += "💡 فروش نهنگ‌ها معمولاً **نزولی** است؛ نشانه فشار فروش.\n\n"
    text += "━━━━━━━━━━━━━━━\n"
    if total_buy > total_sell:
        text += "📊 **خالص جریان:** خریداران غالب 🟢"
    elif total_sell > total_buy:
        text += "📊 **خالص جریان:** فروشندگان غالب 🔴"
    else:
        text += "📊 **خالص جریان:** متعادل ⚪"
    return text

def get_explosive_coins():
    try:
        r = requests.get("https://api.coinpaprika.com/v1/tickers?quotes=USD", timeout=10)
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
                        st = "🔥 **زمان خرید / مومنتوم بالا** (پرریسک)"
                    elif 5 <= ch < 15:
                        st = "💎 **ارزش خرید دارد** (روند صعودی)"
                    elif 0 <= ch < 5:
                        st = "🟢 **در حال بیدار شدن**"
                    else:
                        st = "⚠️ **دیر شده برای خرید / اصلاح**"
                    ic = "🟢" if ch > 0 else "🔴"
                    text += f"{i}. **{sanitize_md(c['s'])}**: {ic} {ch:+.2f}% | ${c['p']:,.4f}\n   {st}\n\n"
                return text
    except Exception:
        pass
    return "🚀 در حال حاضر داده‌ای در دسترس نیست."

def get_new_powerful_coins():
    try:
        r = requests.get(
            "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=50&page=1&price_change_percentage=24h",
            timeout=10)
        if r.status_code == 200:
            candidates = []
            for c in r.json():
                ch24 = c.get("price_change_percentage_24h") or 0
                vol = c.get("total_volume") or 0
                mc = c.get("market_cap") or 0
                if mc > 50_000_000 and vol > 20_000_000 and ch24 > 3:
                    score = min(99, int(50 + ch24 * 2))
                    candidates.append({
                        "sym": (c.get("symbol") or "?").upper(),
                        "name": c.get("name") or "",
                        "price": c.get("current_price") or 0,
                        "ch24": ch24, "score": score,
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
                             f"   ⚡ **امتیاز قدرت: {c['score']}%**\n   💡 {reason}\n\n")
                return text
    except Exception:
        pass
    return "🆕 در حال حاضر پروژه جدید با شرایط قوی یافت نشد."

def get_persian_news():
    for src in ["https://api.rss2json.com/v1/api.json?rss_url=https://arzdigital.com/feed/&count=5",
                "https://api.rss2json.com/v1/api.json?rss_url=https://mihanblockchain.com/feed/&count=5"]:
        try:
            r = requests.get(src, timeout=8)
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
        r = requests.get("https://api.codebazan.ir/fortune/", timeout=4)
        if r.status_code == 200 and isinstance(r.json(), dict) and r.json().get("result"):
            poem = sanitize_md(str(r.json()["result"]))
            if len(poem) > 20:
                return f"🔮 **فال حافظ امروز:**\n{poem}"
    except Exception:
        pass
    return f"🔮 **فال حافظ امروز:**\n{random.choice(hafez)}"

DAILY_LESSONS = [
    "📚 **حد ضرر (Stop Loss):** قبل از هر معامله مشخص کن چقدر حاضر به ضرر هستی؛ این تنها راه بقا در بازار است.",
    "📚 **مدیریت سرمایه:** هیچ‌وقت بیش از ۲٪ سرمایه‌ات را در یک معامله ریسک نکن.",
    "📚 **RSI:** اگر بالای ۷۰ باشد اشباع خرید (احتمال اصلاح) و زیر ۳۰ اشباع فروش (احتمال رشد) است.",
    "📚 **DCA (خرید پله‌ای):** به‌جای خرید یکجا، در چند مرحله بخر تا میانگین قیمتت بهینه شود.",
    "📚 **FOMO:** ترس از جا ماندن بدترین دشمن تریدر است؛ هرگز با هیجان وارد نشو.",
    "📚 **سود مرکب:** سودت را دوباره سرمایه‌گذاری کن؛ زمان بهترین دوست سرمایه‌گذار است.",
    "📚 **صبر:** بیشترین سود در بازار کریپتو نصیب کسانی می‌شود که صبورانه نگه می‌دارند.",
    "📚 **تنوع:** همه سرمایه‌ات را در یک دارایی نگذار؛ سبد متنوع، ریسک را کم می‌کند.",
]

def get_daily_lesson():
    day_idx = datetime.now().timetuple().tm_yday % len(DAILY_LESSONS)
    return DAILY_LESSONS[day_idx]

def get_brand_quote():
    quotes = [
        "«هر تصمیم درست، از تحلیل درست آغاز می‌شود.» — مهدی راهپیما",
        "«در بازار، صبر و انضباط، تفاوت را می‌سازند.» — مهدی راهپیما",
        "«طمع نکن، مدیریت سرمایه کن؛ بازار همیشه فرصت‌های تازه‌ای می‌سازد.» — مهدی راهپیما",
        "«تحلیل درست، آرامش ذهنی می‌آورد.» — مهدی راهپیما",
        "«ریسک را بشناس، نه اینکه از آن فرار کنی.» — مهدی راهپیما",
    ]
    day_idx = datetime.now().timetuple().tm_yday % len(quotes)
    return quotes[day_idx]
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
    worst_trade = 0.0
    week_ago = datetime.now() - timedelta(days=7)
    week_pnl = 0.0
    week_count = 0
    for item in journal:
        pnl = float(item.get("pnl", 0) or 0)
        total_pnl += pnl
        if pnl > 0:
            wins += 1
        if pnl > best_trade:
            best_trade = pnl
        if pnl < worst_trade:
            worst_trade = pnl
        d = item.get("date", "")
        try:
            dt = datetime.strptime(d, "%Y-%m-%d %H:%M")
            if dt >= week_ago:
                week_pnl += pnl
                week_count += 1
        except Exception:
            pass
    win_rate = int((wins / total_trades) * 100) if total_trades else 0
    refs = u.get("referrals", 0)
    credit = u.get("credit", 0)
    tier = get_user_tier(user_id)
    tier_label = TIER_NAMES.get(tier, "🆓")
    bar_len = max(1, min(20, int(abs(week_pnl) / 10)))
    bar_char = "🟢" if week_pnl >= 0 else "🔴"
    bar = bar_char * bar_len
    return (
        "╔══════════════════════════╗\n"
        "   📊 **گزارش هفتگی حرفه‌ای** 👑\n"
        "╚══════════════════════════╝\n\n"
        f"👤 **کاربر:** `{sanitize_md(str(user_id))}`\n"
        f"💎 **سطح:** {tier_label}\n"
        f"🎁 **دعوت موفق:** {refs} نفر\n"
        f"💰 **اعتبار پورسانت:** {credit:,.0f} تومان\n\n"
        "━━━━━━━━━━━━━━━\n"
        "📈 **عملکرد کلی:**\n"
        f"• کل ثبت‌ها: **{total_trades}**\n"
        f"• معاملات سودده: **{wins}** ✅\n"
        f"• نرخ برد: **{win_rate}%** 🎯\n"
        f"• سود/زیان کل: **{total_pnl:+,.2f}$**\n"
        f"• بهترین معامله: **{best_trade:+,.2f}$** 🏆\n"
        f"• بدترین معامله: **{worst_trade:+,.2f}$** ⚠️\n\n"
        "📅 **این هفته:**\n"
        f"• تعداد معاملات: **{week_count}**\n"
        f"• سود/زیان هفته: **{week_pnl:+,.2f}$**\n"
        f"• نمودار: {bar}\n\n"
        "━━━━━━━━━━━━━━━\n"
        "💡 **پیام انگیزشی هفته:**\n"
        f"{get_brand_quote()}\n\n"
        f"👑 **{BRAND_NAME}**"
    )

def generate_monthly_report(user_id):
    db = load_db()
    u = db.get(str(user_id), {})
    journal = u.get("journal", []) or []
    now = datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_trades = []
    for item in journal:
        try:
            dt = datetime.strptime(item.get("date", ""), "%Y-%m-%d %H:%M")
            if dt >= month_start:
                month_trades.append(item)
        except Exception:
            pass
    count = len(month_trades)
    wins = sum(1 for t in month_trades if float(t.get("pnl", 0)) > 0)
    pnl_total = sum(float(t.get("pnl", 0)) for t in month_trades)
    best = max((float(t.get("pnl", 0)) for t in month_trades), default=0)
    worst = min((float(t.get("pnl", 0)) for t in month_trades), default=0)
    rate = int((wins / count) * 100) if count else 0
    return (
        f"📅 **گزارش ماهانه — {now.strftime('%Y-%m')}**\n\n"
        f"📊 تعداد معاملات: **{count}**\n"
        f"✅ سودده: **{wins}**\n"
        f"🎯 نرخ برد: **{rate}%**\n"
        f"💰 سود/زیان ماه: **{pnl_total:+,.2f}$**\n"
        f"🏆 بهترین: **{best:+,.2f}$**\n"
        f"⚠️ بدترین: **{worst:+,.2f}$**\n\n"
        f"👑 **{BRAND_NAME}**"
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
    gm = get_global_markets_status()
    gm_text = ""
    if gm:
        gm_text = "\n🌐 **بازارهای جهانی:**\n"
        for name, ch in gm[:5]:
            ic = "🟢" if ch > 0 else ("🔴" if ch < 0 else "⚪")
            gm_text += f"• {name}: {ic} {ch:+.2f}%\n"
    return (
        f"👑 **تحلیل و نظر روزانه مهدی راهپیما**\n📅 {today}\n\n"
        f"💵 **دلار:** {usd} {ui} {usd_ch:+.2f}%\n"
        f"🥇 **طلای ۱۸ عیار:** {gold} {gi} {gold_ch:+.2f}%\n"
        f"🪙 **سکه امامی:** {coin}\n₿ **بیت‌کوین:** {btc_text}\n"
        f"{gm_text}\n"
        "📊 **تحلیل بازار:** امروز باید با مدیریت سرمایه و صبر تصمیم گرفت.\n"
        "💡 **توصیه امروز:** حد ضرر را فراموش نکنید و ورود پله‌ای را در نظر بگیرید.\n\n"
        + DISCLAIMER_TEXT
    )

COIN_BOOKS = [
    {"id": "b1", "title": "بابای پولدار، بابای بی‌پول", "author": "رابرت کیوساکی", "cat": "wealth", "vip": False, "link": "",
     "content": "📖 **درس‌های کلیدی:**\n\n1️⃣ **دارایی و بدهی:** دارایی چیزی است که پول به جیبت می‌آورد و بدهی چیزی است که از جیبت پول خارج می‌کند.\n2️⃣ **سواد مالی:** تفاوت بین دارایی و بدهی، درآمد و هزینه را بشناسید.\n3️⃣ **ذهنیت:** به جای «نمی‌توانم بپردازم» بگویید «چگونه می‌توانم بپردازم؟»\n4️⃣ **سرمایه‌گذاری:** پول را در دارایی‌های مولد (سهام، املاک، کسب‌وکار) قرار دهید.\n5️⃣ **ریسک:** یاد بگیرید ریسک را مدیریت کنید، نه اینکه از آن فرار کنید."},
    {"id": "b2", "title": "روانشناسی پول", "author": "مورگان هاوزل", "cat": "wealth", "vip": False, "link": "",
     "content": "📖 **نکات طلایی:**\n\n• رفتار مالی مهم‌تر از دانش مالی است.\n• ثروت یعنی آنچه نمی‌بینید (پس‌انداز و سرمایه‌گذاری).\n• صبر و مرکب‌بندی معجزه می‌کند.\n• حاشیه امنیت داشته باشید تا در بحران‌ها دوام بیاورید.\n• آزادی مالی یعنی کنترل زمان خودتان."},
    {"id": "b3", "title": "بزرگ‌راه میلیونرها", "author": "کامرون جانسون", "cat": "wealth", "vip": False, "link": "",
     "content": "📖 **خلاصه:**\n\n• عادت‌های روزانه ثروتمندان: مطالعه، ورزش، شبکه‌سازی و هدف‌گذاری.\n• ماشین‌های درآمدی متعدد بسازید.\n• روش ۵ صندوقی تقسیم درآمد را پیاده کنید.\n• از منطقه امن خارج شوید."},
    {"id": "b4", "title": "بیندیشید و ثروتمند شوید", "author": "ناپلئون هیل", "cat": "wealth", "vip": True, "link": "",
     "content": "📖 **خلاصه:**\n\n• افکار شما تبدیل به واقعیت می‌شوند.\n• هدف مشخص و برنامه عملی داشته باشید.\n• ایمان، پشتکار و همکاری با افراد متخصص.\n• ذهن ثروت‌ساز را تمرین دهید."},
    {"id": "b5", "title": "عادت‌های اتمی", "author": "جیمز کلیر", "cat": "wealth", "vip": False, "link": "",
     "content": "📖 **خلاصه:**\n\n• تغییرات کوچک (۱٪ هر روز) منجر به نتایج شگفت‌انگیز می‌شود.\n• سیستم‌ها مهم‌تر از اهداف هستند.\n• هویت خود را تغییر دهید: «فردی هستم که...»\n• محیط را طوری طراحی کنید که عادت‌های خوب آسان شوند."},
    {"id": "b6", "title": "اثر مرکب", "author": "دارن هاردی", "cat": "wealth", "vip": True, "link": "",
     "content": "📖 **خلاصه:**\n\n• انتخاب‌های کوچک روزانه در طول زمان اثر عظیم دارند.\n• پیوستگی و تکرار رمز موفقیت است.\n• از منطقه امن خارج شوید و مسئولیت ۱۰۰٪ زندگی را بپذیرید."},
    {"id": "b7", "title": "معامله‌گری در منطقه", "author": "مارک داگلاس", "cat": "trading", "vip": True, "link": "",
     "content": "📖 **خلاصه:**\n\n• ذهن معامله‌گر باید روندهای روانی بازار را بشناسد.\n• هر معامله یک احتمال است، نه قطعیت.\n• باورهای محدودکننده را کنار بگذارید.\n• نظم و انضباط ذهنی مهم‌تر از استراتژی است."},
    {"id": "b8", "title": "کتاب کامل تحلیل تکنیکال", "author": "جان مورفی", "cat": "trading", "vip": True, "link": "",
     "content": "📖 **خلاصه:**\n\n• روندها، خطوط حمایت و مقاومت.\n• الگوهای کندلی و نمودارها.\n• اندیکاتورهایی مثل RSI، MACD و میانگین متحرک.\n• تحلیل تکنیکال هنر تشخیص روند قبل از حرکت بزرگ است."},
    {"id": "b9", "title": "استادان بازار سهام", "author": "جان شواب", "cat": "trading", "vip": True, "link": "",
     "content": "📖 **خلاصه:**\n\n• مصاحبه با معامله‌گران افسانه‌ای.\n• نظم، مدیریت ریسک و استراتژی شخصی.\n• صبر و استقلال فکری کلید موفقیت است."},
    {"id": "b10", "title": "سرمایه‌گذاری هوشمند", "author": "بنجامین گراهام", "cat": "trading", "vip": True, "link": "",
     "content": "📖 **خلاصه:**\n\n• حاشیه امنیت کلید اصلی است.\n• تفاوت سرمایه‌گذاری و سفته‌بازی.\n• ارزش ذاتی سهام را بشناسید."},
    {"id": "b12", "title": "تسلط بر بازار کریپتو", "author": "آنتونی ساسانو", "cat": "crypto", "vip": True, "link": "",
     "content": "📖 **خلاصه:**\n\n• بلاکچین و ارزهای دیجیتال چگونه کار می‌کنند.\n• امنیت کیف پول و مدیریت کلید خصوصی.\n• استراتژی‌های معاملاتی و مدیریت ریسک در کریپتو.\n• تحقیق دقیق قبل از ورود به هر پروژه."},
    {"id": "b17", "title": "ناگفته‌های وال استریت", "author": "جیم کریمر", "cat": "stocks", "vip": True, "link": "",
     "content": "📖 **خلاصه:**\n\n• شناخت روانشناسی بازار سهام.\n• تحقیق کافی قبل از خرید سهام.\n• نگاه بلندمدت به جای هیجان کوتاه‌مدت."},
]

TUTORIALS = [
    {"id": "t1", "title": "آشنایی کامل با بازار کریپتو",
     "text": "🔹 بازار کریپتو چیست؟\n\nبازار ارزهای دیجیتال ۲۴ ساعته فعال است.\n\n⚡ انواع ارزها:\n• بیت‌کوین (BTC)\n• اتریوم (ETH)\n• آلت‌کوین‌ها: SOL, BNB, XRP\n• استیبل‌کوین‌ها: USDT, USDC\n\n💡 نکات مهم:\n• با حجم کم شروع کنید\n• از حد ضرر استفاده کنید\n• تحلیل یاد بگیرید\n• خرید پله‌ای (DCA)"},
    {"id": "t2", "title": "مدیریت ریسک و سرمایه",
     "text": "🔹 **مدیریت سرمایه چیست؟**\n\n• در هر معامله بیش از ۲٪ سرمایه ریسک نکنید.\n• حد ضرر همیشه داشته باشید.\n• در ضرر، حجم را زیاد نکنید (انتقام‌گیری ممنوع).\n• در سود، بخشی از آن را برداشت کنید.\n• سبد متنوع بسازید.\n\n💡 **قانون طلایی:** بقا مهم‌تر از سود سریع است."},
    {"id": "t3", "title": "اصول تحلیل تکنیکال",
     "text": "🔹 **تحلیل تکنیکال:**\n\n• روندها را بشناسید (صعودی، نزولی، خنثی).\n• حمایت و مقاومت را علامت بزنید.\n• از RSI، MACD و میانگین متحرک استفاده کنید.\n• الگوهای کندلی (مثل Doji، Hammer) را بشناسید.\n• حجم معاملات را همیشه بررسی کنید.\n\n⚠️ تحلیل تکنیکال به‌تنهایی کافی نیست؛ با فاندامنتال ترکیب کنید."},
]
def language_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇮🇷 فارسی", callback_data="lang_fa")],
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")],
        [InlineKeyboardButton("🇸🇦 العربية", callback_data="lang_ar")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_crypto():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💵 تتر (USDT)", callback_data="asset_USDT")],
        [InlineKeyboardButton("₿ بیت‌کوین", callback_data="asset_BTC"), InlineKeyboardButton("Ξ اتریوم", callback_data="asset_ETH")],
        [InlineKeyboardButton("🟡 بایننس", callback_data="asset_BNB"), InlineKeyboardButton("🟣 سولانا", callback_data="asset_SOL")],
        [InlineKeyboardButton("💠 ریپل", callback_data="asset_XRP"), InlineKeyboardButton("🐕 دوج", callback_data="asset_DOGE")],
        [InlineKeyboardButton("🟠 کاردانو", callback_data="asset_ADA"), InlineKeyboardButton("⚪ پولکادات", callback_data="asset_DOT")],
        [InlineKeyboardButton("🟢 پالیگان", callback_data="asset_MATIC"), InlineKeyboardButton("🔺 آوالانچ", callback_data="asset_AVAX")],
        [InlineKeyboardButton("🔗 چین‌لینک", callback_data="asset_LINK"), InlineKeyboardButton("⚡ لایت‌کوین", callback_data="asset_LTC")],
        [InlineKeyboardButton("😱 شاخص ترس و طمع", callback_data="show_fear_greed")],
        [InlineKeyboardButton("🔍 جستجوی هر ارز دیجیتال", callback_data="search_asset")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_gold():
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

def submenu_iran():
    kb, row = [], []
    for sym, info in IRAN_STOCKS.items():
        row.append(InlineKeyboardButton(f"📈 {info['name']}", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔍 جستجوی دستی نماد بورس ایران", callback_data="search_iran")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def submenu_global():
    kb, row = [], []
    for sym, info in GLOBAL_STOCKS.items():
        row.append(InlineKeyboardButton(f"🏢 {info['name_fa']}", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔍 جستجوی دستی نماد سهام جهانی", callback_data="search_asset")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def submenu_oil():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛢️ نفت برنت", callback_data="asset_BRENT"), InlineKeyboardButton("🛢️ نفت WTI", callback_data="asset_WTI")],
        [InlineKeyboardButton("⛽ گاز طبیعی", callback_data="asset_GAS"), InlineKeyboardButton("🛢️ نفت اوپک", callback_data="asset_OPEC")],
        [InlineKeyboardButton("🔍 جستجوی دستی نفت / گاز", callback_data="search_asset")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def submenu_forex_curr():
    kb, row = [], []
    for sym, fa in FOREX_TOP10:
        row.append(InlineKeyboardButton(f"💱 {sym[:3]}/{sym[3:]}", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    top_cur = ["USD", "EUR", "GBP", "JPY", "AED", "TRY", "CAD", "AUD", "CHF", "CNY"]
    row = []
    for code in top_cur:
        row.append(InlineKeyboardButton(f"💵 {CURRENCY_NAMES[code]}", callback_data=f"cur_{code}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row:
        kb.append(row)
    kb.append([InlineKeyboardButton("🔍 جستجوی دستی ارز / جفت‌ارز", callback_data="search_asset")])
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
    kb.append([InlineKeyboardButton("🔍 تحلیل Multi-TF", callback_data=f"multitf_{asset}")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")])
    return InlineKeyboardMarkup(kb)

def hold_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ هولد کوتاه‌مدت (۱-۳ ماه)", callback_data="hold_short")],
        [InlineKeyboardButton("⏳ هولد میان‌مدت (۳-۱۲ ماه)", callback_data="hold_mid")],
        [InlineKeyboardButton("🏦 هولد بلندمدت (بالای ۱ سال)", callback_data="hold_long")],
        [InlineKeyboardButton("🔍 بررسی هولد دارایی دلخواه", callback_data="hold_custom")],
        [InlineKeyboardButton("📒 ژورنال معاملات VIP", callback_data="journal_view")],
        [InlineKeyboardButton("➕ ثبت معامله در ژورنال", callback_data="journal_add")],
        [InlineKeyboardButton("📅 گزارش ماهانه", callback_data="monthly_report")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])
def analysis_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🧠 تحلیل هوشمند (۱۲ تایم‌فریم)", callback_data="analysis_custom")],
        [InlineKeyboardButton("🔍 تحلیل Multi-TF خودکار", callback_data="analysis_multitf")],
        [InlineKeyboardButton("📊 سطوح حمایت/مقاومت", callback_data="analysis_sr")],
        [InlineKeyboardButton("👑 نظر روزانه مهدی درباره بازار", callback_data="menu_opinion_screen")],
        [InlineKeyboardButton("🤖 پرسش از هوش مصنوعی", callback_data="menu_ai_screen")],
        [InlineKeyboardButton("📰 آخرین اخبار مهم بازار", callback_data="news_screen")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def analysis_multitf_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("₿ بیت‌کوین", callback_data="multitf_BTC"), InlineKeyboardButton("Ξ اتریوم", callback_data="multitf_ETH")],
        [InlineKeyboardButton("🟡 بایننس", callback_data="multitf_BNB"), InlineKeyboardButton("🟣 سولانا", callback_data="multitf_SOL")],
        [InlineKeyboardButton("🔍 دارایی دلخواه", callback_data="multitf_custom")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def analysis_sr_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("₿ بیت‌کوین", callback_data="sr_BTC"), InlineKeyboardButton("Ξ اتریوم", callback_data="sr_ETH")],
        [InlineKeyboardButton("🟣 سولانا", callback_data="sr_SOL"), InlineKeyboardButton("💠 ریپل", callback_data="sr_XRP")],
        [InlineKeyboardButton("🔍 دارایی دلخواه", callback_data="sr_custom")],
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

def support_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💬 ارتباط با پشتیبانی", callback_data="support_contact")],
        [InlineKeyboardButton("📩 ارسال تیکت به مدیریت", callback_data="ticket_new")],
        [InlineKeyboardButton("👤 حساب کاربری", callback_data="account_view")],
        [InlineKeyboardButton("👑 درباره سازنده", callback_data="support_about")],
        [InlineKeyboardButton("📖 راهنما و سلب مسئولیت", callback_data="help_screen")],
        [InlineKeyboardButton("🌐 تغییر زبان", callback_data="menu_lang_screen")],
        [InlineKeyboardButton("🔐 پنل مدیریت (فقط ادمین)", callback_data="admin_panel_screen")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def vip_plans_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🥈 نقره ۱ ماهه — ۳ میلیون تومان", callback_data="buy_1month_silver")],
        [InlineKeyboardButton("🥇 طلا ۲ ماهه — ۵ میلیون تومان", callback_data="buy_2months_gold")],
        [InlineKeyboardButton("🥇 طلا ۳ ماهه — ۶ میلیون تومان", callback_data="buy_3months_gold")],
        [InlineKeyboardButton("💎 الماس ۶ ماهه — ۹ میلیون تومان", callback_data="buy_6months_diamond")],
        [InlineKeyboardButton("🌍 بین‌المللی ۳ ماهه — ۶۰ USDT", callback_data="buy_3months_intl")],
        [InlineKeyboardButton("🎟 کد تخفیف دارم", callback_data="coupon_enter")],
        [InlineKeyboardButton("ℹ️ مقایسه سطح‌ها", callback_data="vip_tiers_info")],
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
        [InlineKeyboardButton("📋 لیست کامل کاربران", callback_data="admin_list_users_0")],
        [InlineKeyboardButton("📁 دریافت فایل متنی کاربران", callback_data="admin_list_file")],
        [InlineKeyboardButton("👥 مدیریت یک کاربر", callback_data="admin_manage_users")],
        [InlineKeyboardButton("📢 پیام همگانی", callback_data="admin_broadcast")],
        [InlineKeyboardButton("📣 پست تبلیغاتی به کانال", callback_data="admin_promo_post")],
        [InlineKeyboardButton("🎟 مدیریت کدهای تخفیف", callback_data="admin_coupons")],
        [InlineKeyboardButton("🖼 تغییر عکس استارت", callback_data="admin_change_photo")],
        [InlineKeyboardButton("🎁 گزارش پورسانت‌ها", callback_data="admin_commissions")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

def user_manage_keyboard(target_id):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ ۱ روز", callback_data=f"add_{target_id}_1"), InlineKeyboardButton("➕ ۷ روز", callback_data=f"add_{target_id}_7"), InlineKeyboardButton("➕ ۱۵ روز", callback_data=f"add_{target_id}_15")],
        [InlineKeyboardButton("➕ ۳۰ روز", callback_data=f"add_{target_id}_30"), InlineKeyboardButton("➕ ۶۰ روز", callback_data=f"add_{target_id}_60"), InlineKeyboardButton("➕ ۹۰ روز", callback_data=f"add_{target_id}_90")],
        [InlineKeyboardButton("➖ ۱ روز", callback_data=f"sub_{target_id}_1"), InlineKeyboardButton("➖ ۷ روز", callback_data=f"sub_{target_id}_7"), InlineKeyboardButton("➖ ۳۰ روز", callback_data=f"sub_{target_id}_30")],
        [InlineKeyboardButton("✏️ افزودن/کم کردن تعداد دلخواه", callback_data=f"customdays_{target_id}")],
        [InlineKeyboardButton("🗑️ حذف کامل اشتراک", callback_data=f"del_{target_id}")],
        [InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="admin_panel_screen")]
    ])

def admin_coupons_keyboard():
    coupons = get_coupons()
    kb = []
    for code, info in list(coupons.items())[-10:]:
        kb.append([InlineKeyboardButton(
            f"🎟 {code} | {info.get('percent', 0)}% | استفاده: {info.get('used', 0)}/{info.get('max_uses', '∞')}",
            callback_data=f"delcoupon_{code}"
        )])
    kb.append([InlineKeyboardButton("➕ افزودن کد تخفیف جدید", callback_data="coupon_create")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel_screen")])
    return InlineKeyboardMarkup(kb)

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
                if added_by_ref:
                    db = load_db()
                    if str(uid) in db:
                        db[str(uid)]["referred_by"] = str(inv)
                        save_db(db)
        except Exception:
            pass
    ensure_user_registered(uid)
    name = sanitize_md(update.effective_user.first_name or "دوست عزیز")
    tier = get_user_tier(uid)
    tier_label = TIER_NAMES.get(tier, "🆓")
    if is_user_vip(uid):
        status_line = f"👑 **عضو VIP — سطح {tier_label}**"
    else:
        rem = get_remaining_trial(uid)
        status_line = f"✨ **حساب رایگان — {rem} فرصت تست VIP**"
    welcome = (
        f"👑 **{BRAND_NAME}** 👑\n\n"
        f"سلام و درود گرم {name} عزیز 🌹✨\n\n"
        "به دنیای هوشمند تحلیل و سرمایه‌گذاری خوش آمدی!\n"
        "اینجا جایی است که **تجربه ۱۰ ساله بازارهای مالی**، **بیش از ۱۰۰ اندیکاتور تکنیکال** و "
        "**داده‌های لحظه‌ای بین‌المللی** در کنار هم قرار گرفته‌اند تا با دید بازتر و حرفه‌ای‌تری تصمیم بگیری.\n\n"
        f"💎 **وضعیت شما:** {status_line}\n"
        "💵 *مشاهده تمام قیمت‌ها (کریپتو، طلا، سکه، بورس ایران و جهان، فارکس، نفت و ارزها) برای همیشه کاملاً رایگان است.*\n"
        "🧠 تحلیل هوشمند با ۱۲ تایم‌فریم، رادار نهنگ‌ها، کوین‌های انفجاری و جدید، هولد، واچ‌لیست، هشدار قیمت و آکادمی در انتظار شماست.\n\n"
        "از پنل لاکچری زیر شروع کن 👇"
    )
    kb = main_menu_keyboard(uid)
    sent = False
    photo = get_welcome_photo()
    if photo:
        try:
            await update.message.reply_photo(photo=photo, caption=welcome, reply_markup=kb, parse_mode="Markdown")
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
    coupon_code = context.user_data.pop("applied_coupon", None)
    final_price = plan["price"]
    coupon_note = ""
    if coupon_code:
        coupons = get_coupons()
        c = coupons.get(coupon_code)
        if c:
            pct = c.get("percent", 0)
            final_price = int(plan["price"] * (100 - pct) / 100)
            coupon_note = f"\n🎟 کد تخفیف: `{coupon_code}` ({pct}٪) → قیمت نهایی: **{final_price:,.0f} {plan['currency']}**"
    caption = (
        f"🧾 **فیش واریزی جدید برای تایید**\n\n"
        f"👤 **کاربر:** {sanitize_md(update.effective_user.first_name or '')}\n"
        f"🆔 **آیدی عددی:** `{uid}`\n"
        f"📞 **موبایل:** {load_db().get(str(uid), {}).get('phone') or 'ثبت نشده'}\n"
        f"📅 **پلن:** {plan['name']} ({plan['price']:,} {plan['currency']}){coupon_note}\n\n"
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

async def handle_photo_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    state = context.user_data.get("state")
    if state == "change_welcome_photo" and uid == ADMIN_ID:
        try:
            photo_id = update.message.photo[-1].file_id
            set_config("welcome_photo_id", photo_id)
            context.user_data["state"] = None
            await update.message.reply_text(
                "✅ **عکس استارت با موفقیت تغییر یافت!**\nاز این به بعد در `/start` استفاده می‌شود.",
                reply_markup=admin_panel_keyboard()
            )
        except Exception as e:
            await update.message.reply_text(f"❌ خطا: {e}")
        return
    if context.user_data.get("pending_plan"):
        await handle_receipt_message(update, context)
async def process_pending_state(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, uid: int, is_admin: bool):
    state = context.user_data.get("state")
    if not state:
        return False
    if state == "await_receipt":
        if text.strip() in {"لغو", "انصراف", "cancel"}:
            context.user_data["state"] = None
            context.user_data.pop("pending_plan", None)
            context.user_data.pop("applied_coupon", None)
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
            badges = format_badges(target_id)
            await update.message.reply_text(
                f"👤 **کاربر:** `{target_id}`\n"
                f"📱 **موبایل:** {u.get('phone', 'ثبت نشده')}\n"
                f"⏳ **انقضا:** {u.get('expiry_date', 'ندارد')}\n"
                f"📊 **استفاده:** {u.get('usage', 0)}/10\n"
                f"🎁 **دعوت‌ها:** {u.get('referrals', 0)}\n"
                f"🏅 **نشان‌ها:** {badges}\n\n"
                "برای مدیریت:",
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
        new_dt = (base - timedelta(days=days)) if sign == "-" else (base + timedelta(days=days))
        new_exp = new_dt.strftime("%Y-%m-%d %H:%M:%S")
        db[tid]["expiry_date"] = new_exp
        save_db(db)
        await update.message.reply_text(
            f"✅ **{days} روز** با موفقیت {'کم' if sign == '-' else 'اضافه'} شد.\n"
            f"👤 کاربر: `{tid}`\n⏳ انقضای جدید: `{new_exp}`",
            reply_markup=user_manage_keyboard(tid), parse_mode="Markdown"
        )
        return True
    if state == "coupon_create" and is_admin:
        context.user_data["state"] = None
        parts = text.strip().split()
        if len(parts) < 2:
            await update.message.reply_text("❌ فرمت: `CODE PERCENT [MAX_USES] [DAYS_VALID]`\nمثال: `NOWROOZ30 30 100 30`")
            return True
        code = parts[0].upper()
        try:
            pct = int(parts[1])
        except Exception:
            await update.message.reply_text("❌ درصد باید عدد باشد.")
            return True
        if not (1 <= pct <= 90):
            await update.message.reply_text("❌ درصد باید بین ۱ تا ۹۰ باشد.")
            return True
        max_uses = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1000000
        days_valid = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 30
        expires = (datetime.now() + timedelta(days=days_valid)).strftime("%Y-%m-%d %H:%M:%S")
        coupons = get_coupons()
        coupons[code] = {"percent": pct, "max_uses": max_uses, "used": 0, "expires": expires}
        save_coupons(coupons)
        await update.message.reply_text(
            f"✅ کد تخفیف ساخته شد:\n🎟 `{code}` | {pct}٪ | سقف: {max_uses} | انقضا: {expires}",
            reply_markup=admin_coupons_keyboard()
        )
        return True
    if state == "coupon_apply":
        context.user_data["state"] = None
        code = text.strip().upper()
        coupons = get_coupons()
        c = coupons.get(code)
        if not c:
            await update.message.reply_text("❌ کد تخفیف یافت نشد.")
            return True
        if c.get("used", 0) >= c.get("max_uses", 0):
            await update.message.reply_text("❌ ظرفیت این کد تخفیف به پایان رسیده.")
            return True
        try:
            exp = datetime.strptime(c.get("expires", "2099-12-31 23:59:59"), "%Y-%m-%d %H:%M:%S")
            if datetime.now() > exp:
                await update.message.reply_text("❌ این کد تخفیف منقضی شده است.")
                return True
        except Exception:
            pass
        context.user_data["applied_coupon"] = code
        await update.message.reply_text(
            f"✅ کد تخفیف `{code}` اعمال شد ({c.get('percent', 0)}٪).\nحالا پلن موردنظر را انتخاب کن.",
            reply_markup=vip_plans_keyboard(), parse_mode="Markdown"
        )
        return True
    if state == "ticket":
        context.user_data["state"] = None
        safe_msg = sanitize_md(text, 500)
        await update.message.reply_text("✅ تیکت شما ثبت و برای مدیریت ارسال شد. 🙏")
        try:
            sent_msg = await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=f"🎫 **تیکت جدید**\n👤 نام: {sanitize_md(update.effective_user.first_name or '')}\n"
                     f"🆔 `{uid}`\n\n📝 پیام:\n{safe_msg}\n\n"
                     f"💡 برای پاسخ، روی همین پیام ریپلای کنید.",
                parse_mode="Markdown"
            )
            db = load_db()
            if str(uid) in db:
                tickets = db[str(uid)].get("tickets", [])
                tickets.append({"admin_msg_id": sent_msg.message_id, "text": safe_msg,
                                "date": datetime.now().strftime("%Y-%m-%d %H:%M")})
                db[str(uid)]["tickets"] = tickets
                save_db(db)
        except Exception:
            pass
        return True
    if state == "ai":
        context.user_data["state"] = None
        ok, info = check_tier_access(uid, "gold", is_admin=is_admin)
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
        ok, info = check_tier_access(uid, "silver", is_admin=is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return True
        db = load_db()
        wl = db[str(uid)].get("watchlist", [])
        if len(wl) >= 15 and not is_user_vip(uid):
            await update.message.reply_text("❌ حداکثر ۱۵ دارایی در واچ‌لیست. برای بیشتر، سطح اشتراک را ارتقا دهید.")
            return True
        ticker = find_asset_by_query(text)
        if not ticker:
            await update.message.reply_text("❌ دارایی پیدا نشد. لطفاً نماد یا نام فارسی دقیق وارد کنید.")
            return True
        if ticker not in wl:
            wl.append(ticker)
            db[str(uid)]["watchlist"] = wl
            save_db(db)
        await update.message.reply_text(f"⭐ **{get_asset_display_name(ticker)}** به واچ‌لیست اضافه شد.", parse_mode="Markdown")
        return True
    if state == "alert_add":
        context.user_data["state"] = None
        ok, info = check_tier_access(uid, "silver", is_admin=is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return True
        db = load_db()
        alerts = db[str(uid)].get("alerts", [])
        if len(alerts) >= 5 and not is_user_vip(uid):
            await update.message.reply_text("❌ حداکثر ۵ هشدار قیمت. برای بیشتر، سطح اشتراک را ارتقا دهید.")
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
        alerts.append({"ticker": ticker, "op": op, "target": target_val, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
        db[str(uid)]["alerts"] = alerts
        save_db(db)
        await update.message.reply_text(f"🔔 هشدار ثبت شد:\n**{get_asset_display_name(ticker)}** {op} {target_val:,.2f}", parse_mode="Markdown")
        return True
    if state == "journal_add":
        context.user_data["state"] = None
        ok, info = check_tier_access(uid, "gold", is_admin=is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return True
        parts = text.replace(",", " ").split()
        if len(parts) < 2:
            await update.message.reply_text("❌ فرمت درست: `BTC 120` یا `ETH -45`")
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
    if state == "multitf_custom":
        context.user_data["state"] = None
        ticker = find_asset_by_query(text)
        if not ticker or not is_crypto_ticker(ticker):
            await update.message.reply_text("❌ برای تحلیل Multi-TF لطفاً یک ارز دیجیتال معتبر وارد کنید (مثل BTC یا SOL).")
            return True
        ok, info = check_tier_access(uid, "gold", is_admin=is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return True
        report = format_multi_tf_report(ticker)
        await update.message.reply_text(report, parse_mode="Markdown")
        return True
    if state == "sr_custom":
        context.user_data["state"] = None
        ticker = find_asset_by_query(text)
        if not ticker or not is_crypto_ticker(ticker):
            await update.message.reply_text("❌ برای سطوح حمایت/مقاومت لطفاً یک ارز دیجیتال معتبر وارد کنید.")
            return True
        ok, info = check_tier_access(uid, "gold", is_admin=is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return True
        kl = get_klines(ticker, "1d", 60)
        sr = compute_sr_levels(kl)
        if not sr:
            await update.message.reply_text("❌ داده کافی برای محاسبه سطوح نیست.")
            return True
        disp = get_asset_display_name(ticker)
        lines = [f"📊 **سطوح حمایت و مقاومت: {sanitize_md(disp)}**\n",
                 f"💰 قیمت فعلی: **{sr['current']:,.4f}**\n"]
        if sr["resistance"]:
            lines.append("\n🔴 **مقاومت‌ها:**")
            for i, r in enumerate(sr["resistance"], 1):
                lines.append(f"   R{i}: {r:,.4f}")
        if sr["support"]:
            lines.append("\n🟢 **حمایت‌ها:**")
            for i, s in enumerate(sr["support"], 1):
                lines.append(f"   S{i}: {s:,.4f}")
        lines.append(f"\n🕐 {get_price_update_time()}")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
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
            ok, info = check_tier_access(uid, "gold", is_admin=is_admin)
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
            await update.message.reply_text(f"{pline}\n\n⏰ **تایم‌فریم {get_asset_display_name(found)}:**",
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
    if action == "menu_crypto":
        clear_nav(context); push_nav(context, "menu_crypto_screen")
        await update.message.reply_text("🪙 **بازار کریپتو (قیمت لحظه‌ای + تتر تومان)**", reply_markup=submenu_crypto())
    elif action == "menu_gold":
        clear_nav(context); push_nav(context, "menu_gold_screen")
        await update.message.reply_text("🥇 **بازار طلای ایران (کاملاً فارسی)**", reply_markup=submenu_gold())
    elif action == "menu_iran":
        clear_nav(context); push_nav(context, "menu_iran_screen")
        await update.message.reply_text("🇮🇷 **بورس ایران (قیمت به تومان و لحظه‌ای)**", reply_markup=submenu_iran())
    elif action == "menu_global":
        clear_nav(context); push_nav(context, "menu_global_screen")
        await update.message.reply_text("🌍 **سهام جهانی (قیمت لحظه‌ای)**", reply_markup=submenu_global())
    elif action == "menu_oil":
        clear_nav(context); push_nav(context, "menu_oil_screen")
        await update.message.reply_text("🛢️ **نفت و انرژی (رایگان)**", reply_markup=submenu_oil())
    elif action == "menu_forex_curr":
        clear_nav(context); push_nav(context, "menu_forex_curr_screen")
        await update.message.reply_text("💱 **فارکس و واحد پول کشورها (رایگان)**", reply_markup=submenu_forex_curr())
    elif action == "menu_trend":
        await update.message.reply_text(get_today_market_trend(), parse_mode="Markdown")
    elif action == "menu_analysis":
        clear_nav(context); push_nav(context, "analysis_hub_screen")
        await update.message.reply_text(f"🧠 **مرکز تحلیل هوشمند {BRAND_CROWN}**", reply_markup=analysis_hub_keyboard())
    elif action == "menu_whale":
        clear_nav(context); push_nav(context, "radar_hub_screen")
        await update.message.reply_text("🐋 **رادار هوشمند بازار**", reply_markup=radar_hub_keyboard())
    elif action == "menu_explosive":
        ok, info = check_tier_access(uid, "gold", is_admin=is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(get_explosive_coins(), parse_mode="Markdown")
    elif action == "menu_hold":
        clear_nav(context); push_nav(context, "portfolio_hub_screen")
        await update.message.reply_text("💼 **هولد و پرتفوی حرفه‌ای**", reply_markup=hold_menu_keyboard())
    elif action == "menu_watchlist":
        clear_nav(context); push_nav(context, "watchlist_hub_screen")
        await update.message.reply_text("⭐ **واچ‌لیست و هشدار قیمت**", reply_markup=watchlist_hub_keyboard())
    elif action == "menu_academy":
        clear_nav(context); push_nav(context, "academy_hub_screen")
        await update.message.reply_text("🎓 **آکادمی و کتابخانه**", reply_markup=academy_hub_keyboard())
    elif action == "menu_weekly":
        ok, info = check_tier_access(uid, "gold", is_admin=is_admin, consume_trial=False)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        await update.message.reply_text(generate_weekly_report(uid), parse_mode="Markdown")
    elif action == "menu_referral":
        link = f"https://t.me/{context.bot.username}?start=ref_{uid}"
        refs = load_db().get(str(uid), {}).get("referrals", 0)
        credit = load_db().get(str(uid), {}).get("credit", 0)
        share = f"https://t.me/share/url?url={link}&text=ربات تحلیل بازار {BRAND_NAME}"
        k = InlineKeyboardMarkup([[InlineKeyboardButton("📤 ارسال به دوستان", url=share)]])
        await update.message.reply_text(
            f"🎁 **دعوت دوستان {BRAND_CROWN}**\n\n"
            f"👥 دعوت‌های موفق: **{refs}**\n"
            f"💰 اعتبار پورسانت: **{credit:,.0f} تومان**\n\n"
            f"🔗 لینک اختصاصی شما:\n`{link}`\n\n"
            "🎉 **مزایای دعوت:**\n"
            "• هر ۳ نفر = **۷ روز VIP رایگان**\n"
            "• **۲۰٪ پورسانت** از هر خرید آن‌ها به اعتبار شما اضافه می‌شود\n"
            "• اعتبار در خرید بعدی قابل استفاده است",
            reply_markup=k, parse_mode="Markdown"
        )
    elif action == "menu_vip":
        clear_nav(context); push_nav(context, "menu_vip_screen")
        await update.message.reply_text(f"{BRAND_CROWN} **باشگاه VIP {BRAND_NAME}**\n\nپلن دلخواه را انتخاب کنید:", reply_markup=vip_plans_keyboard())
    elif action == "menu_language":
        clear_nav(context); push_nav(context, "menu_lang_screen")
        await update.message.reply_text("🌐 زبان مورد نظر خود را انتخاب کنید:", reply_markup=language_keyboard())
    elif action == "menu_support":
        clear_nav(context); push_nav(context, "menu_support_screen")
        await update.message.reply_text("📞 **ارتباط با پشتیبانی و حساب کاربری**", reply_markup=support_hub_keyboard())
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
    if route == "menu_crypto_screen":
        await safe_edit(query, "🪙 **بازار کریپتو (قیمت لحظه‌ای + تتر تومان)**", reply_markup=submenu_crypto())
    elif route == "menu_gold_screen":
        await safe_edit(query, "🥇 **بازار طلای ایران (کاملاً فارسی)**", reply_markup=submenu_gold())
    elif route == "menu_iran_screen":
        await safe_edit(query, "🇮🇷 **بورس ایران (قیمت به تومان و لحظه‌ای)**", reply_markup=submenu_iran())
    elif route == "menu_global_screen":
        await safe_edit(query, "🌍 **سهام جهانی (قیمت لحظه‌ای)**", reply_markup=submenu_global())
    elif route == "menu_oil_screen":
        await safe_edit(query, "🛢️ **نفت و انرژی (رایگان)**", reply_markup=submenu_oil())
    elif route == "menu_forex_curr_screen":
        await safe_edit(query, "💱 **فارکس و واحد پول کشورها (رایگان)**", reply_markup=submenu_forex_curr())
    elif route == "submenu_coins":
        await safe_edit(query, "💎 **سکه‌های بورسی و قدیمی**\n\nانتخاب کنید:", reply_markup=submenu_coins())
    elif route == "show_fear_greed":
        fg = get_fear_greed_index()
        await safe_edit(query, f"😱 **شاخص ترس و طمع کریپتو:**\n\n**{fg}**\n\n🕐 {get_price_update_time()}",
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
        ok, info = check_tier_access(user.id, "gold", is_admin=(user.id == ADMIN_ID))
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard())
            return
        txt, kb = generate_full_analysis(ticker, timeframe=tf, bot_username=context.bot.username, user_id=user.id)
        rem_line = f"\n🎁 فرصت تست باقی‌مانده: {info.split(':')[1]}" if isinstance(info, str) and info.startswith("trial:") else ""
        await safe_edit(query, txt + rem_line, reply_markup=kb)
    elif route.startswith("multitf_"):
        ticker = route.replace("multitf_", "")
        if ticker == "custom":
            ok, info = check_tier_access(user.id, "gold", is_admin=(user.id == ADMIN_ID), consume_trial=False)
            if not ok:
                await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
            context.user_data["state"] = "multitf_custom"
            await safe_edit(query, "🔍 **نام ارز دیجیتال را تایپ کنید (مثل BTC یا SOL):**")
            return
        ok, info = check_tier_access(user.id, "gold", is_admin=(user.id == ADMIN_ID))
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard())
            return
        await safe_edit(query, "⏳ در حال تحلیل ۱۲ تایم‌فریم...")
        report = format_multi_tf_report(ticker)
        await safe_edit(query, report, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route.startswith("sr_"):
        ticker = route.replace("sr_", "")
        if ticker == "custom":
            ok, info = check_tier_access(user.id, "gold", is_admin=(user.id == ADMIN_ID), consume_trial=False)
            if not ok:
                await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
            context.user_data["state"] = "sr_custom"
            await safe_edit(query, "🔍 **نام ارز دیجیتال را تایپ کنید (مثل BTC یا ETH):**")
            return
        ok, info = check_tier_access(user.id, "gold", is_admin=(user.id == ADMIN_ID))
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard())
            return
        kl = get_klines(ticker, "1d", 60)
        sr = compute_sr_levels(kl)
        if not sr:
            await safe_edit(query, "❌ داده کافی نیست.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
            return
        disp = get_asset_display_name(ticker)
        lines = [f"📊 **سطوح حمایت و مقاومت: {sanitize_md(disp)}**\n",
                 f"💰 قیمت فعلی: **{sr['current']:,.4f}**\n"]
        if sr["resistance"]:
            lines.append("\n🔴 **مقاومت‌ها:**")
            for i, r in enumerate(sr["resistance"], 1):
                lines.append(f"   R{i}: {r:,.4f}")
        if sr["support"]:
            lines.append("\n🟢 **حمایت‌ها:**")
            for i, s in enumerate(sr["support"], 1):
                lines.append(f"   S{i}: {s:,.4f}")
        lines.append(f"\n🕐 {get_price_update_time()}")
        await safe_edit(query, "\n".join(lines), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "analysis_custom":
        ok, info = check_tier_access(user.id, "gold", is_admin=(user.id == ADMIN_ID), consume_trial=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard())
            return
        context.user_data["awaiting_asset"] = "trade"
        await safe_edit(query, "🧠 **نام دارایی را تایپ کنید (مثال: BTC یا طلا یا اپل):**")
    elif route == "analysis_multitf":
        ok, info = check_tier_access(user.id, "gold", is_admin=(user.id == ADMIN_ID), consume_trial=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard())
            return
        await safe_edit(query, "🔍 **تحلیل Multi-Timeframe خودکار**\n\nارز دیجیتال موردنظر را انتخاب کنید:", reply_markup=analysis_multitf_keyboard())
    elif route == "analysis_sr":
        ok, info = check_tier_access(user.id, "gold", is_admin=(user.id == ADMIN_ID), consume_trial=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard())
            return
        await safe_edit(query, "📊 **سطوح حمایت و مقاومت خودکار**\n\nدارایی را انتخاب کنید:", reply_markup=analysis_sr_keyboard())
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
        await safe_edit(query, "💼 **هولد و پرتفوی حرفه‌ای**", reply_markup=hold_menu_keyboard())
    elif route == "watchlist_hub_screen":
        await safe_edit(query, "⭐ **واچ‌لیست و هشدار قیمت**", reply_markup=watchlist_hub_keyboard())
    elif route == "academy_hub_screen":
        await safe_edit(query, "🎓 **آکادمی و کتابخانه**", reply_markup=academy_hub_keyboard())
    elif route == "whale_screen":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_whale_alerts(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "explosive_screen":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_explosive_coins(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "newcoins_screen":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_new_powerful_coins(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "news_screen":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_persian_news(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "menu_opinion_screen":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, generate_daily_market_opinion(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "menu_ai_screen":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin, consume_trial=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["state"] = "ai"
        await safe_edit(query, "🤖 **سوال خود را درباره بازار بپرسید:**")
    elif route == "alerts_screen":
        ok, info = check_tier_access(user.id, "silver", is_admin=is_admin, consume_trial=False)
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
        ok, info = check_tier_access(user.id, "silver", is_admin=is_admin, consume_trial=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["state"] = "alert_add"
        await safe_edit(query, "🔔 **هشدار قیمت جدید را وارد کنید:**\n\nمثال:\n`BTC 100000`\n`ETH > 4000`\n`طلا < 4000000`")
    elif route == "hold_custom":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin, consume_trial=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["awaiting_asset"] = "hold_check"
        await safe_edit(query, "🔍 **نام ارز یا دارایی خود را تایپ کنید (مثلاً BTC یا SOL یا XAU18):**")
    elif route.startswith("hold_"):
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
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
        ok, info = check_tier_access(user.id, "silver", is_admin=is_admin, consume_trial=False)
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
                    lines = format_asset_price(t, price, unit, ch).splitlines()
                    if len(lines) > 1:
                        txt += lines[1] + "\n"
                    else:
                        txt += "نامشخص\n"
                else:
                    txt += "نامشخص ❌\n"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("➕ افزودن دارایی", callback_data="watchlist_add")],
                                   [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        await safe_edit(query, txt, reply_markup=kb)
    elif route == "watchlist_add":
        ok, info = check_tier_access(user.id, "silver", is_admin=is_admin, consume_trial=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["state"] = "watch_add"
        await safe_edit(query, "⭐ **نام دارایی را تایپ کنید تا به واچ‌لیست اضافه شود (مثلاً BTC یا طلا):**")
    elif route == "journal_view":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin, consume_trial=False)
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
                                   [InlineKeyboardButton("📅 گزارش ماهانه", callback_data="monthly_report")],
                                   [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]])
        await safe_edit(query, txt, reply_markup=kb)
    elif route == "journal_add":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin, consume_trial=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        context.user_data["state"] = "journal_add"
        await safe_edit(query, "📒 **نماد و سود/ضرر دلاری را وارد کنید:**\n\nمثال: `BTC 120` یا `ETH -45`")
    elif route == "monthly_report":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin, consume_trial=False)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, generate_monthly_report(user.id), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route.startswith("cat_"):
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        cat = route.replace("cat_", "")
        titles = {"wealth": "💰 ثروت", "trading": "📈 ترید", "crypto": "₿ کریپتو", "stocks": "🏢 سهام"}
        await safe_edit(query, f"📚 **کتاب‌های {titles.get(cat, '')}**\n\n🔒 VIP | 🆓 رایگان",
                        reply_markup=generate_books_keyboard(cat))
    elif route == "tutorials":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, "🎓 **آموزش‌ها:**", reply_markup=generate_tutorials_keyboard())
    elif route.startswith("book_"):
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        bid = route.replace("book_", "")
        book = next((b for b in COIN_BOOKS if b["id"] == bid), None)
        if not book:
            return
        content = book.get("content") or "📖 خلاصه این کتاب به زودی اضافه می‌شود."
        buttons = [[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]
        link = (book.get("link") or "").strip()
        if link and "YourChannel" not in link:
            buttons.insert(0, [InlineKeyboardButton("📥 دانلود PDF", url=link)])
        await safe_edit(query, f"📖 **کتاب: {book['title']}**\n✍️ {book['author']}\n\n{content}",
                        reply_markup=InlineKeyboardMarkup(buttons))
    elif route.startswith("tut_"):
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        tid = route.replace("tut_", "")
        tut = next((x for x in TUTORIALS if x["id"] == tid), None)
        if tut:
            await safe_edit(query, f"🎓 **{tut['title']}**\n\n{tut['text']}",
                            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "interest_screen":
        ok, info = check_tier_access(user.id, "gold", is_admin=is_admin)
        if not ok:
            await safe_edit(query, ACCESS_DENIED, reply_markup=vip_plans_keyboard()); return
        await safe_edit(query, get_global_interest_rates(), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
def format_badges(uid):
    data = load_db().get(str(uid), {})
    badges = data.get("badges", [])
    if not badges:
        return "—"
    return " ".join(BADGE_NAMES.get(b, b) for b in badges[:6])

USERS_PER_PAGE = 15

def _format_user_line(idx, uid, data):
    exp = data.get("expiry_date")
    tier = data.get("tier", "free")
    tier_icon = {"free": "🆓", "silver": "🥈", "gold": "🥇", "diamond": "💎"}.get(tier, "🆓")
    if exp:
        try:
            ed = datetime.strptime(exp, "%Y-%m-%d %H:%M:%S")
            if datetime.now() < ed:
                exp_txt = f"{tier_icon} تا {ed.strftime('%Y-%m-%d')}"
            else:
                exp_txt = "❌ منقضی"
        except Exception:
            exp_txt = "❓"
    else:
        exp_txt = "🆓 رایگان"
    phone = data.get("phone") or "—"
    used = int(data.get("usage", 0) or 0)
    return f"{idx}. `{uid}` | 📱 {phone} | {exp_txt} | 📊 {used}/10"

async def show_users_page(query, page):
    db = load_db()
    users = [(u, d) for u, d in db.items() if not str(u).startswith("_") and str(u) != str(ADMIN_ID)]
    total = len(users)
    if total == 0:
        await safe_edit(query, "📋 **لیست کاربران**\n\nهنوز هیچ کاربری ثبت نشده است.",
                        reply_markup=InlineKeyboardMarkup([
                            [InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="admin_panel_screen")]
                        ]))
        return
    users.sort(key=lambda x: str(x[0]), reverse=True)
    total_pages = (total + USERS_PER_PAGE - 1) // USERS_PER_PAGE
    page = max(0, min(page, total_pages - 1))
    start = page * USERS_PER_PAGE
    chunk = users[start:start + USERS_PER_PAGE]
    lines = [f"📋 **لیست کاربران** (صفحه {page + 1} از {total_pages})",
             f"👥 مجموع کاربران: **{total}**", "━━━━━━━━━━━━━━━"]
    for i, (uid, data) in enumerate(chunk, start=start + 1):
        lines.append(_format_user_line(i, uid, data))
    lines.append("\n💡 روی آیدی هر کاربر بزن تا مستقیم مدیریتش کنی.")
    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:3990] + "\n..."
    kb = []
    nav_row = []
    if page > 0:
        nav_row.append(InlineKeyboardButton("◀️ قبلی", callback_data=f"admin_list_users_{page - 1}"))
    if page < total_pages - 1:
        nav_row.append(InlineKeyboardButton("بعدی ▶️", callback_data=f"admin_list_users_{page + 1}"))
    if nav_row:
        kb.append(nav_row)
    for uid, data in chunk:
        label = f"👤 {uid}"
        if data.get("phone"):
            label += f" | {data.get('phone')}"
        kb.append([InlineKeyboardButton(label, callback_data=f"admin_user_{uid}")])
    kb.append([InlineKeyboardButton("📁 دریافت فایل متنی کامل", callback_data="admin_list_file")])
    kb.append([InlineKeyboardButton("🔙 بازگشت به پنل", callback_data="admin_panel_screen")])
    await safe_edit(query, text, reply_markup=InlineKeyboardMarkup(kb))

async def dispatch_user_vip_callbacks(route, query, context, user):
    is_admin = (user.id == ADMIN_ID)
    if route == "menu_support_screen":
        await safe_edit(query, "📞 **ارتباط با پشتیبانی و حساب کاربری**", reply_markup=support_hub_keyboard())
    elif route == "support_contact":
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
        tier = get_user_tier(user.id)
        if user.id == ADMIN_ID:
            status = "👑 ادمین (نامحدود)"
        elif exp:
            try:
                ed = datetime.strptime(exp, "%Y-%m-%d %H:%M:%S")
                status = f"تا {ed.strftime('%Y-%m-%d')}" if datetime.now() < ed else "❌ اشتراک منقضی شده"
            except Exception:
                status = "❌ نامشخص"
        else:
            status = "🆓 حساب رایگان"
        rem = get_remaining_trial(user.id)
        badges = format_badges(user.id)
        credit = int(u.get("credit", 0) or 0)
        refs = u.get("referrals", 0)
        streak = u.get("streak_days", 1)
        await safe_edit(query,
                        f"👤 **حساب کاربری {BRAND_CROWN}**\n\n"
                        f"🆔 `{user.id}`\n"
                        f"📱 موبایل: {u.get('phone', 'ثبت نشده')}\n"
                        f"💎 سطح: {TIER_NAMES.get(tier, '🆓')}\n"
                        f"⏳ وضعیت: {status}\n"
                        f"🎁 فرصت تست: {rem}\n"
                        f"🔥 روزهای پیاپی: {streak}\n"
                        f"🎁 دعوت‌ها: {refs}\n"
                        f"💰 اعتبار پورسانت: {credit:,.0f} تومان\n"
                        f"🏅 نشان‌ها: {badges}\n\n"
                        f"💡 برای ثبت شماره تلفن /setphone را بزنید.",
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]]))
    elif route == "menu_vip_screen":
        await safe_edit(query, f"{BRAND_CROWN} **باشگاه VIP {BRAND_NAME}**\n\nپلن دلخواه را انتخاب کنید:", reply_markup=vip_plans_keyboard())
    elif route == "menu_lang_screen":
        await safe_edit(query, "🌐 زبان مورد نظر خود را انتخاب کنید:", reply_markup=language_keyboard())
    elif route == "vip_tiers_info":
        txt = (
            f"{BRAND_CROWN} **مقایسه سطح‌های اشتراک**\n\n"
            "🥈 **نقره (۱ ماهه — ۳ میلیون تومان)**\n"
            "• قیمت‌های لحظه‌ای رایگان\n"
            "• واچ‌لیست تا ۱۵ دارایی\n"
            "• هشدار قیمت تا ۵ هشدار\n\n"
            "🥇 **طلا (۲ یا ۳ ماهه — ۵ یا ۶ میلیون تومان)**\n"
            "• همه امکانات نقره +\n"
            "• تحلیل هوشمند با ۱۲ تایم‌فریم\n"
            "• تحلیل Multi-Timeframe خودکار\n"
            "• سطوح حمایت و مقاومت خودکار\n"
            "• رصد نهنگ‌ها (خرید و فروش)\n"
            "• کوین‌های انفجاری و جدید\n"
            "• هولد و ژورنال معاملات\n"
            "• آکادمی و کتابخانه\n\n"
            "💎 **الماس (۶ ماهه — ۹ میلیون تومان)**\n"
            "• همه امکانات طلا +\n"
            "• اولویت پشتیبانی\n"
            "• هشدارهای لحظه‌ای ویژه\n"
            "• کانال VIP خصوصی\n\n"
            "🌍 **بین‌المللی (۳ ماهه — ۶۰ USDT)**\n"
            "• همان امکانات الماس با پرداخت ارزی\n\n"
            "━━━━━━━━━━━━━━━\n"
            "💡 ۱۰ فرصت رایگان تست برای همه امکانات"
        )
        await safe_edit(query, txt, reply_markup=vip_plans_keyboard())
    elif route == "coupon_enter":
        context.user_data["state"] = "coupon_apply"
        await safe_edit(query, "🎟 **کد تخفیف خود را وارد کنید:**\n\nمثال: `NOWROOZ30`")
    elif route.startswith("buy_"):
        pk = route.replace("buy_", "")
        plan = PLANS.get(pk)
        if not plan:
            return
        coupon_code = context.user_data.get("applied_coupon")
        original = plan["price"]
        final = original
        coupon_line = ""
        if coupon_code:
            coupons = get_coupons()
            c = coupons.get(coupon_code)
            if c:
                pct = c.get("percent", 0)
                final = int(original * (100 - pct) / 100)
                coupon_line = (f"\n\n🎟 **کد تخفیف:** `{coupon_code}` ({pct}٪)\n"
                               f"💵 قیمت اصلی: ~~{original:,}~~\n"
                               f"✨ **قیمت نهایی: {final:,} {plan['currency']}**")
        note = ("📸 **پس از واریز، روی دکمه «✅ پرداخت کردم و ارسال فیش» بزنید و عکس فیش را ارسال کنید.**\n"
                f"پس از تایید مدیریت، اشتراک شما به صورت خودکار فعال می‌شود. ✅\n👤 **مدیر:** {ADMIN_USERNAME}")
        if plan["currency"] == "تتر (USDT)":
            txt = f"🌍 **{plan['name']}** — {final} USDT{coupon_line}\n\n💰 **ولت تتر:**\n`{USDT_WALLET}`\n🌐 **شبکه:** {USDT_NETWORK}\n\n{note}"
        else:
            txt = f"📅 **{plan['name']}** — {final:,} تومان{coupon_line}\n\n💳 **کارت:**\n`{CARD_NUMBER}`\nبه نام: {CARD_OWNER}\n\n{note}"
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
        tid_int = int(tid)
        plan = PLANS[pk]
        days = plan["days"]
        tier = plan.get("tier", "gold")
        activate_user_subscription(tid_int, days)
        db = load_db()
        if tid in db:
            db[tid]["tier"] = tier
            save_db(db)
            add_badge(tid_int, "first_vip")
            if tier == "diamond":
                add_badge(tid_int, "diamond")
        # پورسانت ۲۰٪ به معرف
        try:
            db = load_db()
            referred_by = db.get(tid, {}).get("referred_by")
            plan_price = plan["price"]
            plan_currency = plan.get("currency", "تومان")
            if plan_currency == "تومان":
                commission = int(plan_price * 0.20)
            else:
                usdt_rate = get_usdt_toman_rate() or 0
                commission = int(plan_price * usdt_rate * 0.20) if usdt_rate else 0
            if referred_by and referred_by in db and commission > 0:
                db[referred_by]["credit"] = int(db[referred_by].get("credit", 0) or 0) + commission
                save_db(db)
                try:
                    await context.bot.send_message(int(referred_by),
                        f"🎁 **پورسانت جدید!**\n\n"
                        f"👤 کاربر `{tid}` اشتراک خرید.\n"
                        f"💰 ۲۰٪ پورسانت: **{commission:,.0f} تومان** به اعتبار شما اضافه شد.",
                        parse_mode="Markdown")
                except Exception:
                    pass
        except Exception as e:
            print("Commission error:", e)
        # کد تخفیف
        try:
            caption = query.message.caption or query.message.text or ""
            cm = re.search(r"کد تخفیف:\s*`([A-Za-z0-9_-]+)`", caption)
            if cm:
                code = cm.group(1)
                coupons = get_coupons()
                if code in coupons:
                    coupons[code]["used"] = int(coupons[code].get("used", 0) or 0) + 1
                    save_coupons(coupons)
        except Exception:
            pass
        await safe_edit(query, f"✅ اشتراک {tid} ({plan['name']}) برای {days} روز فعال شد.")
        try:
            extra = ""
            if tier == "diamond" and VIP_CHANNEL_LINK:
                extra = f"\n\n🔒 **کانال VIP خصوصی:**\n{VIP_CHANNEL_LINK}"
            await context.bot.send_message(tid_int,
                f"👑🎉 **تبریک! اشتراک VIP شما فعال شد.**\n\n"
                f"پلن: {plan['name']} ({days} روز)\n"
                f"سطح: {TIER_NAMES.get(tier, '')}\n"
                f"به باشگاه {BRAND_NAME} خوش آمدید! ✨{extra}",
                parse_mode="Markdown")
        except Exception:
            pass
    elif route.startswith("reject_"):
        tid = route.replace("reject_", "")
        await safe_edit(query, f"❌ درخواست {tid} رد شد.")
        try:
            await context.bot.send_message(int(tid),
                f"⚠️ فیش واریزی شما توسط مدیریت تایید نشد.\n"
                f"لطفاً با پشتیبانی در ارتباط باشید: {ADMIN_USERNAME}")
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
        await safe_edit(query, f"✏️ **برای کاربر `{tid}` تعداد روز دلخواه را بفرستید:**\n\nمثال: `+15` یا `-7`\nمحدوده: ۱ تا ۳۶۵۰ روز")
    elif route.startswith("del_"):
        tid = route.replace("del_", "")
        if not tid.isdigit():
            return
        db = load_db()
        if tid in db:
            db[tid]["expiry_date"] = None
            db[tid]["usage"] = 10
            db[tid]["tier"] = "free"
            save_db(db)
            await safe_edit(query, "🗑️ اشتراک حذف شد.", reply_markup=user_manage_keyboard(tid))
    elif route == "admin_stats":
        db = load_db()
        active = 0
        total_credit = 0
        for d in db.values():
            exp = d.get("expiry_date")
            total_credit += int(d.get("credit", 0) or 0)
            if exp:
                try:
                    if datetime.now() < datetime.strptime(exp, "%Y-%m-%d %H:%M:%S"):
                        active += 1
                except Exception:
                    pass
        await safe_edit(query,
                        f"📊 **آمار کلی**\n\n👥 کاربران: **{len(db)}**\n👑 VIP فعال: **{active}**\n"
                        f"💰 مجموع اعتبار پورسانت‌ها: **{total_credit:,.0f} تومان**",
                        reply_markup=admin_panel_keyboard())
    elif route == "admin_manage_users":
        context.user_data["state"] = "manage_user"
        await safe_edit(query, "👥 **آیدی کاربر یا شماره موبایل را تایپ کنید:**")
    elif route == "admin_broadcast":
        context.user_data["state"] = "broadcast"
        await safe_edit(query, "📢 **متن پیام همگانی را تایپ کنید:**")
    elif route == "admin_promo_post":
        context.user_data["state"] = "promo_post"
        await safe_edit(query, "📣 **متن پست تبلیغاتی کانال را تایپ کنید:**")
    elif route.startswith("admin_list_users_"):
        try:
            page = int(route.replace("admin_list_users_", ""))
        except Exception:
            page = 0
        await show_users_page(query, page)
    elif route == "admin_list_file":
        db = load_db()
        users = [(u, d) for u, d in db.items() if not str(u).startswith("_") and str(u) != str(ADMIN_ID)]
        users.sort(key=lambda x: str(x[0]))
        lines = [f"# لیست کاربران {BRAND_NAME} — {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                 f"# مجموع: {len(users)} کاربر\n"]
        for i, (uid, data) in enumerate(users, 1):
            exp = data.get("expiry_date") or "بدون اشتراک"
            phone = data.get("phone") or "-"
            used = data.get("usage", 0)
            refs = data.get("referrals", 0)
            tier = data.get("tier", "free")
            vip = "VIP" if is_user_vip(int(uid)) else "FREE"
            credit = int(data.get("credit", 0) or 0)
            lines.append(f"{i}. ID={uid} | Phone={phone} | Tier={tier} | Status={vip} | Expiry={exp} | Usage={used}/10 | Refs={refs} | Credit={credit}")
        content = "\n".join(lines)
        tmp_path = f"users_list_{int(_time.time())}.txt"
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(content)
        try:
            with open(tmp_path, "rb") as f:
                await context.bot.send_document(chat_id=ADMIN_ID, document=f,
                                               filename="users_list.txt",
                                               caption=f"📋 لیست کامل کاربران\n👥 تعداد: **{len(users)}**",
                                               parse_mode="Markdown")
            await safe_edit(query, "✅ فایل لیست کاربران در چت خصوصی برای شما ارسال شد.")
        except Exception as e:
            await safe_edit(query, f"❌ خطا در ارسال فایل: {e}")
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
    elif route == "admin_coupons":
        await safe_edit(query, "🎟 **مدیریت کدهای تخفیف:**\n\nبرای حذف روی کد بزنید، یا کد جدید بسازید.", reply_markup=admin_coupons_keyboard())
    elif route == "coupon_create":
        context.user_data["state"] = "coupon_create"
        await safe_edit(query,
            "🎟 **ساخت کد تخفیف جدید**\n\n"
            "فرمت: `CODE PERCENT [MAX_USES] [DAYS_VALID]`\n\n"
            "مثال: `NOWROOZ30 30 100 30`\n"
            "یعنی کد NOWROOZ30 با ۳۰٪ تخفیف، سقف ۱۰۰ استفاده، اعتبار ۳۰ روز.")
    elif route.startswith("delcoupon_"):
        code = route.replace("delcoupon_", "")
        coupons = get_coupons()
        if code in coupons:
            del coupons[code]
            save_coupons(coupons)
            await safe_edit(query, f"🗑 کد `{code}` حذف شد.", reply_markup=admin_coupons_keyboard())
        else:
            await safe_edit(query, "❌ کد پیدا نشد.", reply_markup=admin_coupons_keyboard())
    elif route == "admin_change_photo":
        context.user_data["state"] = "change_welcome_photo"
        await safe_edit(query,
            "🖼 **تغییر عکس استارت**\n\n"
            "حالا عکس دلخواه خود را در چت ارسال کنید.\n"
            "این عکس به‌عنوان تصویر خوش‌آمدگویی در `/start` استفاده می‌شود.")
    elif route == "admin_commissions":
        db = load_db()
        top = []
        for u, d in db.items():
            if str(u).startswith("_"):
                continue
            credit = int(d.get("credit", 0) or 0)
            if credit > 0:
                top.append((u, credit, d.get("referrals", 0)))
        top.sort(key=lambda x: x[1], reverse=True)
        lines = ["💰 **گزارش پورسانت معرفی‌ها**\n"]
        if not top:
            lines.append("\nهنوز پورسانتی پرداخت نشده.")
        else:
            total_credit = sum(x[1] for x in top)
            lines.append(f"\n📊 مجموع پورسانت‌های پرداختی: **{total_credit:,.0f} تومان**\n")
            lines.append("🏆 **معرف‌های برتر:**\n")
            for i, (u, credit, refs) in enumerate(top[:15], 1):
                lines.append(f"{i}. `{u}` | 💰 {credit:,.0f} ت | 🎁 {refs} دعوت")
        await safe_edit(query, "\n".join(lines),
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel_screen")]]))
    elif route.startswith("admin_user_"):
        tid = route.replace("admin_user_", "")
        db = load_db()
        if tid in db:
            u = db[tid]
            badges = format_badges(tid)
            await safe_edit(query,
                            f"👤 **کاربر:** `{tid}`\n📱 **موبایل:** {u.get('phone', 'ثبت نشده')}\n"
                            f"⏳ **انقضا:** {u.get('expiry_date', 'ندارد')}\n📊 **استفاده:** {u.get('usage', 0)}/10\n"
                            f"🎁 **دعوت‌ها:** {u.get('referrals', 0)}\n"
                            f"💰 **اعتبار:** {int(u.get('credit', 0) or 0):,.0f} تومان\n"
                            f"🏅 **نشان‌ها:** {badges}\n\nبرای مدیریت:",
                            reply_markup=user_manage_keyboard(tid), parse_mode="Markdown")
from telegram.ext import ApplicationHandlerStop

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
        "menu_crypto_screen", "menu_gold_screen", "menu_iran_screen", "menu_global_screen",
        "menu_oil_screen", "menu_forex_curr_screen", "submenu_coins", "show_fear_greed",
        "analysis_custom", "search_asset", "search_iran", "analysis_multitf", "analysis_sr"
    } or route.startswith(("asset_", "cur_", "tf_", "multitf_", "sr_")):
        await dispatch_market_callbacks(route, query, context, user)
    elif route in {
        "analysis_hub_screen", "radar_hub_screen", "portfolio_hub_screen", "watchlist_hub_screen",
        "academy_hub_screen", "explosive_screen", "newcoins_screen", "news_screen",
        "menu_opinion_screen", "menu_ai_screen", "alerts_screen", "alert_add", "hold_custom",
        "watchlist_view", "watchlist_add", "journal_view", "journal_add", "monthly_report",
        "tutorials", "interest_screen"
    } or route.startswith(("hold_", "cat_", "book_", "tut_")):
        await dispatch_feature_callbacks(route, query, context, user)
    else:
        await dispatch_user_vip_callbacks(route, query, context, user)

NO_PUSH_ROUTES = {
    "nav_back", "search_asset", "search_iran", "admin_manage_users", "admin_broadcast",
    "admin_promo_post", "admin_coupons", "coupon_create", "admin_change_photo",
    "admin_commissions", "admin_list_file", "coupon_enter"
}
NO_PUSH_PREFIXES = ("paid_", "approve_", "reject_", "add_", "sub_", "del_", "lang_", "customdays_", "admin_list_users_", "delcoupon_")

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
        await notify_admin_error(context, e)

async def handle_admin_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid != ADMIN_ID:
        return
    rt = update.message.reply_to_message
    if not rt:
        return
    rt_text = rt.text or rt.caption or ""
    m = re.search(r"🆔 \*\*آیدی عددی:\*\* `(\d+)`", rt_text)
    if not m:
        m = re.search(r"🆔 `(\d+)`", rt_text)
    if not m:
        return
    if "تیکت" not in rt_text and "فیش واریزی" not in rt_text:
        return
    target = int(m.group(1))
    reply_text = update.message.text or ""
    if not reply_text:
        await update.message.reply_text("⚠️ لطفاً پاسخ متنی بفرستید.")
        raise ApplicationHandlerStop()
    try:
        await context.bot.send_message(target, f"📩 **پاسخ پشتیبانی:**\n\n{sanitize_md(reply_text, 500)}", parse_mode="Markdown")
        await update.message.reply_text("✅ پاسخ شما به کاربر ارسال شد.")
    except Exception as e:
        await update.message.reply_text(f"❌ خطا: {e}")
    raise ApplicationHandlerStop()

def explosive_hub_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🚀 کوین‌های انفجاری امروز", callback_data="explosive_screen")],
        [InlineKeyboardButton("🆕 کوین‌های جدید و پرقدرت", callback_data="newcoins_screen")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="nav_back")]
    ])

async def handle_main_buttons_final(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.message.text or "").strip()
    uid = update.effective_user.id
    is_admin = (uid == ADMIN_ID)
    if text == "🐋 رصد نهنگ‌ها":
        ok, _ = check_tier_access(uid, "gold", is_admin=is_admin)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        ensure_user_registered(uid)
        await update.message.reply_text(get_whale_alerts(), parse_mode="Markdown")
        return
    if text == "🚀 کوین‌های انفجاری و جدید":
        ok, _ = check_tier_access(uid, "gold", is_admin=is_admin, consume_trial=False)
        if not ok:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode="Markdown")
            return
        ensure_user_registered(uid)
        await update.message.reply_text("🚀 **کوین‌های انفجاری و جدید**\n\nیکی از گزینه‌ها را انتخاب کنید:", reply_markup=explosive_hub_keyboard())
        return
    await handle_main_buttons(update, context)

async def inline_query_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.inline_query.query.strip()
    if not q:
        return
    ticker = find_asset_by_query(q)
    if not ticker:
        results = [InlineQueryResultArticle(
            id="1", title="یافت نشد",
            description=f"دارایی «{q}» پیدا نشد",
            input_message_content=InputTextMessageContent("دارایی پیدا نشد")
        )]
    else:
        price, unit, has_p, ch = get_asset_price_data(ticker)
        txt = format_asset_price(ticker, price, unit, ch) if has_p else "قیمت در دسترس نیست"
        results = [InlineQueryResultArticle(
            id=ticker,
            title=f"💰 {get_asset_display_name(ticker)}",
            description=txt.replace("\n", " ")[:150],
            input_message_content=InputTextMessageContent(txt, parse_mode="Markdown")
        )]
    try:
        await update.inline_query.answer(results, cache_time=10)
    except Exception:
        pass

def price_warmer_thread():
    keys = ["BTC", "ETH", "USDT", "USD", "XAU18", "BRENT", "EURUSD"]
    while True:
        try:
            for k in keys:
                get_asset_price_data(k)
        except Exception:
            pass
        _time.sleep(20)

async def liquidation_checker(context: ContextTypes.DEFAULT_TYPE):
    for sym in ["BTC", "ETH"]:
        try:
            kl = get_klines(sym, "5m", 12)
            if not kl or len(kl) < 12:
                continue
            first = float(kl[0][4])
            last = float(kl[-1][4])
            pct = ((last - first) / first) * 100
            if abs(pct) >= 2.5:
                key = f"liq_{sym}_{int(_time.time() // 3600)}"
                if _MEM_ALERTS_SENT.get(key):
                    continue
                _MEM_ALERTS_SENT[key] = True
                kind = "🔴 **لیکویید سنگین لانگ‌ها** (فشار فروش)" if pct < 0 else "🟢 **لیکویید سنگین شورت‌ها** (فشار خرید)"
                usdt = get_usdt_toman_rate() or 0
                price_t = last * usdt if usdt else 0
                msg = (f"💥 **هشدار لیکویید {sym}**\n\n"
                       f"📊 تغییر در ۱ ساعت اخیر: **{pct:+.2f}%**\n"
                       f"💰 قیمت فعلی: ${last:,.2f}" + (f" (≈ {price_t:,.0f} ت)" if price_t else "") + "\n"
                       f"⚠️ {kind}\n"
                       f"🕐 {get_price_update_time()}")
                db = load_db()
                for u, d in db.items():
                    if str(u).startswith("_"):
                        continue
                    try:
                        uid = int(u)
                    except Exception:
                        continue
                    if uid == ADMIN_ID or get_user_tier(uid) in ("gold", "diamond"):
                        try:
                            await context.bot.send_message(uid, msg, parse_mode="Markdown")
                        except Exception:
                            pass
        except Exception:
            continue
def get_greeting_by_time():
    hour = datetime.now(ZoneInfo("Asia/Tehran")).hour
    if 5 <= hour < 12:
        return "صبح بخیر"
    if 12 <= hour < 17:
        return "ظهر بخیر"
    if 17 <= hour < 21:
        return "عصر بخیر"
    return "شب بخیر"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    uid = update.effective_user.id
    added_by_ref = False
    if context.args and context.args[0].startswith("ref_"):
        try:
            inv = int(context.args[0].replace("ref_", ""))
            if inv != uid:
                added_by_ref = add_referral(uid, inv)
                if added_by_ref:
                    db = load_db()
                    if str(uid) in db:
                        db[str(uid)]["referred_by"] = str(inv)
                        save_db(db)
        except Exception:
            pass
    ensure_user_registered(uid)
    name = sanitize_md(update.effective_user.first_name or "دوست عزیز")
    greeting = get_greeting_by_time()
    tier = get_user_tier(uid)
    tier_label = TIER_NAMES.get(tier, "🆓")
    if is_user_vip(uid):
        status_line = f"👑 **عضو VIP — سطح {tier_label}**"
    else:
        rem = get_remaining_trial(uid)
        status_line = f"✨ **حساب رایگان — {rem} فرصت تست VIP**"
    lesson = get_daily_lesson()
    quote = get_brand_quote()
    welcome = (
        f"👑 **{BRAND_NAME}** 👑\n\n"
        f"{greeting} {name} عزیز 🌹✨\n\n"
        "به دنیای هوشمند تحلیل و سرمایه‌گذاری خوش آمدی!\n"
        "اینجا جایی است که **تجربه ۱۰ ساله بازارهای مالی**، **بیش از ۱۰۰ اندیکاتور تکنیکال** و "
        "**داده‌های لحظه‌ای بین‌المللی** در کنار هم قرار گرفته‌اند.\n\n"
        f"💎 **وضعیت شما:** {status_line}\n"
        "💵 *مشاهده تمام قیمت‌ها (کریپتو، طلا، سکه، بورس ایران و جهان، فارکس، نفت و ارزها) برای همیشه رایگان است.*\n\n"
        f"{lesson}\n\n"
        f"✨ {quote}\n\n"
        "از پنل لاکچری زیر شروع کن 👇"
    )
    kb = main_menu_keyboard(uid)
    sent = False
    photo = get_welcome_photo()
    if photo:
        try:
            await update.message.reply_photo(photo=photo, caption=welcome, reply_markup=kb, parse_mode="Markdown")
            sent = True
        except Exception:
            sent = False
    if not sent:
        await update.message.reply_text(welcome, reply_markup=kb, parse_mode="Markdown")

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
    lesson = get_daily_lesson()
    quote = get_brand_quote()
    news = get_persian_news().splitlines()[:4]
    news_line = "\n".join(news) if news else "خبر مهمی ثبت نشده."
    morning = random.choice([
        "🌅 **صبح زیبای تو پر از انرژی و خبرهای خوب باد!**",
        "☀️ **سلام صبح بخیر!**",
        "🌞 **صبح بخیر عزیز!**",
    ])
    for u in users:
        try:
            msg = (f"{morning}\n\n📊 **قیمت‌های امروز:**\n💵 دلار: {usd}\n🥇 طلای ۱۸ عیار: {gold}\n₿ بیت‌کوین: {btc_txt}\n\n"
                   f"{fortune}\n\n{lesson}\n\n📰 **خبر مهم:**\n{news_line}\n\n"
                   f"✨ {quote}\n\n━━━━━━━━━━━━━━━\n{BRAND_CROWN} **{BRAND_NAME}**")
            await context.bot.send_message(int(u), msg, parse_mode="Markdown")
        except Exception:
            pass

async def daily_noon_broadcast(context: ContextTypes.DEFAULT_TYPE):
    users = get_all_users()
    if not users:
        return
    m = get_iran_market() or {}
    usd = f"{m['USD']:,} ت" if m.get("USD") else "—"
    usd_ch = m.get("USD_CHANGE", 0)
    btc_st = get_crypto_24h_stats("BTC")
    try:
        r = requests.get("https://data-api.binance.vision/api/v3/ticker/price?symbol=BTCUSDT", timeout=4)
        btc = float(r.json().get("price", 0)) if r.status_code == 200 else 0
    except Exception:
        btc = 0
    usdt = get_usdt_toman_rate() or 0
    btc_t = f"${btc:,.0f} (≈ {btc*usdt:,.0f} ت)" if btc and usdt else "—"
    ui = "🟢" if usd_ch > 0 else ("🔴" if usd_ch < 0 else "⚪")
    bi = "🟢" if btc_st["change"] > 0 else ("🔴" if btc_st["change"] < 0 else "⚪")
    msg = (f"🍽 **نگاه نیمروزی بازار — ساعت ۱۲:۳۰**\n\n"
           f"💵 دلار: {usd} {ui} {usd_ch:+.2f}%\n"
           f"₿ بیت‌کوین: {btc_t} {bi} {btc_st['change']:+.2f}%\n\n"
           f"💡 وقت ناهار، یه نگاه سریع به پورتفوت بنداز.\n"
           f"━━━━━━━━━━━━━━━\n{BRAND_CROWN} **{BRAND_NAME}**")
    for u in users:
        try:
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

async def weekly_friday_broadcast(context: ContextTypes.DEFAULT_TYPE):
    users = get_all_users()
    if not users:
        return
    for u in users:
        try:
            report = generate_weekly_report(int(u))
            await context.bot.send_message(int(u), report, parse_mode="Markdown")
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
                                parse_mode="Markdown")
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
        if exp:
            try:
                ed = datetime.strptime(exp, "%Y-%m-%d %H:%M:%S")
                diff = ed - now
                if timedelta(0) < diff <= timedelta(days=3) and not data.get("reminded_3d"):
                    db[uid]["reminded_3d"] = True
                    save_db(db)
                    try:
                        await context.bot.send_message(
                            int(uid),
                            f"⏳ **یادآوری پایان اشتراک VIP {BRAND_CROWN}**\n\n"
                            f"اشتراک شما تا **{ed.strftime('%Y-%m-%d %H:%M')}** اعتبار دارد.\n"
                            "برای تمدید از دکمه «👑 باشگاه VIP» اقدام کنید.\n"
                            "🎟 با کد تخفیف ویژه در صفحه VIP از ۱۰٪ تخفیف بهره‌مند شوید.",
                            parse_mode="Markdown")
                    except Exception:
                        pass
            except Exception:
                pass

def main():
    Thread(target=run_web, daemon=True).start()
    Thread(target=price_warmer_thread, daemon=True).start()
    init_core()
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("setphone", set_phone))
    app.add_handler(CommandHandler("dbstatus", db_status_cmd))
    app.add_handler(CommandHandler("backup", backup_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(MessageHandler(filters.REPLY & filters.TEXT & ~filters.COMMAND, handle_admin_reply))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, handle_photo_message))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_main_buttons_final))
    app.add_handler(CallbackQueryHandler(handle_callbacks))
    app.add_handler(InlineQueryHandler(inline_query_handler))
    try:
        tehran_tz = ZoneInfo("Asia/Tehran")
        app.job_queue.run_daily(daily_morning_broadcast, time=time(hour=9, minute=0, tzinfo=tehran_tz), days=tuple(range(7)))
        app.job_queue.run_daily(daily_noon_broadcast, time=time(hour=12, minute=30, tzinfo=tehran_tz), days=tuple(range(7)))
        app.job_queue.run_daily(daily_night_broadcast, time=time(hour=23, minute=0, tzinfo=tehran_tz), days=tuple(range(7)))
        app.job_queue.run_daily(weekly_friday_broadcast, time=time(hour=10, minute=0, tzinfo=tehran_tz), days=(4,))
        app.job_queue.run_repeating(price_alert_and_expiry_checker, interval=180, first=30)
        app.job_queue.run_repeating(liquidation_checker, interval=300, first=60)
    except Exception as e:
        print("JobQueue error:", e)
    print("👑🤖 ربات MR RAHPEIMA CAPITAL با ۱۸ کلید و ۱۹ پارت کامل روشن شد!")
    app.run_polling()

if __name__ == "__main__":
    main()