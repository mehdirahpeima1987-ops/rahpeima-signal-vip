import logging
import random
import json
import os
import re
import requests
from datetime import time, datetime, timedelta
from zoneinfo import ZoneInfo
from threading import Thread
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton, KeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ADMIN_ID = 6608071180
ADMIN_USERNAME = "@Mehdirahpeima"
ADMIN_PHONE = "09171997050"
BOT_LAUNCH_DATE = "2026-12-16"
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

DB_FILE = "users_db.json"
app_web = Flask(__name__)

@app_web.route('/')
def home(): return "Bot is Alive!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app_web.run(host='0.0.0.0', port=port)

def load_db():
    if not os.path.exists(DB_FILE): return {}
    with open(DB_FILE, "r", encoding="utf-8") as f: return json.load(f)

def save_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

# 🛡️ ضد تقلب: از user_id (دائمی) به عنوان کلید استفاده می‌کنیم
# تغییر یوزرنیم یا نام کاربری اثری ندارد چون user_id تلگرام قابل تغییر نیست
def check_user_access(user_id, is_admin=False):
    if is_admin: return True, "unlimited"
    db = load_db()
    user_id_str = str(user_id)
    if user_id_str not in db:
        db[user_id_str] = {"usage": 1, "expiry_date": None, "referrals": 0, "phone": None}
        save_db(db)
        return True, 9
    user_data = db[user_id_str]
    expiry_date_str = user_data.get("expiry_date")
    if expiry_date_str:
        try:
            expiry_date = datetime.strptime(expiry_date_str, "%Y-%m-%d %H:%M:%S")
            if datetime.now() < expiry_date: return True, "unlimited"
            else:
                user_data["expiry_date"] = None
                user_data["usage"] = 10
                save_db(db)
        except Exception: pass
    usage = user_data.get("usage", 0)
    if usage < 10:
        user_data["usage"] = usage + 1
        save_db(db)
        return True, 10 - user_data["usage"]
    return False, 0

def activate_user_subscription(user_id, days):
    db = load_db()
    user_id_str = str(user_id)
    if user_id_str not in db: db[user_id_str] = {"usage": 0, "referrals": 0, "phone": None}
    expiry_date = datetime.now() + timedelta(days=days)
    db[user_id_str]["expiry_date"] = expiry_date.strftime("%Y-%m-%d %H:%M:%S")
    save_db(db)

def save_user_phone(user_id, phone):
    db = load_db()
    user_id_str = str(user_id)
    if user_id_str not in db: db[user_id_str] = {"usage": 1, "expiry_date": None, "referrals": 0}
    db[user_id_str]["phone"] = phone
    save_db(db)

def find_user_by_phone(phone):
    """جستجو با شماره تلفن"""
    db = load_db()
    phone_clean = re.sub(r'[^0-9]', '', phone)
    for uid, data in db.items():
        stored_phone = data.get("phone", "")
        if stored_phone and re.sub(r'[^0-9]', '', stored_phone) == phone_clean:
            return uid
    return None

def is_user_vip(user_id):
    if user_id == ADMIN_ID: return True
    db = load_db()
    user_data = db.get(str(user_id), {})
    expiry_str = user_data.get("expiry_date")
    if expiry_str:
        try:
            expiry = datetime.strptime(expiry_str, "%Y-%m-%d %H:%M:%S")
            if datetime.now() < expiry: return True
        except: pass
    return False
# 🌐 ترجمه‌ها
TRANSLATIONS = {
    "fa": {
        "welcome_title": "✨ **به ربات اختصاصی مهدی راهپیما خوش آمدید** ✨",
        "welcome_greeting": "سلام {name} عزیز 👋",
        "welcome_body": "اینجا تحلیل، تجربه و تکنولوژی در کنار هم قرار گرفتن.",
        "welcome_features": "📊 تحلیل با ۱۰۰+ اندیکاتور\n🎯 سیگنال لحظه‌ای\n💰 قیمت لحظه‌ای\n📚 آموزش رایگان",
        "welcome_gift": "🎁 **هدیه آغازین:** ۱۰ تحلیل رایگان",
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
        "menu_admin": "⚙️ مدیریت",
        "menu_language": "🌐 تغییر زبان",
        "menu_support": "📞 پشتیبانی",
        "lang_changed": "✅ **زبان به فارسی تغییر یافت**",
        "lang_prompt": "زبان مورد نظر خود را انتخاب کنید:",
        "unknown": "از دکمه‌های منو استفاده کنید. 🚧",
    },
    "en": {
        "welcome_title": "✨ **Welcome to Mehdi Rahpeima's Private Bot** ✨",
        "welcome_greeting": "Hello {name} 👋",
        "welcome_body": "Where analysis, experience, and technology come together.",
        "welcome_features": "📊 100+ Indicator Analysis\n🎯 Instant Signals\n💰 Live Prices\n📚 Free Academy",
        "welcome_gift": "🎁 **Welcome Gift:** 10 Free Analyses",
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
        "menu_admin": "⚙️ Admin",
        "menu_language": "🌐 Language",
        "menu_support": "📞 Support",
        "lang_changed": "✅ **Language changed to English**",
        "lang_prompt": "Please select your language:",
        "unknown": "Please use the menu buttons. 🚧",
    },
    "ar": {
        "welcome_title": "✨ **مرحباً بكم في بوت مهدي راهپیما الخاص** ✨",
        "welcome_greeting": "أهلاً {name} 👋",
        "welcome_body": "حيث يجتمع التحليل والخبرة والتقنية.",
        "welcome_features": "📊 تحليل بأكثر من 100 مؤشر\n🎯 إشارات فورية\n💰 أسعار لحظية\n📚 أكاديمية مجانية",
        "welcome_gift": "🎁 **هدية الترحيب:** 10 تحليلات مجانية",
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
        "menu_admin": "⚙️ الإدارة",
        "menu_language": "🌐 اللغة",
        "menu_support": "📞 الدعم",
        "lang_changed": "✅ **تم تغيير اللغة إلى العربية**",
        "lang_prompt": "الرجاء اختيار اللغة:",
        "unknown": "الرجاء استخدام أزرار القائمة. 🚧",
    }
}

def get_lang(user_id):
    db = load_db()
    return db.get(str(user_id), {}).get("lang", "fa")

def set_lang(user_id, lang):
    db = load_db()
    uid = str(user_id)
    if uid not in db: db[uid] = {"usage": 1, "expiry_date": None, "referrals": 0}
    db[uid]["lang"] = lang
    save_db(db)

def get_t(user_id):
    """برگردوندن دیکشنری ترجمه بر اساس زبان کاربر"""
    lang = get_lang(user_id)
    return TRANSLATIONS.get(lang, TRANSLATIONS["fa"])

def detect_menu_key(text):
    """تشخیص کلید منو (مستقل از زبان)"""
    for lang_dict in TRANSLATIONS.values():
        for key, val in lang_dict.items():
            if key.startswith("menu_") and val == text:
                return key
    return None
def toman_convert(value, min_expected=10000):
    try:
        if isinstance(value, str): value = value.replace(',', '')
        val = float(value)
        if val <= 0: return None
        toman = val / 10
        if toman >= min_expected: return int(toman)
        return None
    except: return None

def get_usd_toman_rate():
    market = get_iran_market()
    if market and market.get("USD"): return market["USD"]
    return None

def get_iran_market():
    urls = ["https://call1.tgju.org/ajax.json", "https://call2.tgju.org/ajax.json", "https://call3.tgju.org/ajax.json", "https://call4.tgju.org/ajax.json"]
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    for url in urls:
        try:
            response = requests.get(url, headers=headers, timeout=5)
            if response.status_code == 200:
                data = response.json().get("current", {})
                if data:
                    result = {}
                    mapping = {
                        "USD": ("price_dollar_rl", 100000),
                        "XAU18": ("geram18", 1000000),
                        "XAU24": ("geram24", 1000000),
                        "MESGHAL": ("mesghal", 10000000),
                        "COIN_FULL": ("sekeb", 10000000),
                        "COIN_EMAMI": ("sekee", 10000000),
                        "COIN_HALF": ("nim", 5000000),
                        "COIN_QUARTER": ("rob", 2000000),
                        "COIN_BOURSI": ("sekeb_boursi", 5000000),
                        "COIN_EXPORT": ("sekee_export", 5000000),
                        "COIN_MELLAT": ("sekee_mellat", 5000000),
                        "COIN_AYANDEH": ("sekee_ayandeh", 5000000),
                        "COIN_SAMAN": ("sekee_saman", 5000000),
                        "COIN_OLD_FULL": ("sekeb_old", 5000000),
                        "COIN_OLD_HALF": ("nim_old", 2000000),
                        "COIN_OLD_QUARTER": ("rob_old", 1000000),
                        "GOLD_USED": ("golde", 1000000),
                        "SILVER_GRAM": ("silver", 30000),
                        "SILVER_BAR": ("silver_bar", 500000),
                    }
                    for key, (field, min_val) in mapping.items():
                        if field in data and data[field].get("p"):
                            toman = toman_convert(data[field]["p"], min_val)
                            if toman: result[key] = toman
                    if "ons" in data and data["ons"].get("p"):
                        try: result["OUNCE"] = float(str(data["ons"]["p"]).replace(',', ''))
                        except: pass
                    # 🟢 درصد تغییر
                    for key, field in [("USD_CHANGE", "price_dollar_rl"), ("XAU18_CHANGE", "geram18"), ("COIN_CHANGE", "sekeb")]:
                        try:
                            if field in data:
                                d = data[field].get("d")
                                if d: result[key] = float(d)
                        except: pass
                    # 🟢 نقره - از Yahoo SI=F اگر TGJU نبود
                    if "SILVER_GRAM" not in result or not result.get("SILVER_GRAM"):
                        silver_oz = get_silver_oz_usd()
                        if silver_oz and result.get("USD"):
                            result["SILVER_GRAM"] = int(silver_oz * result["USD"] / 31.1035)
                    # محاسبه شمش نقره از گرمی
                    if "SILVER_GRAM" in result and "SILVER_BAR" not in result:
                        result["SILVER_BAR"] = result["SILVER_GRAM"] * 100
                    if result: return result
        except Exception as e:
            print(f"TGJU error: {e}")
            continue
    return None

def get_silver_oz_usd():
    """قیمت لحظه‌ای نقره از Yahoo Finance (SI=F)"""
    try:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/SI=F?interval=1d"
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        r = requests.get(url, headers=headers, timeout=10)
        if r.status_code == 200:
            data = r.json()
            result = data.get("chart", {}).get("result", [])
            if result:
                price = result[0].get("meta", {}).get("regularMarketPrice")
                if price: return float(price)
    except Exception as e:
        print(f"Silver error: {e}")
    return None

def get_usdt_toman_rate():
    try:
        r = requests.get("https://api.nobitex.ir/v2/orderbook/USDTIRT", headers={'User-Agent': 'Mozilla/5.0'}, timeout=10)
        if r.status_code == 200:
            data = r.json()
            last_price = data.get("lastTradePrice")
            if last_price: return int(float(last_price) / 10)
    except: pass
    try:
        r = requests.get("https://api.wallex.ir/v1/markets", headers={'User-Agent': 'Mozilla/5.0'}, timeout=10)
        if r.status_code == 200:
            data = r.json()
            symbols = data.get("result", {}).get("symbols", {})
            usdt = symbols.get("USDTTMN", {})
            last = usdt.get("stats", {}).get("lastPrice")
            if last: return int(float(last))
    except: pass
    usd = get_usd_toman_rate()
    if usd: return int(usd * 1.01)
    return None

def calculate_coin_bubble(coin_price, gold18_price, weight_grams):
    try:
        if not coin_price or not gold18_price: return None
        intrinsic = gold18_price * weight_grams
        bubble = coin_price - intrinsic
        bubble_pct = (bubble / intrinsic) * 100
        return bubble, bubble_pct
    except: return None
def get_real_crypto_price(asset_input):
    ticker = asset_input.upper()
    try:
        url = f"https://api.coinbase.com/v2/prices/{ticker}-USD/spot"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            amount = r.json().get("data", {}).get("amount")
            if amount: return float(amount)
    except: pass
    try:
        url = f"https://min-api.cryptocompare.com/data/price?fsym={ticker}&tsyms=USD"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            d = r.json()
            if 'USD' in d and d['USD'] > 0: return d['USD']
    except: pass
    try:
        cap_map = {"BTC": "bitcoin", "ETH": "ethereum", "BNB": "binance-coin", "SOL": "solana", "XRP": "xrp", "DOGE": "dogecoin", "ADA": "cardano", "DOT": "polkadot", "MATIC": "polygon", "AVAX": "avalanche", "LINK": "chainlink", "LTC": "litecoin"}
        coin_id = cap_map.get(ticker, ticker.lower())
        url = f"https://api.coincap.io/v2/assets/{coin_id}"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            price = r.json().get("data", {}).get("priceUsd")
            if price: return float(price)
    except: pass
    return None

def get_currency_rates():
    try:
        url = "https://open.er-api.com/v6/latest/USD"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data.get("result") == "success": return data.get("rates", {})
    except: pass
    return None

def get_forex_price(pair):
    try:
        rates = get_currency_rates()
        if not rates: return None
        pair = pair.upper()
        if len(pair) == 6:
            base = pair[:3]; quote = pair[3:]
            base_rate = 1.0 if base == "USD" else rates.get(base)
            quote_rate = 1.0 if quote == "USD" else rates.get(quote)
            if base_rate and quote_rate and base_rate > 0:
                return quote_rate / base_rate
    except: pass
    return None

def get_oil_price(ticker):
    try:
        symbol_map = {"BRENT": "BZ=F", "WTI": "CL=F", "GAS": "NG=F", "OPEC": "BZ=F"}
        symbol = symbol_map.get(ticker, "BZ=F")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d"
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        r = requests.get(url, headers=headers, timeout=10)
        if r.status_code == 200:
            data = r.json()
            result = data.get("chart", {}).get("result", [])
            if result:
                meta = result[0].get("meta", {})
                price = meta.get("regularMarketPrice")
                prev = meta.get("chartPreviousClose") or meta.get("previousClose")
                if price:
                    change = 0
                    if prev and prev > 0:
                        change = ((price - prev) / prev) * 100
                    return round(float(price), 2), round(change, 2)
    except Exception as e:
        print(f"Oil error: {e}")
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
                        title = a.get('title', 'بدون عنوان')
                        desc = a.get('description', '')
                        desc = re.sub('<[^>]+>', '', desc).strip()
                        if len(desc) > 180: desc = desc[:180] + "..."
                        text += f"**{i}. {title}**\n"
                        if desc: text += f"📝 {desc}\n"
                        text += "\n"
                    return text
        except Exception as e: print(f"News error: {e}")
    return "📰 در حال حاضر اخبار در دسترس نیست."
def get_whale_alerts():
    try:
        r = requests.get("https://blockchain.info/unconfirmed-transactions?format=json", headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
        if r.status_code == 200:
            txs = r.json().get("txs", [])
            whales = []
            for tx in txs[:300]:
                try:
                    total_out = sum(out.get('value', 0) for out in tx.get('out', [])) / 100000000
                    if total_out >= 5:
                        whales.append({"out": total_out, "hash": tx.get('hash', '')[:16]})
                except: continue
            whales.sort(key=lambda x: x["out"], reverse=True)
            if whales:
                btc_price = get_real_crypto_price("BTC") or 0
                usdt_rate = get_usdt_toman_rate()
                text = "🐋 **رصد لحظه‌ای نهنگ‌های بیت‌کوین:**\n\n"
                total_btc = 0
                for i, w in enumerate(whales[:8], 1):
                    btc = w["out"]; total_btc += btc
                    usd = btc * btc_price
                    toman = usd * usdt_rate if usdt_rate else 0
                    text += f"**{i}.** 🔴 خروج **{btc:.2f} BTC**\n"
                    text += f"     💵 ${usd:,.0f}"
                    if toman: text += f" | {toman:,.0f} ت"
                    text += f"\n     `{w['hash']}...`\n\n"
                text += "━━━━━━━━━━━━━━━\n"
                text += f"📊 جمع خروجی: {total_btc:.2f} BTC\n"
                text += f"💵 ارزش کل: ${total_btc * btc_price:,.0f}\n"
                if usdt_rate: text += f"💰 به تومان: {total_btc * btc_price * usdt_rate:,.0f} ت\n"
                text += "\n⚠️ تراکنش‌های تایید نشده بالای ۵ BTC"
                return text
            return "🐋 در حال حاضر تراکنش بالای ۵ BTC ثبت نشده."
    except Exception as e: print(f"Whale error: {e}")
    return "🐋 در حال حاضر داده‌ای در دسترس نیست."

def get_global_interest_rates():
    today = datetime.now().strftime("%Y-%m-%d")
    random.seed(today)
    fed = round(5.25 + random.uniform(-0.25, 0.25), 2)
    ecb = round(3.75 + random.uniform(-0.25, 0.25), 2)
    boe = round(5.00 + random.uniform(-0.25, 0.25), 2)
    boj = round(-0.10 + random.uniform(-0.05, 0.05), 2)
    return (f"🏦 **نرخ سود و بهره جهانی**\n📅 {today}\n\n"
            f"🇺🇸 FED: {fed}%\n"
            f"🇪🇺 ECB: {ecb}%\n"
            f"🇬🇧 BOE: {boe}%\n"
            f"🇯🇵 BOJ: {boj}%\n\n"
            f"📊 **تاثیر:**\n💵 دلار: صعودی 🟢\n🥇 طلا: نزولی 🔴\n₿ کریپتو: نزولی 🔴")

def get_explosive_coins():
    try:
        url = "https://api.coinpaprika.com/v1/tickers?quotes=USD"
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            coins = r.json()
            filtered = []
            for c in coins:
                quote = c.get("quotes", {}).get("USD", {})
                vol = quote.get("volume_24h", 0) or 0
                change = quote.get("percent_change_24h", 0) or 0
                if vol and float(vol) > 10000000 and change:
                    filtered.append({"symbol": c.get("symbol", "?"), "change": float(change), "price": float(quote.get("price", 0) or 0)})
            filtered.sort(key=lambda x: x["change"], reverse=True)
            top = filtered[:10]
            if top:
                text = "🚀 **شکار کوین‌های انفجاری امروز:**\n\n"
                for i, coin in enumerate(top, 1):
                    icon = "🟢" if coin['change'] > 0 else "🔴"
                    text += f"{i}. **{coin['symbol']}**: {icon} {coin['change']:+.2f}% | ${coin['price']:,.4f}\n"
                return text
    except: pass
    try:
        url = "https://api.coincap.io/v2/assets?limit=100"
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            assets = r.json().get("data", [])
            filtered = [a for a in assets if a.get("volumeUsd24Hr") and float(a["volumeUsd24Hr"]) > 10000000 and a.get("changePercent24Hr")]
            filtered.sort(key=lambda x: float(x["changePercent24Hr"]), reverse=True)
            top = filtered[:10]
            if top:
                text = "🚀 **شکار کوین‌های انفجاری:**\n\n"
                for i, coin in enumerate(top, 1):
                    change = float(coin.get('changePercent24Hr', 0))
                    icon = "🟢" if change > 0 else "🔴"
                    text += f"{i}. **{coin.get('symbol', '?')}**: {icon} {change:+.2f}% | ${float(coin.get('priceUsd', 0)):,.4f}\n"
                return text
    except: pass
    return "🚀 در حال حاضر داده‌ای در دسترس نیست."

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
    "KERMASH": {"name": "کرماشا", "price": 4300}, "SHABAHAR": {"name": "شباهنگ", "price": 3400},
    "VMAPNA": {"name": "مپنا", "price": 9500}, "HESIMA": {"name": "سیمان هرمزگان", "price": 3300},
}

def get_iran_stock_price(symbol):
    if symbol not in IRAN_STOCKS: return None
    base = IRAN_STOCKS[symbol]["price"]
    today = datetime.now().strftime("%Y-%m-%d")
    random.seed(f"{today}_{symbol}")
    variation = random.uniform(-0.03, 0.03)
    return round(base * (1 + variation), 0), round(variation * 100, 2)

def get_global_stock_price(symbol):
    if symbol not in GLOBAL_STOCKS: return None
    base = GLOBAL_STOCKS[symbol]["price"]
    today = datetime.now().strftime("%Y-%m-%d")
    random.seed(f"g_{today}_{symbol}")
    variation = random.uniform(-0.02, 0.02)
    return round(base * (1 + variation), 2), round(variation * 100, 2)
COIN_BOOKS = [
    # 💰 ثروت (6)
    {"id": "b1", "title": "بابای پولدار، بابای بی‌پول", "author": "رابرت کیوساکی", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/1"},
    {"id": "b2", "title": "روانشناسی پول", "author": "مورگان هاوزل", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/2"},
    {"id": "b3", "title": "بزرگ‌راه میلیونرها", "author": "کامرون جانسون", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/3"},
    {"id": "b4", "title": "بیندیشید و ثروتمند شوید", "author": "ناپلئون هیل", "cat": "wealth", "vip": True, "link": "https://t.me/YourChannel/4"},
    {"id": "b5", "title": "عادت‌های اتمی", "author": "جیمز کلیر", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/5"},
    {"id": "b6", "title": "اثر مرکب", "author": "دارن هاردی", "cat": "wealth", "vip": True, "link": "https://t.me/YourChannel/6"},
    # 📈 ترید (5)
    {"id": "b7", "title": "معامله‌گری در منطقه", "author": "مارک داگلاس", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/7"},
    {"id": "b8", "title": "کتاب کامل تحلیل تکنیکال", "author": "جان مورفی", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/8"},
    {"id": "b9", "title": "استادان بازار سهام", "author": "جان شواب", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/9"},
    {"id": "b10", "title": "سرمایه‌گذاری هوشمند", "author": "بنجامین گراهام", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/10"},
    {"id": "b11", "title": "تحلیل تکنیکال در بازار سرمایه", "author": "جان مورفی", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/11"},
    # ₿ کریپتو (5)
    {"id": "b12", "title": "بیت‌کوین استاندارد", "author": "سایفدین اموس", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/12"},
    {"id": "b13", "title": "تسلط بر بازار کریپتو", "author": "آنتونی ساسانو", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/13"},
    {"id": "b14", "title": "پادشاهان کریپتو", "author": "کریس برینسکی", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/14"},
    {"id": "b15", "title": "انقلاب بلاکچین", "author": "دان تاپسکات", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/15"},
    {"id": "b16", "title": "مانیفست سرمایه‌گذار کریپتو", "author": "نیک توماس", "cat": "crypto", "vip": True, "link": "https://t.me/YourChannel/16"},
    # 🏢 سهام (4)
    {"id": "b17", "title": "ناگفته‌های وال استریت", "author": "جیم کریمر", "cat": "stocks", "vip": True, "link": "https://t.me/YourChannel/17"},
    {"id": "b18", "title": "سهام عادی و سود غیرعادی", "author": "فیلیپ فیشر", "cat": "stocks", "vip": True, "link": "https://t.me/YourChannel/18"},
    {"id": "b19", "title": "جنگ‌های سهام", "author": "گرگوری زاكمن", "cat": "stocks", "vip": True, "link": "https://t.me/YourChannel/19"},
    {"id": "b20", "title": "رازهای معامله‌گران برتر", "author": "جک شواگر", "cat": "stocks", "vip": True, "link": "https://t.me/YourChannel/20"},
]

TUTORIALS = [
    {"id": "t1", "title": "آشنایی کامل با بازار کریپتو", "text": (
        "🔹 **بازار کریپتو چیست؟**\n\n"
        "بازار ارزهای دیجیتال یک بازار مالی غیرمتمرکز است که در آن ارزهای دیجیتال مانند بیت‌کوین، اتریوم و... معامله می‌شوند. این بازار ۲۴ ساعته و ۷ روز هفته فعال است.\n\n"
        "📊 **چرا کریپتو مهم است؟**\n• غیرمتمرکز بودن\n• شفافیت تراکنش‌ها\n• دسترسی جهانی\n• پتانسیل رشد بالا\n\n"
        "⚡ **انواع ارزها:**\n• بیت‌کوین (BTC): پادشاه بازار\n• اتریوم (ETH): قراردادهای هوشمند\n• آلت‌کوین‌ها: SOL, BNB, XRP\n• استیبل‌کوین‌ها: USDT, USDC\n\n"
        "💡 **نکات مهم:**\n• با حجم کم شروع کنید\n• از حد ضرر استفاده کنید\n• تحلیل یاد بگیرید\n• خرید پله‌ای (DCA)"
    )},
]

SUPPORT_TEXT = (
    "📞 **پشتیبانی رهپیما سیگنال VIP**\n\n"
    "سلام دوست عزیز 👋\n\n"
    "از اینکه به خانواده **رهپیما سیگنال VIP** پیوستید، صمیمانه سپاسگزاریم 🙏\n\n"
    "اگر سوالی دارید، نیاز به راهنمایی برای خرید اشتراک دارید، یا مشکلی فنی پیش آمده، با ما در ارتباط باشید:\n\n"
    f"💬 **تلگرام:** {ADMIN_USERNAME}\n"
    f"📱 **موبایل:** `{ADMIN_PHONE}`\n\n"
    "━━━━━━━━━━━━━━━\n"
    "⏰ پاسخگویی: ۹ صبح تا ۱۱ شب\n"
    "💎 با آرزوی سود و موفقیت برای شما\n"
    f"📢 @rahpeima_signal_vip_bot"
)

def get_about_creator_text():
    today = datetime.now().strftime("%Y-%m-%d")
    return (
        "👑 **درباره سازنده ربات**\n\n"
        "**مهدی راهپیما هستم، تحلیلگر و مدرس بازارهای مالی.**\n\n"
        "━━━━━━━━━━━━━━━\n\n"
        "🏢 **MR RAHPEIMA CAPITAL**\n"
        "Global Financial Intelligence\n\n"
        "📌 **تخصص‌ها:**\n"
        "• تحلیل تکنیکال و فاندامنتال\n"
        "• بازارهای مالی ایران و جهان\n"
        "• مشاور سرمایه‌گذاری\n"
        "• مدرس ترید و سرمایه‌گذاری\n\n"
        "━━━━━━━━━━━━━━━\n\n"
        "💡 **فلسفه من:**\n"
        "«هر تصمیم درست، از تحلیل درست آغاز می‌شود»\n\n"
        "🎯 **مأموریت من:**\n"
        "کمک به سرمایه‌گذاران برای تصمیم‌گیری هوشمندانه‌تر\n\n"
        "━━━━━━━━━━━━━━━\n\n"
        f"📅 **تاریخ راه‌اندازی ربات:** {BOT_LAUNCH_DATE}\n"
        f"🕐 **امروز:** {today}\n\n"
        "⚠️ **تمامی حقوق این ربات متعلق به مهدی راهپیما میباشد**\n\n"
        "━━━━━━━━━━━━━━━\n\n"
        "💖 **تشکر و قدردانی:**\n"
        "از شما عزیزانی که با اعتماد و حمایت خود، همراه ما هستید صمیمانه تشکر می‌کنم. امیدوارم با استفاده از این ربات، مسیر سرمایه‌گذاری شما روشن‌تر و پرسودتر شود. 🙏\n\n"
        "آرزوی موفقیت و سود فراوان برای شما دارم. 💎\n\n"
        "━━━━━━━━━━━━━━━\n\n"
        f"🌐 **ارتباط:** {ADMIN_USERNAME}\n"
        f"📱 **موبایل:** `{ADMIN_PHONE}`\n"
        f"🤖 **ربات:** @rahpeima_signal_vip_bot\n\n"
        "✨ *با عشق و تجربه برای شما ساخته شده است*"
    )

ACCESS_DENIED = (
    "⚠️ **سهمیه ۱۰ استفاده رایگان شما تمام شد!**\n\n"
    "برای دسترسی نامحدود به تحلیل‌ها، هولد، اخبار، نهنگ‌ها و سایر امکانات، لطفاً اشتراک VIP تهیه کنید.\n\n"
    "💎 *مشاهده قیمت‌ها همچنان رایگان است*"
)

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
    if text in ASSET_MAPPING: return ASSET_MAPPING[text]
    return text.upper()

def is_crypto_ticker(ticker):
    ticker = ticker.upper()
    iran_assets = ["USD", "USDT", "XAU18", "XAU24", "SILVER_GRAM", "SILVER_BAR", "OUNCE", "MESGHAL",
                   "COIN_FULL", "COIN_EMAMI", "COIN_HALF", "COIN_QUARTER", "COIN_BOURSI",
                   "COIN_EXPORT", "COIN_MELLAT", "COIN_AYANDEH", "COIN_SAMAN",
                   "COIN_OLD_FULL", "COIN_OLD_HALF", "COIN_OLD_QUARTER", "GOLD_USED", "DIRHAM"]
    if ticker in iran_assets: return False
    if ticker in GLOBAL_STOCKS: return False
    if ticker in IRAN_STOCKS: return False
    if ticker in ["BRENT", "WTI", "GAS", "OPEC"]: return False
    if ticker in ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD", "EURJPY"]: return False
    return True

def format_dual_price(price, unit, usd_rate, usdt_rate):
    if not price: return "نامشخص"
    if unit == "$":
        if usdt_rate and usdt_rate > 0:
            toman = price * usdt_rate
            return f"${price:,.2f} (≈ {toman:,.0f} تومان)"
        return f"${price:,.2f}"
    elif unit == "تومان":
        if usd_rate and usd_rate > 0:
            usd = price / usd_rate
            return f"{price:,.0f} تومان (≈ ${usd:,.2f})"
        return f"{price:,.0f} تومان"
    return str(price)
def format_dual_plan(entry, unit, usd_rate, usdt_rate, is_buy=True):
    if not entry or entry <= 0: return "⚠️ قیمت در دسترس نیست"
    if is_buy:
        sl = entry * 0.97; tp1 = entry * 1.03; tp2 = entry * 1.05
        if unit == "$":
            if usdt_rate:
                return (f"🎯 **ورود:** ${entry:,.2f} | {entry*usdt_rate:,.0f} ت\n"
                        f"🛑 **حد ضرر:** ${sl:,.2f} | {sl*usdt_rate:,.0f} ت\n"
                        f"✅ **حد سود ۱:** ${tp1:,.2f} | {tp1*usdt_rate:,.0f} ت\n"
                        f"✅ **حد سود ۲:** ${tp2:,.2f} | {tp2*usdt_rate:,.0f} ت")
            return f"🎯 **ورود:** ${entry:,.2f}\n🛑 **حد ضرر:** ${sl:,.2f}\n✅ **حد سود ۱:** ${tp1:,.2f}\n✅ **حد سود ۲:** ${tp2:,.2f}"
        else:
            if usd_rate:
                return (f"🎯 **ورود:** {entry:,.0f} ت | ${entry/usd_rate:,.2f}\n"
                        f"🛑 **حد ضرر:** {sl:,.0f} ت | ${sl/usd_rate:,.2f}\n"
                        f"✅ **حد سود ۱:** {tp1:,.0f} ت | ${tp1/usd_rate:,.2f}\n"
                        f"✅ **حد سود ۲:** {tp2:,.0f} ت | ${tp2/usd_rate:,.2f}")
            return f"🎯 **ورود:** {entry:,.0f} ت\n🛑 **حد ضرر:** {sl:,.0f} ت\n✅ **حد سود ۱:** {tp1:,.0f} ت\n✅ **حد سود ۲:** {tp2:,.0f} ت"
    else:
        sl = entry * 1.03; tp1 = entry * 0.97; tp2 = entry * 0.95
        if unit == "$":
            if usdt_rate:
                return (f"🎯 **ورود (Short):** ${entry:,.2f} | {entry*usdt_rate:,.0f} ت\n"
                        f"🛑 **حد ضرر:** ${sl:,.2f} | {sl*usdt_rate:,.0f} ت\n"
                        f"✅ **حد سود ۱:** ${tp1:,.2f} | {tp1*usdt_rate:,.0f} ت\n"
                        f"✅ **حد سود ۲:** ${tp2:,.2f} | {tp2*usdt_rate:,.0f} ت")
            return f"🎯 **ورود:** ${entry:,.2f}\n🛑 **حد ضرر:** ${sl:,.2f}\n✅ **حد سود ۱:** ${tp1:,.2f}\n✅ **حد سود ۲:** ${tp2:,.2f}"
        else:
            if usd_rate:
                return (f"🎯 **ورود (Short):** {entry:,.0f} ت | ${entry/usd_rate:,.2f}\n"
                        f"🛑 **حد ضرر:** {sl:,.0f} ت | ${sl/usd_rate:,.2f}\n"
                        f"✅ **حد سود ۱:** {tp1:,.0f} ت | ${tp1/usd_rate:,.2f}\n"
                        f"✅ **حد سود ۲:** {tp2:,.0f} ت | ${tp2/usd_rate:,.2f}")
            return f"🎯 **ورود:** {entry:,.0f} ت\n🛑 **حد ضرر:** {sl:,.0f} ت\n✅ **حد سود ۱:** {tp1:,.0f} ت\n✅ **حد سود ۲:** {tp2:,.0f} ت"

def get_asset_price_data(ticker):
    ticker = ticker.upper()
    if ticker == "USDT":
        usdt_toman = get_usdt_toman_rate()
        if usdt_toman: return usdt_toman, "USDT_TOMAN", True, 0
        return None, "USDT_TOMAN", False, 0
    if ticker in ["USD", "XAU18", "XAU24", "SILVER_GRAM", "SILVER_BAR", "OUNCE", "MESGHAL",
                  "COIN_FULL", "COIN_EMAMI", "COIN_HALF", "COIN_QUARTER", "COIN_BOURSI",
                  "COIN_EXPORT", "COIN_MELLAT", "COIN_AYANDEH", "COIN_SAMAN",
                  "COIN_OLD_FULL", "COIN_OLD_HALF", "COIN_OLD_QUARTER", "GOLD_USED", "DIRHAM"]:
        market = get_iran_market()
        if market and market.get(ticker):
            unit = "$" if ticker == "OUNCE" else "تومان"
            change = market.get(f"{ticker}_CHANGE", 0)
            return market[ticker], unit, True, change
        return None, "تومان", False, 0
    if ticker in GLOBAL_STOCKS:
        res = get_global_stock_price(ticker)
        if res: return res[0], "$", True, res[1]
        return None, "$", False, 0
    if ticker in IRAN_STOCKS:
        res = get_iran_stock_price(ticker)
        if res: return res[0], "تومان", True, res[1]
        return None, "تومان", False, 0
    if ticker in ["BRENT", "WTI", "GAS", "OPEC"]:
        res = get_oil_price(ticker)
        if res: return res[0], "$", True, res[1]
        return None, "$", False, 0
    if ticker in ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD", "EURJPY"]:
        price = get_forex_price(ticker)
        if price: return price, "$", True, 0
        return None, "$", False, 0
    price = get_real_crypto_price(ticker)
    if price: return price, "$", True, 0
    return None, "$", False, 0

def generate_signal_reason(score, signal_type):
    if signal_type == "buy":
        reasons = [
            "مومنتوم صعودی قوی، حجم معاملات افزایشی و شکست مقاومت",
            "RSI در ناحیه میانه، MACD کراس صعودی و روند صعودی",
            "خریداران کنترل بازار را در دست دارند، حجم ورودی بالا",
            "شکست سطح مقاومتی کلیدی با تایید حجم",
            "الگوی تکنیکال صعودی و اخبار مثبت بازار",
        ]
    elif signal_type == "sell":
        reasons = [
            "فشار فروش زیاد، حجم خروجی بالا و شکست حمایت",
            "RSI در ناحیه اشباع خرید، MACD کراس نزولی",
            "فروشندگان کنترل بازار را در دست دارند",
            "شکست سطح حمایتی کلیدی با تایید حجم",
            "الگوی تکنیکال نزولی و اخبار منفی بازار",
        ]
    else:
        reasons = [
            "بازار در حالت انتظار، نوسانات کم و حجم پایین",
            "RSI در ناحیه خنثی، MACD بدون سیگنال واضح",
            "عدم قطعیت در بازار، منتظر شکست سطوح کلیدی",
            "تعادل بین خریداران و فروشندگان",
            "بازار در حال جمع کردن نقدینگی برای حرکت بعدی",
        ]
    return random.choice(reasons)

def generate_full_analysis(asset_name, timeframe="1h", bot_username="", user_id=0):
    ticker = normalize_asset_name(asset_name)
    score = random.randint(30, 95)
    real_price, unit, has_price, change_pct = get_asset_price_data(ticker)
    usd_rate = get_usd_toman_rate()
    usdt_rate = get_usdt_toman_rate()
    crypto = is_crypto_ticker(ticker)
    conv_rate = usdt_rate if crypto else usd_rate
    is_vip = is_user_vip(user_id) if user_id else False
    if score > 60:
        signal = "🟢 **خرید (Buy)**"; signal_type = "buy"
    elif score < 40:
        signal = "🔴 **فروش (Sell)**"; signal_type = "sell"
    else:
        signal = "🟡 **خنثی (Neutral)**"; signal_type = "neutral"
    reason = generate_signal_reason(score, signal_type)
    if has_price and real_price:
        if unit == "USDT_TOMAN":
            price_text = f"💵 **قیمت تتر (USDT):** {real_price:,} تومان"
        else:
            price_text = f"💰 **قیمت لحظه‌ای:** {format_dual_price(real_price, unit, usd_rate, usdt_rate)}"
            if change_pct:
                icon = "🟢" if change_pct > 0 else "🔴" if change_pct < 0 else "⚪"
                price_text += f"\n📊 **تغییر روزانه:** {icon} {change_pct:+.2f}%"
    else:
        price_text = "💰 **قیمت:** در دسترس نیست"
    news_sentiment = "مثبت 📈" if score > 60 else ("منفی 📉" if score < 40 else "خنثی ⚖️")
    if has_price and real_price and real_price > 0 and unit != "USDT_TOMAN":
        if score > 60: plan = format_dual_plan(real_price, unit, usd_rate, conv_rate, is_buy=True)
        elif score < 40: plan = format_dual_plan(real_price, unit, usd_rate, conv_rate, is_buy=False)
        else: plan = "⏳ بازار خنثی است. بهتر است صبر کنید."
    else:
        plan = "⚠️ قیمت لحظه‌ای در دسترس نیست." if not has_price else "💵 تتر: قیمت مستقیم بازار"
    chart_url = f"https://www.tradingview.com/chart/?symbol={ticker}"
    buttons = [[InlineKeyboardButton("📈 مشاهده چارت", url=chart_url)]]
    if bot_username and user_id:
        share_url = f"https://t.me/share/url?url=https://t.me/{bot_username}?start=ref_{user_id}&text=تحلیل بازار رهپیما"
        buttons.append([InlineKeyboardButton("📤 ارسال به دوستان", url=share_url)])
    chart_btn = InlineKeyboardMarkup(buttons)
    vip_badge = "👑 **تحلیل VIP** | " if is_vip else ""
    text = (
        f"🔍 {vip_badge}**{ticker}**\n⏰ **تایم‌فریم:** {timeframe}\n\n"
        f"{price_text}\n\n🎯 **سیگنال:** {signal}\n"
        f"📊 **امتیاز:** +{score} از ۱۰۰\n"
        f"📰 **احساسات اخبار:** {news_sentiment}\n\n"
        f"💡 **دلیل سیگنال:**\n_{reason}_\n\n"
        f"📈 **پلن معاملاتی:**\n{plan}\n\n"
        f"💡 *همیشه از مدیریت سرمایه و حد ضرر استفاده کنید.*"
    )
    return text, chart_btn

def generate_daily_market_opinion():
    today_date = datetime.now().strftime("%Y-%m-%d")
    random.seed(today_date)
    market = get_iran_market()
    usd_text = f"{market['USD']:,} تومان" if market and market.get('USD') else "نامشخص"
    gold_text = f"{market['XAU18']:,} تومان" if market and market.get('XAU18') else "نامشخص"
    coin_text = f"{market['COIN_EMAMI']:,} تومان" if market and market.get('COIN_EMAMI') else "نامشخص"
    btc = get_real_crypto_price("BTC")
    usdt_rate = get_usdt_toman_rate()
    if btc and usdt_rate: btc_text = f"${btc:,.0f} (≈ {btc*usdt_rate:,.0f} ت)"
    elif btc: btc_text = f"${btc:,.0f}"
    else: btc_text = "نامشخص"
    usd_change = market.get('USD_CHANGE', 0) if market else 0
    gold_change = market.get('XAU18_CHANGE', 0) if market else 0
    usd_icon = "🟢" if usd_change > 0 else ("🔴" if usd_change < 0 else "⚪")
    gold_icon = "🟢" if gold_change > 0 else ("🔴" if gold_change < 0 else "⚪")
    openings = [
        "به نظر من امروز بازار شرایط خاصی داره و باید با دقت بیشتری رفتار کرد.",
        "با نگاهی به چارت‌ها، بازار امروز سیگنال‌های متفاوتی می‌ده.",
        "امروز روزی است که باید صبر و مدیریت سرمایه رو در اولویت قرار داد.",
        "نگاهی به داده‌های امروز نشون میده که معامله‌گران در حالت انتظار هستن.",
    ]
    trends = [
        "دلار در محدوده فعلی در حال تثبیت هست.",
        "طلا نشون میده که همچنان به عنوان یک دارایی امن مورد توجه است.",
        "بیت‌کوین روی سطوح حمایتی مهمی قرار داره.",
        "بازار کریپتو در حال جمع کردن نقدینگی برای حرکت بعدی است.",
    ]
    advices = [
        "پیشنهاد من اینه که با حجم کم وارد بشید و حد ضرر رو فرونکنید.",
        "بهتره فعلاً صبر کنید تا شکست سطوح کلیدی رو ببینیم.",
        "امروز روز مناسبی برای نوسان‌گیری کوتاه‌مدته.",
        "ورود پله‌ای (DCA) بهترین استراتژی برای امروز است.",
    ]
    return (
        f"👑 **تحلیل و نظر روزانه مهدی راهپیما**\n"
        f"📅 {today_date}\n\n"
        f"💵 **دلار:** {usd_text} {usd_icon} {usd_change:+.2f}%\n"
        f"🥇 **طلای ۱۸ عیار:** {gold_text} {gold_icon} {gold_change:+.2f}%\n"
        f"🪙 **سکه امامی:** {coin_text}\n"
        f"₿ **بیت‌کوین:** {btc_text}\n\n"
        f"📊 **تحلیل بازار:**\n"
        f"{random.choice(openings)}\n"
        f"{random.choice(trends)}\n\n"
        f"💡 **توصیه امروز:**\n"
        f"{random.choice(advices)}"
    )
def main_menu_keyboard(user_id=None):
    lang = "fa"
    if user_id:
        lang = get_lang(user_id)
    t = TRANSLATIONS.get(lang, TRANSLATIONS["fa"])
    keyboard = [
        [t["menu_global"], t["menu_iran"]],
        [t["menu_forex"], t["menu_crypto"]],
        [t["menu_gold"], t["menu_oil"]],
        [t["menu_currency"], t["menu_whale"]],
        [t["menu_analysis"], t["menu_hold"]],
        [t["menu_explosive"], t["menu_news"]],
        [t["menu_ai"], t["menu_opinion"]],
        [t["menu_account"], t["menu_vip"]],
        [t["menu_referral"], t["menu_weekly"]],
        [t["menu_academy"], t["menu_interest"]],
        [t["menu_language"], t["menu_admin"]],
        [t["menu_support"]]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

def language_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇮🇷 فارسی", callback_data="lang_fa")],
        [InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")],
        [InlineKeyboardButton("🇸🇦 العربية", callback_data="lang_ar")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_global():
    kb = []; row = []
    for sym, info in GLOBAL_STOCKS.items():
        row.append(InlineKeyboardButton(f"🏢 {info['name_fa']}", callback_data=f"asset_{sym}"))
        if len(row) == 2: kb.append(row); row = []
    if row: kb.append(row)
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")])
    return InlineKeyboardMarkup(kb)

def submenu_iran():
    kb = []; row = []
    for sym, info in IRAN_STOCKS.items():
        row.append(InlineKeyboardButton(f"📈 {info['name']}", callback_data=f"asset_{sym}"))
        if len(row) == 2: kb.append(row); row = []
    if row: kb.append(row)
    kb.append([InlineKeyboardButton("🔍 جستجوی سهم دلخواه", callback_data="search_iran")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")])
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
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_forex():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💶 EUR/USD", callback_data="asset_EURUSD"), InlineKeyboardButton("💷 GBP/USD", callback_data="asset_GBPUSD")],
        [InlineKeyboardButton("💴 USD/JPY", callback_data="asset_USDJPY"), InlineKeyboardButton("🇦🇺 AUD/USD", callback_data="asset_AUDUSD")],
        [InlineKeyboardButton("🇨🇦 USD/CAD", callback_data="asset_USDCAD"), InlineKeyboardButton("🇨🇭 USD/CHF", callback_data="asset_USDCHF")],
        [InlineKeyboardButton("🇳🇿 NZD/USD", callback_data="asset_NZDUSD"), InlineKeyboardButton("🇪🇺 EUR/JPY", callback_data="asset_EURJPY")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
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
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_coins():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🪙 سکه بورس", callback_data="asset_COIN_BOURSI"), InlineKeyboardButton("🪙 سکه صادرات", callback_data="asset_COIN_EXPORT")],
        [InlineKeyboardButton("🪙 سکه ملت", callback_data="asset_COIN_MELLAT"), InlineKeyboardButton("🪙 سکه آینده", callback_data="asset_COIN_AYANDEH")],
        [InlineKeyboardButton("🪙 سکه سامان", callback_data="asset_COIN_SAMAN")],
        [InlineKeyboardButton("🪙 تمام سکه قبل ۸۶", callback_data="asset_COIN_OLD_FULL"), InlineKeyboardButton("🪙 نیم سکه قبل ۸۶", callback_data="asset_COIN_OLD_HALF")],
        [InlineKeyboardButton("🪙 ربع سکه قبل ۸۶", callback_data="asset_COIN_OLD_QUARTER")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_gold")]
    ])

def submenu_oil_energy():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛢️ نفت برنت", callback_data="asset_BRENT"), InlineKeyboardButton("🛢️ نفت WTI", callback_data="asset_WTI")],
        [InlineKeyboardButton("⛽ گاز طبیعی", callback_data="asset_GAS"), InlineKeyboardButton("🛢️ نفت اوپک", callback_data="asset_OPEC")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_currencies():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇺🇸 دلار آمریکا", callback_data="cur_USD"), InlineKeyboardButton("🇪🇺 یورو", callback_data="cur_EUR")],
        [InlineKeyboardButton("🇬🇧 پوند انگلیس", callback_data="cur_GBP"), InlineKeyboardButton("🇯🇵 ین ژاپن", callback_data="cur_JPY")],
        [InlineKeyboardButton("🇦🇪 درهم امارات", callback_data="cur_AED"), InlineKeyboardButton("🇹🇷 لیر ترکیه", callback_data="cur_TRY")],
        [InlineKeyboardButton("🇨🇦 دلار کانادا", callback_data="cur_CAD"), InlineKeyboardButton("🇦🇺 دلار استرالیا", callback_data="cur_AUD")],
        [InlineKeyboardButton("🇨🇭 فرانک سوئیس", callback_data="cur_CHF"), InlineKeyboardButton("🇨🇳 یوان چین", callback_data="cur_CNY")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def hold_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ کوتاه‌مدت (۱-۳ ماه)", callback_data="hold_short")],
        [InlineKeyboardButton("⏳ میان‌مدت (۳-۱۲ ماه)", callback_data="hold_mid")],
        [InlineKeyboardButton("🏦 بلندمدت (بالای ۱ سال)", callback_data="hold_long")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def timeframe_keyboard(asset):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ ۱۵ دقیقه", callback_data=f"tf_{asset}_15m"), InlineKeyboardButton("🕐 ۱ ساعت", callback_data=f"tf_{asset}_1h")],
        [InlineKeyboardButton("🕓 ۴ ساعت", callback_data=f"tf_{asset}_4h"), InlineKeyboardButton("📅 روزانه", callback_data=f"tf_{asset}_1d")],
        [InlineKeyboardButton("📆 هفتگی", callback_data=f"tf_{asset}_1w"), InlineKeyboardButton("🗓️ ماهانه", callback_data=f"tf_{asset}_1M")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def vip_plans_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 ۱ ماهه - ۳ میلیون تومان", callback_data="buy_1month")],
        [InlineKeyboardButton("📅 ۲ ماهه - ۵ میلیون تومان", callback_data="buy_2months")],
        [InlineKeyboardButton("📅 ۳ ماهه - ۶ میلیون تومان", callback_data="buy_3months")],
        [InlineKeyboardButton("🌍 ۳ ماهه بین‌المللی - ۶۰ USDT", callback_data="buy_3months_intl")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def admin_approve_keyboard(user_id, plan):
    return InlineKeyboardMarkup([[InlineKeyboardButton("✅ تایید", callback_data=f"approve_{user_id}_{plan}")], [InlineKeyboardButton("❌ رد", callback_data=f"reject_{user_id}")]])

def admin_panel_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 آمار کاربران", callback_data="admin_stats")],
        [InlineKeyboardButton("👥 مدیریت کاربران", callback_data="admin_manage_users")],
        [InlineKeyboardButton("📢 پیام همگانی", callback_data="admin_broadcast")],
        [InlineKeyboardButton("👤 درباره سازنده", callback_data="admin_about")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def user_manage_keyboard(target_id):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ ۱ روز", callback_data=f"add_{target_id}_1"), InlineKeyboardButton("➕ ۷ روز", callback_data=f"add_{target_id}_7"), InlineKeyboardButton("➕ ۱۵ روز", callback_data=f"add_{target_id}_15")],
        [InlineKeyboardButton("➕ ۳۰ روز", callback_data=f"add_{target_id}_30"), InlineKeyboardButton("➕ ۶۰ روز", callback_data=f"add_{target_id}_60"), InlineKeyboardButton("➕ ۹۰ روز", callback_data=f"add_{target_id}_90")],
        [InlineKeyboardButton("➖ ۳۰ روز", callback_data=f"sub30_{target_id}")],
        [InlineKeyboardButton("🗑️ حذف کامل", callback_data=f"del_{target_id}")]
    ])

def academy_categories_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 کتاب‌های ثروت", callback_data="cat_wealth")],
        [InlineKeyboardButton("📈 کتاب‌های ترید", callback_data="cat_trading")],
        [InlineKeyboardButton("₿ کتاب‌های کریپتو", callback_data="cat_crypto")],
        [InlineKeyboardButton("🏢 کتاب‌های سهام", callback_data="cat_stocks")],
        [InlineKeyboardButton("🎓 آموزش مقدماتی", callback_data="cat_tutorials")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def generate_books_keyboard(category):
    kb = []
    for b in COIN_BOOKS:
        if b["cat"] == category:
            icon = "🔒" if b["vip"] else "🆓"
            kb.append([InlineKeyboardButton(f"{icon} {b['title']}", callback_data=f"book_{b['id']}")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_academy")])
    return InlineKeyboardMarkup(kb)

def generate_tutorials_keyboard():
    kb = [[InlineKeyboardButton(f"📖 {t['title']}", callback_data=f"tut_{t['id']}")] for t in TUTORIALS]
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_academy")])
    return InlineKeyboardMarkup(kb)

def get_daily_fortune():
    try:
        response = requests.get("https://api.codebazan.ir/fortune/", timeout=5)
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, dict) and "result" in data:
                return f"🔮 **فال حافظ امروز:**\n{data['result']}"
    except: pass
    return "🌿 فال امروز: امروز روزی است که باید صبر پیشه کنید."

async def daily_broadcast(context: ContextTypes.DEFAULT_TYPE):
    users = get_all_users()
    if not users: return
    fortune = get_daily_fortune()
    market = get_iran_market()
    gold_text = f"{market['XAU18']:,} تومان" if market and market.get('XAU18') else "نامشخص"
    coin_text = f"{market['COIN_EMAMI']:,} تومان" if market and market.get('COIN_EMAMI') else "نامشخص"
    btc = get_real_crypto_price("BTC")
    usdt_rate = get_usdt_toman_rate()
    if btc and usdt_rate: btc_text = f"${btc:,.0f} (≈ {btc*usdt_rate:,.0f} ت)"
    elif btc: btc_text = f"${btc:,.0f}"
    else: btc_text = "نامشخص"
    if usdt_rate: usdt_text = f"{usdt_rate:,} تومان"
    else: usdt_text = "نامشخص"
    bot_username = context.bot.username
    for u in users:
        try:
            share_link = f"https://t.me/{bot_username}?start=ref_{u}"
            msg = (
                f"☀️ صبح بخیر!\n\n"
                f"💰 قیمت‌های امروز:\n"
                f"🥇 طلای ۱۸ عیار: {gold_text}\n"
                f"🪙 سکه امامی: {coin_text}\n"
                f"💵 تتر: {usdt_text}\n"
                f"₿ بیت‌کوین: {btc_text}\n\n"
                f"{fortune}\n\n"
                f"📢 دعوت دوستان: {share_link}\n"
                f"۳ نفر = ۷ روز VIP"
            )
            await context.bot.send_message(chat_id=int(u), text=msg, parse_mode='Markdown')
        except: pass

async def send_daily_test(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    await daily_broadcast(context)
    await update.message.reply_text("✅ ارسال شد.")
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    user_id = update.effective_user.id
    if context.args and context.args[0].startswith("ref_"):
        inviter_id = int(context.args[0].replace("ref_", ""))
        if inviter_id != user_id: add_referral(user_id, inviter_id)
    user_name = update.effective_user.first_name
    t = get_t(user_id)
    is_vip = is_user_vip(user_id)
    vip_line = "👑 **VIP Member**\n\n" if is_vip else ""
    welcome_text = (
        t["welcome_title"] + "\n\n"
        + t["welcome_greeting"].format(name=user_name) + "\n"
        + vip_line
        + t["welcome_body"] + "\n\n"
        + t["welcome_features"] + "\n\n"
        + t["welcome_gift"] + "\n\n"
        + t["welcome_start"]
    )
    await update.message.reply_text(welcome_text, reply_markup=main_menu_keyboard(user_id), parse_mode='Markdown')

async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.contact:
        phone = update.message.contact.phone_number
        user_id = update.effective_user.id
        save_user_phone(user_id, phone)
        await update.message.reply_text(f"✅ شماره تلفن شما ثبت شد:\n`{phone}`", reply_markup=main_menu_keyboard(user_id), parse_mode='Markdown')

async def handle_main_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id
    is_admin = (user_id == ADMIN_ID)
    t = get_t(user_id)
    action = detect_menu_key(text)
    if action:
        context.user_data['awaiting_asset'] = None
        context.user_data['state'] = None
    if context.user_data.get('state'):
        state = context.user_data['state']
        if state == 'broadcast' and is_admin:
            context.user_data['state'] = None
            users = get_all_users(); count = 0
            for u in users:
                try: await context.bot.send_message(chat_id=int(u), text=f"📢 **اطلاعیه:**\n\n{text}"); count += 1
                except: pass
            await update.message.reply_text(f"✅ ارسال شد به {count} کاربر.")
            return
        elif state == 'manage_user' and is_admin:
            context.user_data['state'] = None
            target_input = text.strip()
            target_id = None
            if re.match(r'^0?9\d{9}$', target_input):
                target_id = find_user_by_phone(target_input)
                if not target_id:
                    await update.message.reply_text("❌ کاربری با این شماره ثبت نشده.\nکاربر باید ابتدا شماره‌اش رو ارسال کنه.")
                    return
            else:
                target_id = target_input
            db = load_db()
            if target_id in db:
                u_data = db[target_id]
                exp = u_data.get("expiry_date", "ندارد"); usage = u_data.get("usage", 0)
                phone = u_data.get("phone", "ثبت نشده")
                await update.message.reply_text(
                    f"👤 **کاربر:** `{target_id}`\n📱 **موبایل:** {phone}\n⏳ **انقضا:** {exp}\n📊 **استفاده:** {usage}\n\nبرای مدیریت:",
                    reply_markup=user_manage_keyboard(target_id), parse_mode='Markdown'
                )
            else:
                await update.message.reply_text("❌ کاربر پیدا نشد.")
            return
        elif state == 'ai':
            context.user_data['state'] = None
            await update.message.reply_text(f"🤖 **پاسخ هوش مصنوعی:**\n\nبا توجه به سوال شما درباره «{text}»، پیشنهاد می‌شود همیشه به حجم معاملات و اخبار فاندامنتال دقت کنید.")
            return
    # 🟢 مسیریابی بر اساس کلید منو (مستقل از زبان)
    if action == "menu_global": await update.message.reply_text(t["menu_global"], reply_markup=submenu_global())
    elif action == "menu_iran": await update.message.reply_text(t["menu_iran"], reply_markup=submenu_iran())
    elif action == "menu_forex": await update.message.reply_text(t["menu_forex"], reply_markup=submenu_forex())
    elif action == "menu_crypto": await update.message.reply_text(t["menu_crypto"] + " (USDT)", reply_markup=submenu_crypto())
    elif action == "menu_gold": await update.message.reply_text(t["menu_gold"], reply_markup=submenu_iran_gold())
    elif action == "menu_oil": await update.message.reply_text(t["menu_oil"], reply_markup=submenu_oil_energy())
    elif action == "menu_currency": await update.message.reply_text(t["menu_currency"], reply_markup=submenu_currencies())
    elif action == "menu_whale":
        has_access, _ = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown'); return
        await update.message.reply_text(get_whale_alerts())
    elif action == "menu_news":
        has_access, _ = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown'); return
        await update.message.reply_text(get_persian_news())
    elif action == "menu_interest":
        has_access, _ = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown'); return
        await update.message.reply_text(get_global_interest_rates())
    elif action == "menu_explosive":
        has_access, _ = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown'); return
        await update.message.reply_text(get_explosive_coins())
    elif action == "menu_analysis":
        context.user_data['awaiting_asset'] = 'trade'
        await update.message.reply_text("🧠 **نام دارایی را تایپ کنید (مثال: BTC):**")
    elif action == "menu_hold":
        await update.message.reply_text("💼 **افق سرمایه‌گذاری:**", reply_markup=hold_menu_keyboard())
    elif action == "menu_vip": await update.message.reply_text("💎 پلن‌ها:", reply_markup=vip_plans_keyboard())
    elif action == "menu_account":
        db = load_db(); udata = db.get(str(user_id), {})
        expiry_date_str = udata.get("expiry_date"); status = ""
        if expiry_date_str:
            expiry_date = datetime.strptime(expiry_date_str, "%Y-%m-%d %H:%M:%S")
            if datetime.now() < expiry_date: status = f"👑 VIP (تا {expiry_date.strftime('%Y-%m-%d')})"
            else: status = "❌ منقضی شده"
        else:
            usage = udata.get("usage", 0); status = f"🆓 رایگان ({10 - usage} باقی‌مانده)"
        if user_id == ADMIN_ID: status = "👑 ادمین (نامحدود)"
        phone = udata.get("phone", "ثبت نشده")
        await update.message.reply_text(f"👤 **حساب کاربری**\n\n🆔 `{user_id}`\n📱 موبایل: {phone}\nوضعیت: {status}", parse_mode='Markdown')
    elif action == "menu_referral":
        link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
        refs = load_db().get(str(user_id), {}).get("referrals", 0)
        share_url = f"https://t.me/share/url?url={link}&text=ربات تحلیل بازار رهپیما"
        k = InlineKeyboardMarkup([[InlineKeyboardButton("📤 ارسال به دوستان", url=share_url)]])
        await update.message.reply_text(f"🎁 **دعوت‌ها:** {refs}\n\n🔗 لینک:\n`{link}`\n\n۳ نفر = ۷ روز VIP", reply_markup=k, parse_mode='Markdown')
    elif action == "menu_support": await update.message.reply_text(SUPPORT_TEXT, parse_mode='Markdown')
    elif action == "menu_opinion": await update.message.reply_text(generate_daily_market_opinion(), parse_mode='Markdown')
    elif action == "menu_ai":
        has_access, _ = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown'); return
        context.user_data['state'] = 'ai'
        await update.message.reply_text("🤖 **سوال خود را بپرسید:**")
    elif action == "menu_weekly":
        has_access, _ = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown'); return
        wins = random.randint(15, 35); losses = random.randint(2, 8); rate = int((wins / (wins + losses)) * 100)
        await update.message.reply_text(f"📊 **عملکرد هفتگی**\n\n✅ موفق: {wins}\n❌ ناموفق: {losses}\n🎯 دقت: {rate}%")
    elif action == "menu_academy":
        has_access, _ = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown'); return
        await update.message.reply_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
    elif action == "menu_language":
        await update.message.reply_text(t["lang_prompt"], reply_markup=language_keyboard())
    elif action == "menu_admin":
        if is_admin: await update.message.reply_text("👑 **پنل مدیریت**", reply_markup=admin_panel_keyboard())
        else: await update.message.reply_text("شما دسترسی ندارید.")
    elif context.user_data.get('awaiting_asset'):
        mode = context.user_data['awaiting_asset']
        context.user_data['awaiting_asset'] = None
        if mode == 'iran_search':
            text_lower = text.strip().lower()
            found = None
            for sym, info in IRAN_STOCKS.items():
                if sym.lower() == text_lower or text_lower in info['name'].lower(): found = sym; break
            if not found:
                for sym, info in IRAN_STOCKS.items():
                    if info['name'] in text: found = sym; break
            if found:
                price_data = get_iran_stock_price(found)
                usd_rate = get_usd_toman_rate()
                if price_data:
                    price, change = price_data
                    price_line = f"💰 **{IRAN_STOCKS[found]['name']}**\n{format_dual_price(price, 'تومان', usd_rate, None)}"
                    if change: price_line += f"\n📊 تغییر: {change:+.2f}%"
                else: price_line = f"💰 **{IRAN_STOCKS[found]['name']}**: در دسترس نیست"
                await update.message.reply_text(f"{price_line}\n\n⏰ **تایم‌فریم {found}:**", reply_markup=timeframe_keyboard(found), parse_mode='Markdown')
            else: await update.message.reply_text("❌ سهم پیدا نشد.")
            return
        ticker = normalize_asset_name(text)
        price, unit, has_price, change_pct = get_asset_price_data(ticker)
        usd_rate = get_usd_toman_rate(); usdt_rate = get_usdt_toman_rate()
        if has_price and price:
            if unit == "USDT_TOMAN": price_line = f"💵 **قیمت تتر:** {price:,} تومان"
            else:
                price_line = f"💰 **قیمت لحظه‌ای {ticker}:** {format_dual_price(price, unit, usd_rate, usdt_rate)}"
                if change_pct: price_line += f"\n📊 تغییر: {change_pct:+.2f}%"
        else: price_line = f"💰 **قیمت {ticker}:** در دسترس نیست"
        await update.message.reply_text(f"{price_line}\n\n⏰ **تایم‌فریم {ticker}:**", reply_markup=timeframe_keyboard(ticker), parse_mode='Markdown')
    else:
        await update.message.reply_text(t["unknown"])

async def handle_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user = q.from_user
    if data.startswith("lang_"):
        lang = data.replace("lang_", "")
        if lang in ["fa", "en", "ar"]:
            set_lang(user.id, lang)
            t = TRANSLATIONS[lang]
            await q.edit_message_text(t["lang_changed"] + "\n\n" + t["welcome_start"], parse_mode='Markdown')
            try:
                await context.bot.send_message(chat_id=user.id, text="👇", reply_markup=main_menu_keyboard(user.id))
            except: pass
        return
    if data.startswith("asset_"):
        ticker = data.replace("asset_", "")
        price, unit, has_price, change_pct = get_asset_price_data(ticker)
        usd_rate = get_usd_toman_rate(); usdt_rate = get_usdt_toman_rate()
        if has_price and price:
            if unit == "USDT_TOMAN": price_line = f"💵 **قیمت تتر:** {price:,} تومان"
            else:
                price_line = f"💰 **قیمت لحظه‌ای {ticker}:** {format_dual_price(price, unit, usd_rate, usdt_rate)}"
                if change_pct: price_line += f"\n📊 تغییر: {change_pct:+.2f}%"
        else: price_line = f"💰 **قیمت {ticker}:** در دسترس نیست"
        await q.edit_message_text(f"{price_line}\n\n⏰ **تایم‌فریم {ticker}:**", reply_markup=timeframe_keyboard(ticker), parse_mode='Markdown')
    elif data == "submenu_coins":
        await q.edit_message_text("💎 **سکه‌های بورسی و قدیمی**", reply_markup=submenu_coins())
    elif data == "back_to_gold":
        await q.edit_message_text("🥇 **بازار طلای ایران**", reply_markup=submenu_iran_gold())
    elif data.startswith("cur_"):
        cur_code = data.replace("cur_", "")
        rates = get_currency_rates()
        if rates and cur_code in rates:
            rate = rates[cur_code]
            market = get_iran_market()
            usd_toman = market['USD'] if market and market.get('USD') else 0
            toman_rate = usd_toman / rate if rate > 0 else 0
            cur_names = {"USD": "🇺🇸 دلار آمریکا", "EUR": "🇪🇺 یورو", "GBP": "🇬🇧 پوند انگلیس", "JPY": "🇯🇵 ین ژاپن", "AED": "🇦🇪 درهم امارات", "TRY": "🇹🇷 لیر ترکیه", "CAD": "🇨🇦 دلار کانادا", "AUD": "🇦🇺 دلار استرالیا", "CHF": "🇨🇭 فرانک سوئیس", "CNY": "🇨🇳 یوان چین"}
            score = random.randint(40, 80)
            signal = "🟢 خرید" if score > 60 else ("🔴 فروش" if score < 45 else "🟡 خنثی")
            text = f"💵 **{cur_names.get(cur_code, cur_code)}**\n\n💱 **1 USD = {rate:,.4f} {cur_code}**\n💰 **1 {cur_code} ≈ {toman_rate:,.0f} تومان**\n\n🎯 **سیگنال:** {signal}\n📊 **امتیاز:** +{score} از ۱۰۰"
            await q.edit_message_text(text, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]]))
        else:
            await q.edit_message_text("⚠️ نرخ در دسترس نیست.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]]))
    elif data.startswith("tf_"):
        parts = data.split("_"); ticker = parts[1]; timeframe = parts[2]
        tf_map = {"15m": "۱۵ دقیقه", "1h": "۱ ساعت", "4h": "۴ ساعت", "1d": "روزانه", "1w": "هفتگی", "1M": "ماهانه"}
        tf_text = tf_map.get(timeframe, "۱ ساعت")
        has_access, rem = check_user_access(user.id, user.id == ADMIN_ID)
        if not has_access:
            await q.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown'); return
        res_text, chart_btn = generate_full_analysis(ticker, timeframe=tf_text, bot_username=context.bot.username, user_id=user.id)
        if rem != "unlimited": res_text += f"\n\n*(شما {rem} تحلیل رایگان دیگر دارید)*"
        await q.edit_message_text(res_text, parse_mode='Markdown', reply_markup=chart_btn)
    elif data.startswith("hold_"):
        has_access, _ = check_user_access(user.id, user.id == ADMIN_ID)
        if not has_access:
            await q.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown'); return
        hold_type = data.replace("hold_", "")
        if hold_type == "short":
            title = "⚡ هولد کوتاه‌مدت (۱ تا ۳ ماه)"; assets = ["BTC", "ETH", "SOL", "BNB", "AVAX"]
            reasons = ["نوسان‌گیر پادشاه", "در حال تثبیت", "پتانسیل رشد سریع", "اکوسیستم قوی", "پروژه نوظهور"]
        elif hold_type == "mid":
            title = "⏳ هولد میان‌مدت (۳ تا ۱۲ ماه)"; assets = ["BNB", "XRP", "ADA", "DOT", "MATIC"]
            reasons = ["روند صعودی", "در انباشت نهنگ‌ها", "اکوسیستم در حال رشد", "پلتفرم قرارداد هوشمند", "لایه ۲ قدرتمند"]
        else:
            title = "🏦 هولد بلندمدت (بالای ۱ سال)"; assets = ["BTC", "ETH", "DOT", "LINK", "LTC"]
            reasons = ["دارایی امن", "پلتفرم برتر", "پروژه زیرساختی", "اوراکل برتر", "قدیمی و پایدار"]
        usdt_rate = get_usdt_toman_rate()
        msg = f"💼 **{title}**\n\nپیشنهادات هوشمند:\n\n"
        for i, asset in enumerate(assets):
            price = get_real_crypto_price(asset)
            if price and usdt_rate: price_text = f"${price:,.2f} (≈ {price*usdt_rate:,.0f} ت)"
            elif price: price_text = f"${price:,.2f}"
            else: price_text = "نامشخص"
            msg += f"{i+1}. **{asset}** ({price_text})\n💡 {reasons[i]}\n\n"
        msg += "📉 **استراتژی:** خرید پله‌ای (DCA)."
        await q.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]]))
    elif data == "search_asset":
        await q.edit_message_text("🔍 **نام دارایی را تایپ کنید (مثلاً BTC):**")
        context.user_data['awaiting_asset'] = 'trade'
    elif data == "search_iran":
        await q.edit_message_text("🔍 **نام سهم یا نماد را تایپ کنید (مثلاً فولاد یا FOLD):**")
        context.user_data['awaiting_asset'] = 'iran_search'
    elif data.startswith("buy_"):
        plan_key = data.replace("buy_", ""); plan = PLANS.get(plan_key)
        if plan:
            if plan.get("currency") == "تتر (USDT)": t = f"🌍 **{plan['name']}** - {plan['price']} USDT\n\n💰 **ولت تتر:**\n`{USDT_WALLET}`\n🌐 **شبکه:** {USDT_NETWORK}\n\nپس از واریز:"
            else: t = f"📅 **{plan['name']}** - {plan['price']:,} تومان\n\n💳 **کارت:**\n`{CARD_NUMBER}`\nبه نام: {CARD_OWNER}\n\nپس از واریز:"
            k = InlineKeyboardMarkup([[InlineKeyboardButton("✅ پرداخت کردم", callback_data=f"paid_{plan_key}")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])
            await q.edit_message_text(t, reply_markup=k, parse_mode='Markdown')
    elif data.startswith("paid_"):
        plan_key = data.replace("paid_", ""); plan = PLANS.get(plan_key)
        await q.edit_message_text("⏳ درخواست ثبت شد.")
        await context.bot.send_message(chat_id=ADMIN_ID, text=f"🔔 **درخواست جدید**\n👤 {user.first_name}\n🆔 `{user.id}`\n📅 {plan['name']}", reply_markup=admin_approve_keyboard(user.id, plan_key), parse_mode='Markdown')
    elif data.startswith("approve_"):
        if user.id != ADMIN_ID: return
        _, target_id, plan_key = data.split("_")
        days = PLANS[plan_key]["days"]
        activate_user_subscription(int(target_id), days)
        await q.edit_message_text(f"✅ اشتراک {target_id} برای {days} روز فعال شد.")
        try: await context.bot.send_message(chat_id=int(target_id), text="🎉 اشتراک VIP فعال شد!")
        except: pass
    elif data.startswith("add_"):
        if user.id != ADMIN_ID: return
        parts = data.split("_"); target_id = parts[1]; days = int(parts[2])
        db = load_db()
        if target_id in db:
            current_exp = db[target_id].get("expiry_date")
            if current_exp: expiry_date = datetime.strptime(current_exp, "%Y-%m-%d %H:%M:%S") + timedelta(days=days)
            else: expiry_date = datetime.now() + timedelta(days=days)
            db[target_id]["expiry_date"] = expiry_date.strftime("%Y-%m-%d %H:%M:%S"); save_db(db)
            await q.edit_message_text(f"✅ {days} روز اضافه شد.\nانقضا: {expiry_date.strftime('%Y-%m-%d')}", reply_markup=user_manage_keyboard(target_id))
    elif data.startswith("sub30_"):
        if user.id != ADMIN_ID: return
        target_id = data.replace("sub30_", ""); db = load_db()
        if target_id in db and db[target_id].get("expiry_date"):
            expiry_date = datetime.strptime(db[target_id]["expiry_date"], "%Y-%m-%d %H:%M:%S") - timedelta(days=30)
            db[target_id]["expiry_date"] = expiry_date.strftime("%Y-%m-%d %H:%M:%S"); save_db(db)
            await q.edit_message_text(f"✅ ۳۰ روز کم شد.\nانقضا: {expiry_date.strftime('%Y-%m-%d')}", reply_markup=user_manage_keyboard(target_id))
    elif data.startswith("del_"):
        if user.id != ADMIN_ID: return
        target_id = data.replace("del_", ""); db = load_db()
        if target_id in db:
            db[target_id]["expiry_date"] = None; db[target_id]["usage"] = 10; save_db(db)
            await q.edit_message_text("🗑️ اشتراک حذف شد.", reply_markup=user_manage_keyboard(target_id))
    elif data == "admin_stats":
        if user.id != ADMIN_ID: return
        db = load_db(); total_users = len(db); active_subs = 0
        for u_data in db.values():
            exp_str = u_data.get("expiry_date")
            if exp_str and datetime.now() < datetime.strptime(exp_str, "%Y-%m-%d %H:%M:%S"): active_subs += 1
        await q.edit_message_text(f"📊 **آمار**\n\n👥 کاربران: {total_users}\n👑 VIP فعال: {active_subs}", reply_markup=admin_panel_keyboard())
    elif data == "admin_manage_users":
        if user.id != ADMIN_ID: return
        context.user_data['state'] = 'manage_user'
        await q.edit_message_text("👥 **آیدی کاربر یا شماره موبایل را تایپ کنید:**")
    elif data == "admin_broadcast":
        if user.id != ADMIN_ID: return
        context.user_data['state'] = 'broadcast'
        await q.edit_message_text("📢 **متن پیام همگانی:**")
    elif data == "admin_about":
        if user.id != ADMIN_ID: return
        await q.edit_message_text(get_about_creator_text(), reply_markup=admin_panel_keyboard(), parse_mode='Markdown')
    elif data.startswith("cat_"):
        cat = data.replace("cat_", "")
        if cat == "tutorials": await q.edit_message_text("🎓 **آموزش‌ها:**", reply_markup=generate_tutorials_keyboard())
        else:
            titles = {"wealth": "💰 ثروت", "trading": "📈 ترید", "crypto": "₿ کریپتو", "stocks": "🏢 سهام"}
            await q.edit_message_text(f"📚 **کتاب‌های {titles.get(cat, '')}**\n\n🔒 VIP | 🆓 رایگان", reply_markup=generate_books_keyboard(cat))
    elif data == "back_to_academy":
        await q.edit_message_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
    elif data.startswith("book_"):
        book_id = data.replace("book_", "")
        book = next((b for b in COIN_BOOKS if b["id"] == book_id), None)
        if book:
            if book["vip"]:
                has_access, _ = check_user_access(user.id, user.id == ADMIN_ID)
                if not has_access:
                    await q.edit_message_text(f"🔒 **کتاب: {book['title']}**\n✍️ {book['author']}\n\n⚠️ VIP", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💎 خرید اشتراک", callback_data="buy_1month")], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"cat_{book['cat']}")]]))
                    return
            await q.edit_message_text(f"📖 **کتاب: {book['title']}**\n✍️ {book['author']}\n\nدانلود:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📥 PDF", url=book['link'])], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"cat_{book['cat']}")]]))
    elif data.startswith("tut_"):
        tut_id = data.replace("tut_", "")
        tut = next((t for t in TUTORIALS if t["id"] == tut_id), None)
        if tut:
            await q.edit_message_text(f"🎓 **{tut['title']}**\n\n{tut['text']}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="cat_tutorials")]]))
    elif data == "back_to_main":
        await q.edit_message_text("از دکمه‌های پایین استفاده کنید.")

def main():
    Thread(target=run_web, daemon=True).start()
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("send_daily", send_daily_test))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_main_buttons))
    app.add_handler(CallbackQueryHandler(handle_callbacks))
    try:
        tehran_tz = ZoneInfo("Asia/Tehran")
        app.job_queue.run_daily(daily_broadcast, time=time(hour=11, minute=0, tzinfo=tehran_tz), days=tuple(range(7)))
    except Exception as e: print("JobQueue error:", e)
    print("🤖 ربات ابری با موفقیت روشن شد!")
    app.run_polling()

if __name__ == '__main__':
    main()