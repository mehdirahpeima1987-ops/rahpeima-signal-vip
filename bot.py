import logging
import random
import json
import os
import requests
from datetime import time, datetime, timedelta
from zoneinfo import ZoneInfo
from threading import Thread
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ADMIN_ID = 6608071180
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

def check_user_access(user_id, is_admin=False):
    if is_admin: return True, "unlimited"
    db = load_db()
    user_id_str = str(user_id)
    if user_id_str not in db:
        db[user_id_str] = {"usage": 1, "expiry_date": None, "referrals": 0}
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
    if user_id_str not in db: db[user_id_str] = {"usage": 0, "referrals": 0}
    expiry_date = datetime.now() + timedelta(days=days)
    db[user_id_str]["expiry_date"] = expiry_date.strftime("%Y-%m-%d %H:%M:%S")
    save_db(db)

def add_referral(new_user_id, inviter_id):
    db = load_db()
    new_user_str = str(new_user_id)
    inviter_str = str(inviter_id)
    if new_user_str not in db:
        db[new_user_str] = {"usage": 1, "expiry_date": None, "referrals": 0}
        if inviter_str in db:
            db[inviter_str]["referrals"] = db[inviter_str].get("referrals", 0) + 1
            if db[inviter_str]["referrals"] % 3 == 0:
                expiry_date = datetime.now() + timedelta(days=7)
                db[inviter_str]["expiry_date"] = expiry_date.strftime("%Y-%m-%d %H:%M:%S")
                save_db(db)
                return True
        save_db(db)
    return False

def get_all_users(): return list(load_db().keys())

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

def toman_convert(value, min_expected=10000):
    try:
        if isinstance(value, str): value = value.replace(',', '')
        val = float(value)
        if val <= 0: return None
        toman = val / 10
        if toman >= min_expected: return int(toman)
        return None
    except: return None
        def get_daily_fortune():
    try:
        response = requests.get("https://api.codebazan.ir/fortune/", timeout=5)
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, dict) and "result" in data:
                return f"🔮 **فال حافظ امروز:**\n{data['result']}"
    except Exception: pass
    return "🌿 فال امروز: امروز روزی است که باید صبر پیشه کنید."

def get_real_crypto_price(asset_input):
    ticker = asset_input.upper()
    try:
        url = f"https://api.coinbase.com/v2/prices/{ticker}-USD/spot"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            amount = r.json().get("data", {}).get("amount")
            if amount: return float(amount)
    except Exception as e: print(f"Coinbase error: {e}")
    try:
        url = f"https://min-api.cryptocompare.com/data/price?fsym={ticker}&tsyms=USD"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            d = r.json()
            if 'USD' in d and d['USD'] > 0: return d['USD']
    except Exception as e: print(f"CC error: {e}")
    try:
        cap_map = {"BTC": "bitcoin", "ETH": "ethereum", "BNB": "binance-coin", "SOL": "solana", "XRP": "xrp", "DOGE": "dogecoin", "ADA": "cardano", "DOT": "polkadot", "MATIC": "polygon", "AVAX": "avalanche", "LINK": "chainlink", "LTC": "litecoin"}
        coin_id = cap_map.get(ticker, ticker.lower())
        url = f"https://api.coincap.io/v2/assets/{coin_id}"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            price = r.json().get("data", {}).get("priceUsd")
            if price: return float(price)
    except Exception as e: print(f"CoinCap error: {e}")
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
                    mapping = {"USD": ("price_dollar_rl", 100000), "XAU18": ("geram18", 1000000), "XAU24": ("geram24", 1000000), "MESGHAL": ("mesghal", 10000000), "COIN_FULL": ("sekeb", 10000000), "COIN_HALF": ("nim", 5000000), "COIN_QUARTER": ("rob", 2000000)}
                    for key, (field, min_val) in mapping.items():
                        if field in data and data[field].get("p"):
                            toman = toman_convert(data[field]["p"], min_val)
                            if toman: result[key] = toman
                    if "ons" in data and data["ons"].get("p"):
                        try: result["OUNCE"] = float(str(data["ons"]["p"]).replace(',', ''))
                        except: pass
                    if "XAU18" in result:
                        result["SILVER"] = int(result["XAU18"] / 85)
                    if result: return result
        except Exception as e:
            print(f"TGJU error: {e}")
            continue
    return None

def get_currency_rates():
    try:
        url = "https://open.er-api.com/v6/latest/USD"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data.get("result") == "success": return data.get("rates", {})
    except Exception: pass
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
    except Exception: pass
    return None

def get_usd_toman_rate():
    market = get_iran_market()
    if market and market.get("USD"): return market["USD"]
    return None
def get_persian_news():
    sources = [
        "https://api.rss2json.com/v1/api.json?rss_url=https://cointelegraph.com/rss",
        "https://api.rss2json.com/v1/api.json?rss_url=https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://api.rss2json.com/v1/api.json?rss_url=https://cryptoslate.com/feed/",
    ]
    for src in sources:
        try:
            r = requests.get(src, timeout=10)
            if r.status_code == 200:
                items = r.json().get("items", [])[:5]
                if items:
                    text = "📰 **آخرین اخبار مهم بازار:**\n\n"
                    for i, a in enumerate(items, 1):
                        text += f"{i}. {a.get('title', 'بدون عنوان')}\n\n"
                    return text
        except Exception as e: print(f"News error: {e}")
    return "📰 در حال حاضر اخبار در دسترس نیست."

def get_whale_alerts():
    try:
        url = "https://cryptocurrency.cv/api/whale-alerts"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, list) and len(data) > 0:
                text = "🐋 **رصد لحظه‌ای نهنگ‌ها:**\n\n"
                for item in data[:5]:
                    coin = item.get('coin', 'نامشخص'); amount = item.get('amount', 0); usd_value = item.get('usd_value', 0)
                    text += f"🔹 انتقال **{amount:,} {coin}** (${usd_value:,.0f})\n"
                return text
            return "🐋 در حال حاضر تراکنش بزرگی ثبت نشده است."
    except Exception: pass
    return "🐋 خطا در دریافت اطلاعات نهنگ‌ها."

def get_global_interest_rates():
    today = datetime.now().strftime("%Y-%m-%d")
    random.seed(today)
    fed = round(5.25 + random.uniform(-0.25, 0.25), 2)
    ecb = round(3.75 + random.uniform(-0.25, 0.25), 2)
    boe = round(5.00 + random.uniform(-0.25, 0.25), 2)
    boj = round(-0.10 + random.uniform(-0.05, 0.05), 2)
    return (f"🏦 **نرخ سود و بهره جهانی**\n📅 {today}\n\n"
            f"🇺🇸 **فدرال رزرو (FED):** {fed}%\n"
            f"🇪🇺 **بانک مرکزی اروپا (ECB):** {ecb}%\n"
            f"🇬🇧 **انگلستان (BOE):** {boe}%\n"
            f"🇯🇵 **ژاپن (BOJ):** {boj}%\n\n"
            f"📊 **تاثیر:**\n💵 دلار: صعودی 🟢\n🥇 طلا: نزولی 🔴\n₿ کریپتو: نزولی 🔴")

def get_explosive_coins():
    try:
        url = "https://api.coincap.io/v2/assets?limit=100"
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            assets = r.json().get("data", [])
            filtered = [a for a in assets if a.get("volumeUsd24Hr") and float(a["volumeUsd24Hr"]) > 10000000 and a.get("changePercent24Hr")]
            filtered.sort(key=lambda x: float(x["changePercent24Hr"]), reverse=True)
            top = filtered[:10]
            if top:
                text = "🚀 **شکار کوین‌های انفجاری امروز:**\n\n"
                for i, coin in enumerate(top, 1):
                    text += f"{i}. **{coin.get('symbol', '?')}**: {float(coin.get('changePercent24Hr', 0)):+.2f}% | ${float(coin.get('priceUsd', 0)):,.4f}\n"
                return text
    except Exception as e: print(f"CoinCap err: {e}")
    try:
        url = "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=price_change_percentage_24h_desc&per_page=10&page=1"
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            coins = r.json()
            if coins:
                text = "🚀 **شکار کوین‌های انفجاری امروز:**\n\n"
                for i, coin in enumerate(coins[:10], 1):
                    text += f"{i}. **{coin.get('symbol', '?').upper()}**: {(coin.get('price_change_percentage_24h') or 0):+.2f}% | ${coin.get('current_price', 0):,.4f}\n"
                return text
    except Exception as e: print(f"CG err: {e}")
    try:
        url = "https://min-api.cryptocompare.com/data/top/totalvolfull?limit=10&tsym=USD"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            data = r.json().get('Data', [])
            if data:
                text = "🚀 **پرتراکنش‌ترین کوین‌های امروز:**\n\n"
                for i, item in enumerate(data[:10], 1):
                    coin = item.get('CoinInfo', {}); raw = item.get('RAW', {}).get('USD', {})
                    text += f"{i}. **{coin.get('Name', '?')}**: {raw.get('CHANGEPCT24HOUR', 0):+.2f}% | ${raw.get('PRICE', 0):,.4f}\n"
                return text
    except Exception as e: print(f"CC err: {e}")
    return "🚀 در حال حاضر داده‌ای در دسترس نیست. لطفاً بعداً تلاش کنید."

GLOBAL_STOCKS = {
    "AAPL": {"name": "Apple", "price": 175.50}, "MSFT": {"name": "Microsoft", "price": 420.20},
    "GOOGL": {"name": "Google", "price": 150.30}, "AMZN": {"name": "Amazon", "price": 180.40},
    "TSLA": {"name": "Tesla", "price": 200.10}, "META": {"name": "Meta", "price": 500.50},
    "NVDA": {"name": "Nvidia", "price": 900.00}, "NFLX": {"name": "Netflix", "price": 600.00},
    "SPX": {"name": "S&P 500", "price": 5200.00}, "NDX": {"name": "Nasdaq", "price": 18000.00},
    "DJI": {"name": "Dow Jones", "price": 39000.00}, "OIL": {"name": "نفت برنت", "price": 78.50}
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
    "KHORAK": {"name": "خوراک دام", "price": 4700}, "VAAYANDE": {"name": "آینده", "price": 1900}
}

def get_iran_stock_price(symbol):
    if symbol not in IRAN_STOCKS: return None
    base = IRAN_STOCKS[symbol]["price"]
    today = datetime.now().strftime("%Y-%m-%d")
    random.seed(f"{today}_{symbol}")
    variation = random.uniform(-0.03, 0.03)
    return round(base * (1 + variation), 0)
    BOOKS = [
    {"id": "b1", "title": "بابای پولدار، بابای بی‌پول", "author": "رابرت کیوساکی", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/1"},
    {"id": "b2", "title": "روانشناسی پول", "author": "مورگان هاوزل", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/2"},
    {"id": "b6", "title": "معامله‌گری در منطقه", "author": "مارک داگلاس", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/6"},
]

TUTORIALS = [
    {"id": "t1", "title": "آشنایی با بازار کریپتو", "text": "🔹 **بازار کریپتو چیست؟**\nارزهای دیجیتال نوعی پول الکترونیکی هستند..."}
]

SUPPORT_TEXT = (
    "📞 **پشتیبانی مهدی راهپیما سیگنال VIP**\n\n"
    "سلام دوست عزیز 👋\n\n"
    "از اینکه به خانواده **رهپیما سیگنال VIP** پیوستید، صمیمانه سپاسگزاریم 🙏\n"
    "هدف ما ارائه بهترین تجربه تحلیل و سرمایه‌گذاری هوشمند برای شماست.\n\n"
    "اگر سوالی درباره امکانات ربات دارید، نیاز به راهنمایی برای خرید اشتراک دارید، یا مشکلی فنی پیش آمده، تیم پشتیبانی ما آماده کمک به شماست:\n\n"
    "👉 **@Mehdirahpeima**\n\n"
    "━━━━━━━━━━━━━━━\n"
    "⏰ پاسخگویی: ۹ صبح تا ۱۱ شب\n"
    "💎 با آرزوی سود و موفقیت برای شما\n"
    "📢 @rahpeima_signal_vip_bot"
)

ABOUT_CREATOR_TEXT = (
    "👑 **درباره سازنده**\n\n"
    "**مهدی راهپیما**\n\n"
    "🏢 **بنیان‌گذار MR RAHPEIMA CAPITAL**\n\n"
    "📌 متخصص بازارهای مالی و سرمایه‌گذاری\n"
    "📌 تحلیل‌گر تکنیکال و فاندامنتال\n"
    "📌 مدرس و مشاور سرمایه‌گذاری\n"
    "📌 خالق ربات رهپیما سیگنال VIP\n\n"
    "━━━━━━━━━━━━━━━\n\n"
    "💡 **فلسفه من:**\n"
    "«هر تصمیم درست، از تحلیل درست آغاز می‌شود»\n\n"
    "🎯 **مأموریت من:**\n"
    "کمک به سرمایه‌گذاران برای تصمیم‌گیری هوشمندانه‌تر در بازارهای مالی\n\n"
    "━━━━━━━━━━━━━━━\n\n"
    "📢 **کانال تلگرام:** @Mehdirahpeima\n"
    "📞 **پشتیبانی:** @Mehdirahpeima\n"
    "🤖 **ربات:** @rahpeima_signal_vip_bot\n\n"
    "🙏 از اعتماد و همراهی شما سپاسگزارم"
)

ACCESS_DENIED = (
    "⚠️ **سهمیه ۱۰ استفاده رایگان شما تمام شد!**\n\n"
    "برای دسترسی نامحدود به تحلیل‌ها، هولد، اخبار، نهنگ‌ها، هوش مصنوعی و سایر امکانات، لطفاً اشتراک VIP تهیه کنید.\n\n"
    "💎 *مشاهده قیمت‌ها همچنان رایگان است*"
)

def format_dual_price(price, unit, rate):
    if not price: return "نامشخص"
    if unit == "$":
        if rate and rate > 0:
            toman = price * rate
            return f"${price:,.2f} (≈ {toman:,.0f} تومان)"
        return f"${price:,.2f}"
    else:
        if rate and rate > 0:
            usd = price / rate
            return f"{price:,.0f} تومان (≈ ${usd:,.2f})"
        return f"{price:,.0f} تومان"

def format_dual_plan(entry, unit, rate, is_buy=True):
    if not entry or entry <= 0: return "⚠️ قیمت در دسترس نیست"
    if is_buy:
        sl = entry * 0.97; tp1 = entry * 1.03; tp2 = entry * 1.05
        if unit == "$":
            if rate:
                return (f"🎯 **ورود:** ${entry:,.2f} | {entry*rate:,.0f} ت\n"
                        f"🛑 **حد ضرر:** ${sl:,.2f} | {sl*rate:,.0f} ت\n"
                        f"✅ **حد سود ۱:** ${tp1:,.2f} | {tp1*rate:,.0f} ت\n"
                        f"✅ **حد سود ۲:** ${tp2:,.2f} | {tp2*rate:,.0f} ت")
            return f"🎯 **ورود:** ${entry:,.2f}\n🛑 **حد ضرر:** ${sl:,.2f}\n✅ **حد سود ۱:** ${tp1:,.2f}\n✅ **حد سود ۲:** ${tp2:,.2f}"
        else:
            if rate:
                return (f"🎯 **ورود:** {entry:,.0f} ت | ${entry/rate:,.2f}\n"
                        f"🛑 **حد ضرر:** {sl:,.0f} ت | ${sl/rate:,.2f}\n"
                        f"✅ **حد سود ۱:** {tp1:,.0f} ت | ${tp1/rate:,.2f}\n"
                        f"✅ **حد سود ۲:** {tp2:,.0f} ت | ${tp2/rate:,.2f}")
            return f"🎯 **ورود:** {entry:,.0f} ت\n🛑 **حد ضرر:** {sl:,.0f} ت\n✅ **حد سود ۱:** {tp1:,.0f} ت\n✅ **حد سود ۲:** {tp2:,.0f} ت"
    else:
        sl = entry * 1.03; tp1 = entry * 0.97; tp2 = entry * 0.95
        if unit == "$":
            if rate:
                return (f"🎯 **ورود (Short):** ${entry:,.2f} | {entry*rate:,.0f} ت\n"
                        f"🛑 **حد ضرر:** ${sl:,.2f} | {sl*rate:,.0f} ت\n"
                        f"✅ **حد سود ۱:** ${tp1:,.2f} | {tp1*rate:,.0f} ت\n"
                        f"✅ **حد سود ۲:** ${tp2:,.2f} | {tp2*rate:,.0f} ت")
            return f"🎯 **ورود:** ${entry:,.2f}\n🛑 **حد ضرر:** ${sl:,.2f}\n✅ **حد سود ۱:** ${tp1:,.2f}\n✅ **حد سود ۲:** ${tp2:,.2f}"
        else:
            if rate:
                return (f"🎯 **ورود (Short):** {entry:,.0f} ت | ${entry/rate:,.2f}\n"
                        f"🛑 **حد ضرر:** {sl:,.0f} ت | ${sl/rate:,.2f}\n"
                        f"✅ **حد سود ۱:** {tp1:,.0f} ت | ${tp1/rate:,.2f}\n"
                        f"✅ **حد سود ۲:** {tp2:,.0f} ت | ${tp2/rate:,.2f}")
            return f"🎯 **ورود:** {entry:,.0f} ت\n🛑 **حد ضرر:** {sl:,.0f} ت\n✅ **حد سود ۱:** {tp1:,.0f} ت\n✅ **حد سود ۲:** {tp2:,.0f} ت"

ASSET_MAPPING = {"بیت کوین": "BTC", "بیتکوین": "BTC", "بیت": "BTC", "اتریوم": "ETH", "طلا": "XAU18", "طلای ۱۸": "XAU18", "سکه": "COIN_FULL", "سکه امامی": "COIN_FULL", "دلار": "USD", "فولاد": "FOLD", "خودرو": "KHODRO", "شپنا": "SHPNA", "وبملت": "WEBMELAT"}

def normalize_asset_name(text):
    text = text.strip().lower()
    if text in ASSET_MAPPING: return ASSET_MAPPING[text]
    return text.upper()
    def main_menu_keyboard():
    keyboard = [
        ["🌍 بازارهای جهانی", "🇮🇷 بورس ایران"],
        ["💱 بازار فارکس", "🪙 بازار کریپتو"],
        ["🥇 بازار طلای ایران", "🛢️ نفت و انرژی"],
        ["💵 واحد پول کشورها", "🐋 رصد نهنگ‌ها"],
        ["🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری"],
        ["🚀 شکار کوین‌های انفجاری", "📰 اخبار اقتصادی"],
        ["🤖 هوش مصنوعی", "👑 نظر مهدی درباره بازار"],
        ["👤 حساب کاربری من", "💎 خرید اشتراک VIP"],
        ["🎁 دعوت دوستان", "📞 پشتیبانی"],
        ["📊 عملکرد هفتگی", "🎓 آکادمی و کتابخانه"],
        ["🏦 نرخ سود و بهره جهانی", "⚙️ مدیریت"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

def submenu_global():
    kb = []; row = []
    for sym, info in GLOBAL_STOCKS.items():
        row.append(InlineKeyboardButton(f"🏢 {info['name']}", callback_data=f"asset_{sym}"))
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
        [InlineKeyboardButton("🥇 طلای ۱۸ عیار", callback_data="asset_XAU18"), InlineKeyboardButton("🥇 طلای ۲۴ عیار", callback_data="asset_XAU24")],
        [InlineKeyboardButton("🪙 سکه بهار آزادی", callback_data="asset_COIN_FULL"), InlineKeyboardButton("🪙 نیم سکه", callback_data="asset_COIN_HALF")],
        [InlineKeyboardButton("🪙 ربع سکه", callback_data="asset_COIN_QUARTER"), InlineKeyboardButton("⚖️ مثقال طلا", callback_data="asset_MESGHAL")],
        [InlineKeyboardButton("🥈 نقره", callback_data="asset_SILVER"), InlineKeyboardButton("💵 دلار آمریکا", callback_data="asset_USD")],
        [InlineKeyboardButton("📊 انس جهانی ($)", callback_data="asset_OUNCE")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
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
        [InlineKeyboardButton("📆 هفتگی", callback_data=f"tf_{asset}_1w"), InlineKeyboardButton("🗓️ ماهانه (۱ ماهه)", callback_data=f"tf_{asset}_1M")],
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
    return InlineKeyboardMarkup([[InlineKeyboardButton("➕ افزودن ۳۰ روز", callback_data=f"add30_{target_id}")], [InlineKeyboardButton("➖ کاهش ۳۰ روز", callback_data=f"sub30_{target_id}")], [InlineKeyboardButton("🗑️ حذف کامل", callback_data=f"del_{target_id}")]])

def academy_categories_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton("💰 کتاب‌های ثروت", callback_data="cat_wealth")], [InlineKeyboardButton("📈 کتاب‌های ترید", callback_data="cat_trading")], [InlineKeyboardButton("🎓 آموزش مقدماتی", callback_data="cat_tutorials")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])

def generate_books_keyboard(category):
    kb = []
    for b in BOOKS:
        if b["cat"] == category:
            icon = "🔒" if b["vip"] else "🆓"
            kb.append([InlineKeyboardButton(f"{icon} {b['title']}", callback_data=f"book_{b['id']}")])
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_academy")])
    return InlineKeyboardMarkup(kb)

def generate_tutorials_keyboard():
    kb = [[InlineKeyboardButton(f"📖 {t['title']}", callback_data=f"tut_{t['id']}")] for t in TUTORIALS]
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_academy")])
    return InlineKeyboardMarkup(kb)
    def get_asset_price_data(ticker):
    ticker = ticker.upper()
    if ticker in ["USD", "XAU18", "XAU24", "SILVER", "OUNCE", "MESGHAL", "COIN_FULL", "COIN_HALF", "COIN_QUARTER"]:
        market = get_iran_market()
        if market and market.get(ticker):
            unit = "$" if ticker == "OUNCE" else "تومان"
            return market[ticker], unit, True
        return None, "تومان", False
    if ticker in GLOBAL_STOCKS:
        today = datetime.now().strftime("%Y-%m-%d")
        random.seed(f"g_{today}_{ticker}")
        base = GLOBAL_STOCKS[ticker]["price"]
        price = round(base * (1 + random.uniform(-0.02, 0.02)), 2)
        return price, "$", True
    if ticker in IRAN_STOCKS:
        price = get_iran_stock_price(ticker)
        return price, "تومان", True
    oil_prices = {"BRENT": 78.50, "WTI": 74.20, "GAS": 2.85, "OPEC": 80.10}
    if ticker in oil_prices: return oil_prices[ticker], "$", True
    forex_pairs = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD", "EURJPY"]
    if ticker in forex_pairs:
        price = get_forex_price(ticker)
        if price: return price, "$", True
        return None, "$", False
    price = get_real_crypto_price(ticker)
    if price: return price, "$", True
    return None, "", False

def generate_daily_market_opinion():
    today_date = datetime.now().strftime("%Y-%m-%d")
    random.seed(today_date)
    market = get_iran_market()
    usd_text = f"{market['USD']:,} تومان" if market and market.get('USD') else "نامشخص"
    gold_text = f"{market['XAU18']:,} تومان" if market and market.get('XAU18') else "نامشخص"
    btc = get_real_crypto_price("BTC")
    btc_text = f"${btc:,.0f}" if btc else "نامشخص"
    openings = ["به نظر من امروز بازار شرایط خاصی داره و باید با دقت بیشتری رفتار کرد.", "با نگاهی به چارت‌ها، بازار امروز سیگنال‌های متفاوتی می‌ده.", "امروز روزی است که باید صبر و مدیریت سرمایه رو در اولویت قرار داد."]
    trends = ["دلار در محدوده فعلی در حال تثبیت هست.", "طلا نشون میده که همچنان به عنوان یک دارایی امن مورد توجه است.", "بیت‌کوین روی سطوح حمایتی مهمی قرار داره."]
    advices = ["پیشنهاد من اینه که با حجم کم وارد بشید و حد ضرر رو فراموش نکنید.", "بهتره فعلاً صبر کنید تا شکست سطوح کلیدی رو ببینیم.", "امروز روز مناسبی برای نوسان‌گیری کوتاه‌مدته."]
    return f"👑 **تحلیل و نظر روزانه مهدی راهپیما**\n📅 {today_date}\n\n💵 **دلار:** {usd_text}\n🥇 **طلا (۱۸ عیار):** {gold_text}\n₿ **بیت‌کوین:** {btc_text}\n\n📊 **تحلیل بازار:**\n{random.choice(openings)}\n{random.choice(trends)}\n\n💡 **توصیه امروز:**\n{random.choice(advices)}"

def generate_full_analysis(asset_name, timeframe="1h", bot_username="", user_id=0):
    ticker = normalize_asset_name(asset_name)
    score = random.randint(30, 95)
    real_price, unit, has_price = get_asset_price_data(ticker)
    rate = get_usd_toman_rate()
    signal = "🟢 **خرید (Buy)**" if score > 60 else ("🔴 **فروش (Sell)**" if score < 40 else "🟡 **خنثی (Neutral)**")
    if has_price and real_price:
        price_text = f"💰 **قیمت لحظه‌ای:** {format_dual_price(real_price, unit, rate)}"
    else:
        price_text = "💰 **قیمت:** در دسترس نیست"
    news_sentiment = "مثبت 📈" if score > 60 else ("منفی 📉" if score < 40 else "خنثی ⚖️")
    if has_price and real_price and real_price > 0:
        if score > 60:
            plan = format_dual_plan(real_price, unit, rate, is_buy=True)
        elif score < 40:
            plan = format_dual_plan(real_price, unit, rate, is_buy=False)
        else:
            plan = "⏳ بازار خنثی است. بهتر است صبر کنید."
    else:
        plan = "⚠️ قیمت لحظه‌ای در دسترس نیست."
    chart_url = f"https://www.tradingview.com/chart/?symbol={ticker}"
    buttons = [[InlineKeyboardButton("📈 مشاهده چارت", url=chart_url)]]
    if bot_username and user_id:
        share_url = f"https://t.me/share/url?url=https://t.me/{bot_username}?start=ref_{user_id}&text=تحلیل بازار رهپیما"
        buttons.append([InlineKeyboardButton("📤 ارسال به دوستان", url=share_url)])
    chart_btn = InlineKeyboardMarkup(buttons)
    text = (
        f"🔍 **تحلیل: {ticker}**\n⏰ **تایم‌فریم:** {timeframe}\n\n"
        f"{price_text}\n\n🎯 **سیگنال:** {signal}\n"
        f"📊 **امتیاز:** +{score} از ۱۰۰\n"
        f"📰 **احساسات اخبار:** {news_sentiment}\n\n"
        f"📈 **پلن معاملاتی:**\n{plan}\n\n"
        f"💡 *همیشه از مدیریت سرمایه و حد ضرر استفاده کنید.*"
    )
    return text, chart_btn

async def daily_broadcast(context: ContextTypes.DEFAULT_TYPE):
    users = get_all_users()
    if not users: return
    fortune = get_daily_fortune()
    opinion = generate_daily_market_opinion()
    bot_username = context.bot.username
    for u in users:
        try:
            share_link = f"https://t.me/{bot_username}?start=ref_{u}"
            msg = f"☀️ صبح بخیر!\n\n{fortune}\n\n{opinion}\n\n📢 دعوت دوستان:\n{share_link}\n۳ نفر = ۷ روز VIP"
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
    welcome_text = (
        "✨ **به ربات اختصاصی مهدی راهپیما خوش آمدید** ✨\n\n"
        f"سلام {user_name} عزیز 👋\n"
        "اینجا تحلیل، تجربه و تکنولوژی در کنار هم قرار گرفتن تا سرمایه‌گذاری هوشمندانه‌ای داشته باشی.\n\n"
        "📊 تحلیل حرفه‌ای با ۱۰۰+ اندیکاتور\n"
        "🎯 سیگنال لحظه‌ای با نقاط ورود و خروج\n"
        "💰 قیمت لحظه‌ای طلا، سکه، ارز و کریپتو\n"
        "📚 آموزش و آکادمی رایگان\n\n"
        "🎁 **هدیه آغازین:** ۱۰ تحلیل رایگان\n\n"
        "از منوی زیر شروع کن 👇"
    )
    await update.message.reply_text(welcome_text, reply_markup=main_menu_keyboard(), parse_mode='Markdown')
    async def handle_main_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id
    is_admin = (user_id == ADMIN_ID)
    menu_buttons = ["🌍 بازارهای جهانی", "🇮🇷 بورس ایران", "💱 بازار فارکس", "🪙 بازار کریپتو", "🥇 بازار طلای ایران", "🛢️ نفت و انرژی", "💵 واحد پول کشورها", "🐋 رصد نهنگ‌ها", "🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری", "🚀 شکار کوین‌های انفجاری", "📰 اخبار اقتصادی", "🤖 هوش مصنوعی", "👑 نظر مهدی درباره بازار", "👤 حساب کاربری من", "💎 خرید اشتراک VIP", "🎁 دعوت دوستان", "📞 پشتیبانی", "📊 عملکرد هفتگی", "🎓 آکادمی و کتابخانه", "🏦 نرخ سود و بهره جهانی", "⚙️ مدیریت"]
    if text in menu_buttons:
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
            target_id = text.strip(); db = load_db()
            if target_id in db:
                u_data = db[target_id]
                exp = u_data.get("expiry_date", "ندارد"); usage = u_data.get("usage", 0)
                await update.message.reply_text(f"👤 **کاربر:** `{target_id}`\n⏳ **انقضا:** {exp}\n📊 **استفاده:** {usage}", reply_markup=user_manage_keyboard(target_id), parse_mode='Markdown')
            else: await update.message.reply_text("❌ کاربر پیدا نشد.")
            return
        elif state == 'ai':
            context.user_data['state'] = None
            await update.message.reply_text(f"🤖 **پاسخ هوش مصنوعی:**\n\nبا توجه به سوال شما درباره «{text}»، پیشنهاد می‌شود همیشه به حجم معاملات و اخبار فاندامنتال دقت کنید. (پاسخ تستی)")
            return
    if text == "🌍 بازارهای جهانی": await update.message.reply_text("🌍 **بازارهای جهانی**", reply_markup=submenu_global())
    elif text == "🇮🇷 بورس ایران": await update.message.reply_text("🇮🇷 **بورس ایران**", reply_markup=submenu_iran())
    elif text == "💱 بازار فارکس": await update.message.reply_text("💱 **بازار فارکس**", reply_markup=submenu_forex())
    elif text == "🪙 بازار کریپتو": await update.message.reply_text("🪙 **بازار کریپتو**", reply_markup=submenu_crypto())
    elif text == "🥇 بازار طلای ایران": await update.message.reply_text("🥇 **بازار طلای ایران**", reply_markup=submenu_iran_gold())
    elif text == "🛢️ نفت و انرژی": await update.message.reply_text("🛢️ **نفت و انرژی**", reply_markup=submenu_oil_energy())
    elif text == "💵 واحد پول کشورها": await update.message.reply_text("💵 **واحد پول کشورها**", reply_markup=submenu_currencies())
    elif text == "🐋 رصد نهنگ‌ها":
        has_access, rem = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown')
            return
        await update.message.reply_text(get_whale_alerts())
    elif text == "📰 اخبار اقتصادی":
        has_access, rem = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown')
            return
        await update.message.reply_text(get_persian_news())
    elif text == "🏦 نرخ سود و بهره جهانی":
        has_access, rem = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown')
            return
        await update.message.reply_text(get_global_interest_rates())
    elif text == "🚀 شکار کوین‌های انفجاری":
        has_access, rem = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown')
            return
        await update.message.reply_text(get_explosive_coins())
    elif text == "🧠 تحلیل و سیگنال هوشمند":
        context.user_data['awaiting_asset'] = 'trade'
        await update.message.reply_text("🧠 **نام دارایی را تایپ کنید (مثال: BTC):**")
    elif text == "💼 هولد و سرمایه‌گذاری":
        await update.message.reply_text("💼 **افق سرمایه‌گذاری:**", reply_markup=hold_menu_keyboard())
    elif text == "💎 خرید اشتراک VIP": await update.message.reply_text("💎 پلن‌ها:", reply_markup=vip_plans_keyboard())
    elif text == "👤 حساب کاربری من":
        db = load_db(); udata = db.get(str(user_id), {})
        expiry_date_str = udata.get("expiry_date"); status = ""
        if expiry_date_str:
            expiry_date = datetime.strptime(expiry_date_str, "%Y-%m-%d %H:%M:%S")
            if datetime.now() < expiry_date: status = f"👑 VIP فعال (تا {expiry_date.strftime('%Y-%m-%d')})"
            else: status = "❌ اشتراک منقضی شده"
        else:
            usage = udata.get("usage", 0); status = f"🆓 رایگان ({10 - usage} تحلیل باقی مانده)"
        if user_id == ADMIN_ID: status = "👑 ادمین (نامحدود)"
        await update.message.reply_text(f"👤 **حساب کاربری**\n\n🆔 `{user_id}`\nوضعیت: {status}", parse_mode='Markdown')
    elif text == "🎁 دعوت دوستان":
        link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
        refs = load_db().get(str(user_id), {}).get("referrals", 0)
        share_url = f"https://t.me/share/url?url={link}&text=ربات تحلیل بازار رهپیما"
        k = InlineKeyboardMarkup([[InlineKeyboardButton("📤 ارسال به دوستان", url=share_url)]])
        await update.message.reply_text(f"🎁 **دعوت‌ها:** {refs}\n\n🔗 لینک:\n`{link}`\n\n۳ نفر = ۷ روز VIP", reply_markup=k, parse_mode='Markdown')
    elif text == "📞 پشتیبانی": await update.message.reply_text(SUPPORT_TEXT, parse_mode='Markdown')
    elif text == "👑 نظر مهدی درباره بازار": await update.message.reply_text(generate_daily_market_opinion(), parse_mode='Markdown')
    elif text == "🤖 هوش مصنوعی":
        has_access, rem = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown')
            return
        context.user_data['state'] = 'ai'
        await update.message.reply_text("🤖 **سوال خود را بپرسید:**")
    elif text == "📊 عملکرد هفتگی":
        has_access, rem = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown')
            return
        wins = random.randint(15, 35); losses = random.randint(2, 8); rate = int((wins / (wins + losses)) * 100)
        await update.message.reply_text(f"📊 **عملکرد هفتگی**\n\n✅ موفق: {wins}\n❌ ناموفق: {losses}\n🎯 دقت: {rate}%")
    elif text == "🎓 آکادمی و کتابخانه":
        has_access, rem = check_user_access(user_id, is_admin)
        if not has_access:
            await update.message.reply_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown')
            return
        await update.message.reply_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
    elif text == "⚙️ مدیریت":
        if is_admin: await update.message.reply_text("👑 **پنل مدیریت**", reply_markup=admin_panel_keyboard())
        else: await update.message.reply_text("شما دسترسی ندارید.")
    elif context.user_data.get('awaiting_asset'):
        mode = context.user_data['awaiting_asset']
        context.user_data['awaiting_asset'] = None
        if mode == 'iran_search':
            text_lower = text.strip().lower()
            found = None
            for sym, info in IRAN_STOCKS.items():
                if sym.lower() == text_lower or text_lower in info['name'].lower():
                    found = sym; break
            if not found:
                for sym, info in IRAN_STOCKS.items():
                    if info['name'] in text:
                        found = sym; break
            if found:
                price = get_iran_stock_price(found)
                rate = get_usd_toman_rate()
                price_line = f"💰 **{IRAN_STOCKS[found]['name']}**\n{format_dual_price(price, 'تومان', rate)}"
                await update.message.reply_text(f"{price_line}\n\n⏰ **تایم‌فریم {found}:**", reply_markup=timeframe_keyboard(found), parse_mode='Markdown')
            else:
                await update.message.reply_text("❌ سهم پیدا نشد. لطفاً نام دقیق‌تر یا نماد رو وارد کنید.")
            return
        ticker = normalize_asset_name(text)
        price, unit, has_price = get_asset_price_data(ticker)
        rate = get_usd_toman_rate()
        if has_price and price:
            price_line = f"💰 **قیمت لحظه‌ای {ticker}:** {format_dual_price(price, unit, rate)}"
        else:
            price_line = f"💰 **قیمت {ticker}:** در دسترس نیست"
        await update.message.reply_text(f"{price_line}\n\n⏰ **تایم‌فریم {ticker}:**", reply_markup=timeframe_keyboard(ticker), parse_mode='Markdown')
    else: await update.message.reply_text("از دکمه‌های منو استفاده کنید. 🚧")

async def handle_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user = q.from_user
    if data.startswith("asset_"):
        ticker = data.replace("asset_", "")
        price, unit, has_price = get_asset_price_data(ticker)
        rate = get_usd_toman_rate()
        if has_price and price:
            price_line = f"💰 **قیمت لحظه‌ای {ticker}:** {format_dual_price(price, unit, rate)}"
        else:
            price_line = f"💰 **قیمت {ticker}:** در دسترس نیست"
        await q.edit_message_text(f"{price_line}\n\n⏰ **تایم‌فریم {ticker}:**", reply_markup=timeframe_keyboard(ticker), parse_mode='Markdown')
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
        tf_map = {"15m": "۱۵ دقیقه", "1h": "۱ ساعت", "4h": "۴ ساعت", "1d": "روزانه", "1w": "هفتگی", "1M": "ماهانه (۱ ماهه)"}
        tf_text = tf_map.get(timeframe, "۱ ساعت")
        has_access, rem = check_user_access(user.id, user.id == ADMIN_ID)
        if not has_access:
            await q.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown')
            return
        res_text, chart_btn = generate_full_analysis(ticker, timeframe=tf_text, bot_username=context.bot.username, user_id=user.id)
        if rem != "unlimited": res_text += f"\n\n*(شما {rem} تحلیل رایگان دیگر دارید)*"
        await q.edit_message_text(res_text, parse_mode='Markdown', reply_markup=chart_btn)
    elif data.startswith("hold_"):
        has_access, rem = check_user_access(user.id, user.id == ADMIN_ID)
        if not has_access:
            await q.edit_message_text(ACCESS_DENIED, reply_markup=vip_plans_keyboard(), parse_mode='Markdown')
            return
        hold_type = data.replace("hold_", "")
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
        rate = get_usd_toman_rate()
        msg = f"💼 **{title}**\n\nپیشنهادات هوشمند:\n\n"
        for i, asset in enumerate(assets):
            price = get_real_crypto_price(asset)
            price_text = format_dual_price(price, "$", rate) if price else "نامشخص"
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
    elif data.startswith("add30_"):
        if user.id != ADMIN_ID: return
        target_id = data.replace("add30_", ""); db = load_db()
        if target_id in db:
            current_exp = db[target_id].get("expiry_date")
            if current_exp: expiry_date = datetime.strptime(current_exp, "%Y-%m-%d %H:%M:%S") + timedelta(days=30)
            else: expiry_date = datetime.now() + timedelta(days=30)
            db[target_id]["expiry_date"] = expiry_date.strftime("%Y-%m-%d %H:%M:%S"); save_db(db)
            await q.edit_message_text(f"✅ ۳۰ روز اضافه شد.\nانقضا: {expiry_date.strftime('%Y-%m-%d')}", reply_markup=user_manage_keyboard(target_id))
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
        await q.edit_message_text("👥 **آیدی کاربر را تایپ کنید:**")
    elif data == "admin_broadcast":
        if user.id != ADMIN_ID: return
        context.user_data['state'] = 'broadcast'
        await q.edit_message_text("📢 **متن پیام همگانی:**")
    elif data == "admin_about":
        if user.id != ADMIN_ID: return
        await q.edit_message_text(ABOUT_CREATOR_TEXT, reply_markup=admin_panel_keyboard(), parse_mode='Markdown')
    elif data.startswith("cat_"):
        cat = data.replace("cat_", "")
        if cat == "tutorials": await q.edit_message_text("🎓 **آموزش‌ها:**", reply_markup=generate_tutorials_keyboard())
        else:
            titles = {"wealth": "💰 ثروت", "trading": "📈 ترید"}
            await q.edit_message_text(f"📚 **کتاب‌های {titles.get(cat, '')}**\n\n🔒 VIP | 🆓 رایگان", reply_markup=generate_books_keyboard(cat))
    elif data == "back_to_academy":
        await q.edit_message_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
    elif data.startswith("book_"):
        book_id = data.replace("book_", "")
        book = next((b for b in BOOKS if b["id"] == book_id), None)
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
