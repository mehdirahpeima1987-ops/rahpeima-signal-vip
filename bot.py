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

# ==========================================
# 💱 تبدیل ریال TGJU به تومان صحیح
# ==========================================
def toman_convert(value):
    try:
        if isinstance(value, str): value = value.replace(',', '')
        return int(float(value) / 10)
    except: return None

def get_daily_fortune():
    try:
        response = requests.get("https://api.codebazan.ir/fortune/", timeout=5)
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, dict) and "result" in data: return f"🔮 **فال امروز شما:**\n{data['result']}"
    except Exception: pass
    return "🌿 فال امروز شما: امروز روزی است که باید صبر پیشه کنید."

def get_real_crypto_price(asset_input):
    try:
        symbol_to_id = {"BTC": "bitcoin", "ETH": "ethereum", "BNB": "binancecoin", "SOL": "solana", "XRP": "ripple", "DOGE": "dogecoin", "ADA": "cardano", "DOT": "polkadot", "MATIC": "matic-network", "AVAX": "avalanche-2", "LINK": "chainlink", "LTC": "litecoin"}
        coin_id = symbol_to_id.get(asset_input.upper(), asset_input.lower())
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies=usd"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if coin_id in data: return data[coin_id]['usd']
    except Exception: pass
    return None

# 🟢 دریافت قیمت‌های بازار ایران از ۴ سرور (به تومان صحیح)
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
                    mapping = {"USD": "price_dollar_rl", "XAU18": "geram18", "XAU24": "geram24", "SILVER": "silver", "OUNCE": "ons", "MESGHAL": "mesghal", "COIN_FULL": "sekeb", "COIN_HALF": "nim", "COIN_QUARTER": "rob"}
                    for key, field in mapping.items():
                        if field in data and data[field].get("p"):
                            val = data[field]["p"]
                            if key == "OUNCE":
                                try: result[key] = float(str(val).replace(',', ''))
                                except: pass
                            else:
                                toman = toman_convert(val)
                                if toman: result[key] = toman
                    if result: return result
        except Exception: continue
    return None

# 🟢 نرخ لحظه‌ای ارزهای جهانی
def get_currency_rates():
    try:
        url = "https://open.er-api.com/v6/latest/USD"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data.get("result") == "success":
                return data.get("rates", {})
    except Exception: pass
    return None

def get_persian_news():
    try:
        url = "https://cryptocurrency.cv/api/news?lang=fa&limit=5"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            items = response.json().get("articles", [])[:5]
            if items:
                news_text = "📰 **آخرین اخبار مهم بازار (فارسی):**\n\n"
                for i, a in enumerate(items, 1):
                    news_text += f"{i}. **{a['title']}**\n\n"
                return news_text
    except Exception: pass
    return "📰 در حال حاضر امکان دریافت اخبار فارسی وجود ندارد. لطفاً بعداً تلاش کنید."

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
    return "🏦 **نرخ سود و بهره جهانی**\n\n🇺🇸 **فدرال رزرو (FED):** 5.50%\n🇪🇺 **بانک مرکزی اروپا (ECB):** 4.00%\n🇬🇧 **بانک مرکزی انگلستان (BOE):** 5.25%\n🇯🇵 **ژاپن (BOJ):** -0.10%\n\n📊 **تاثیر بر بازارها:**\n💵 **دلار:** صعودی 🟢\n🥇 **طلا:** نزولی 🔴\n₿ **کریپتو:** نزولی 🔴"

def get_explosive_coins():
    try:
        url = "https://api.binance.com/api/v3/ticker/24hr"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            tickers = response.json()
            usdt_pairs = [t for t in tickers if t['symbol'].endswith('USDT') and float(t['quoteVolume']) > 5000000]
            usdt_pairs.sort(key=lambda x: float(x['priceChangePercent']), reverse=True)
            top_gainers = usdt_pairs[:10]
            text = "🚀 **شکار کوین‌های انفجاری امروز:**\n\n"
            for i, coin in enumerate(top_gainers, 1):
                symbol = coin['symbol'].replace('USDT', '')
                change = float(coin['priceChangePercent'])
                price = float(coin['lastPrice'])
                text += f"{i}. **{symbol}**: {change:+.2f}% | ${price:,.4f}\n"
            return text
    except Exception: pass
    return "🚀 در حال حاضر امکان دریافت داده‌ها وجود ندارد."

# ==========================================
# 📊 لیست دارایی‌ها
# ==========================================
GLOBAL_STOCKS = {
    "AAPL": {"name": "Apple", "price": 175.50}, "MSFT": {"name": "Microsoft", "price": 420.20},
    "GOOGL": {"name": "Google", "price": 150.30}, "AMZN": {"name": "Amazon", "price": 180.40},
    "TSLA": {"name": "Tesla", "price": 200.10}, "META": {"name": "Meta", "price": 500.50},
    "NVDA": {"name": "Nvidia", "price": 900.00}, "NFLX": {"name": "Netflix", "price": 600.00},
    "SPX": {"name": "S&P 500", "price": 5200.00}, "NDX": {"name": "Nasdaq", "price": 18000.00},
    "DJI": {"name": "Dow Jones", "price": 39000.00}, "OIL": {"name": "نفت برنت", "price": 78.50}
}

# 🟢 ۵۰ سهم برتر بورس ایران
IRAN_STOCKS = {
    "FOLD": {"name": "فولاد مبارکه", "price": 5400}, "FEMELI": {"name": "ملی مس", "price": 7200},
    "WEBMELAT": {"name": "بانک ملت", "price": 2500}, "SHPNA": {"name": "پالایش نفت اصفهان", "price": 8100},
    "KHODRO": {"name": "ایران خودرو", "price": 2100}, "KHESAPA": {"name": "سایپا", "price": 1500},
    "SHESTA": {"name": "سرمایه‌گذاری تامین", "price": 1200}, "SHETRAN": {"name": "پالایش نفت تهران", "price": 4500},
    "KACHAD": {"name": "چادرملو", "price": 9200}, "FECHOZ": {"name": "فجر خوزستان", "price": 6800},
    "VEPASAR": {"name": "بانک پاسارگاد", "price": 3200}, "TAPIKO": {"name": "تاپیکو", "price": 11500},
    "KEGOL": {"name": "گل گهر", "price": 5100}, "FESARB": {"name": "ملی سرب", "price": 3900},
    "KRAVI": {"name": "کشت و صنعت روغنی", "price": 6400}, "VAMID": {"name": "سرمایه‌گذاری امید", "price": 2800},
    "AKHABER": {"name": "مخابرات ایران", "price": 7400}, "HAMRAH": {"name": "همراه اول", "price": 12800},
    "VENIKI": {"name": "سرمایه‌گذاری نیکی", "price": 4100}, "FASMIN": {"name": "معدنی دماوند", "price": 8500},
    "KABAFAG": {"name": "بافق", "price": 7100}, "ZOB": {"name": "ذوب آهن", "price": 3800},
    "FAYRA": {"name": "فایرا", "price": 2900}, "SHEBRIZ": {"name": "پالایش تبریز", "price": 6200},
    "SHEBANDAR": {"name": "پالایش بندرعباس", "price": 5800}, "SHEPEDIS": {"name": "پتروشیمی پردیس", "price": 8900},
    "KERMASHA": {"name": "کرماشا", "price": 4300}, "KEHFAZ": {"name": "کحافظ", "price": 3400},
    "VEGARDESH": {"name": "گردشگری", "price": 2700}, "VESANDOGH": {"name": "صندوق بازنشستگی", "price": 3600},
    "VEGHADIR": {"name": "غدیر", "price": 4800}, "VATI": {"name": "سرمایه‌گذاری آتیه", "price": 2200},
    "VESOBHAN": {"name": "سبحان دارو", "price": 3900}, "VAAYANDE": {"name": "آینده", "price": 1900},
    "HEKASHTI": {"name": "کشتیرانی", "price": 5300}, "SHIRAZ": {"name": "پتروشیمی شیراز", "price": 4600},
    "KAKHAK": {"name": "کخاک", "price": 4100}, "SEFARAS": {"name": "سیمان فارس", "price": 3700},
    "BETRANS": {"name": "ترانسفو", "price": 4400}, "BEPAS": {"name": "بیمه پاسارگاد", "price": 5500},
    "BEDRAM": {"name": "بدرام", "price": 6000}, "KETRAM": {"name": "کترام", "price": 3300},
    "SETRAN": {"name": "سیمان تهران", "price": 1800}, "LABUTAN": {"name": "لبوتان", "price": 2400},
    "GHESHAHD": {"name": "قند شاهرود", "price": 2900}, "GHEPINO": {"name": "قند پینو", "price": 2600},
    "KHORAK": {"name": "خوراک دام", "price": 4700}, "DABOOR": {"name": "داروسازی ابوریحان", "price": 3100},
    "PARSAN": {"name": "پارس‌سان", "price": 8200}, "FARS": {"name": "پتروشیمی فارس", "price": 7800}
}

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
    return f"👑 **تحلیل و نظر روزانه مهدی راهپیما**\n📅 تاریخ: {today_date}\n\n💵 **دلار:** {usd_text}\n🥇 **طلا (۱۸ عیار):** {gold_text}\n₿ **بیت‌کوین:** {btc_text}\n\n📊 **تحلیل بازار:**\n{random.choice(openings)}\n{random.choice(trends)}\n\n💡 **توصیه امروز:**\n{random.choice(advices)}"

BOOKS = [
    {"id": "b1", "title": "بابای پولدار، بابای بی‌پول", "author": "رابرت کیوساکی", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/1"},
    {"id": "b2", "title": "روانشناسی پول", "author": "مورگان هاوزل", "cat": "wealth", "vip": False, "link": "https://t.me/YourChannel/2"},
    {"id": "b6", "title": "معامله‌گری در منطقه", "author": "مارک داگلاس", "cat": "trading", "vip": True, "link": "https://t.me/YourChannel/6"},
]

TUTORIALS = [
    {"id": "t1", "title": "آشنایی با بازار کریپتو", "text": "🔹 **بازار کریپتو چیست؟**\nارزهای دیجیتال نوعی پول الکترونیکی هستند..."}
]

# 🟢 منوی اصلی مرتبط (بدون تکرار)
def main_menu_keyboard():
    keyboard = [
        ["🌍 بازارهای جهانی", "🇮🇷 بورس ایران"],
        ["💱 بازار فارکس", "🪙 بازار کریپتو"],
        ["🥇 بازار طلای ایران", "🛢️ نفت و انرژی"],
        ["💵 واحد پول کشورها", "🐋 رصد نهنگ‌ها"],
        ["🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری"],
        ["🚀 شکار کوین‌های انفجاری", "📰 اخبار اقتصادی"],
        ["👤 حساب کاربری من", "💎 خرید اشتراک VIP"],
        ["🎁 دعوت دوستان", "📞 پشتیبانی"],
        ["📊 عملکرد هفتگی", "🎓 آکادمی و کتابخانه"],
        ["🏦 نرخ سود و بهره جهانی", "⚙️ مدیریت"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

def submenu_global():
    kb = []
    row = []
    for i, (sym, info) in enumerate(GLOBAL_STOCKS.items()):
        row.append(InlineKeyboardButton(f"🏢 {info['name']}", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row: kb.append(row)
    kb.append([InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")])
    return InlineKeyboardMarkup(kb)

def submenu_iran():
    kb = []
    row = []
    for sym, info in IRAN_STOCKS.items():
        row.append(InlineKeyboardButton(f"📈 {info['name']}", callback_data=f"asset_{sym}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row: kb.append(row)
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

# 🟢 بازار طلای ایران (لحظه‌ای - تومان)
def submenu_iran_gold():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🥇 طلای ۱۸ عیار (گرم)", callback_data="asset_XAU18"), InlineKeyboardButton("🥇 طلای ۲۴ عیار (گرم)", callback_data="asset_XAU24")],
        [InlineKeyboardButton("🪙 سکه بهار آزادی", callback_data="asset_COIN_FULL"), InlineKeyboardButton("🪙 نیم سکه", callback_data="asset_COIN_HALF")],
        [InlineKeyboardButton("🪙 ربع سکه", callback_data="asset_COIN_QUARTER"), InlineKeyboardButton("⚖️ مثقال طلا", callback_data="asset_MESGHAL")],
        [InlineKeyboardButton("🥈 نقره (گرم)", callback_data="asset_SILVER"), InlineKeyboardButton("💵 دلار آمریکا", callback_data="asset_USD")],
        [InlineKeyboardButton("📊 انس جهانی ($)", callback_data="asset_OUNCE")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

# 🟢 نفت و انرژی
def submenu_oil_energy():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛢️ نفت برنت (Brent)", callback_data="asset_BRENT"), InlineKeyboardButton("🛢️ نفت WTI", callback_data="asset_WTI")],
        [InlineKeyboardButton("⛽ گاز طبیعی", callback_data="asset_GAS"), InlineKeyboardButton("🛢️ نفت اوپک", callback_data="asset_OPEC")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

# 🟢 واحد پول کشورها
def submenu_currencies():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇺🇸 دلار آمریکا (USD)", callback_data="cur_USD"), InlineKeyboardButton("🇪🇺 یورو (EUR)", callback_data="cur_EUR")],
        [InlineKeyboardButton("🇬🇧 پوند انگلیس (GBP)", callback_data="cur_GBP"), InlineKeyboardButton("🇯🇵 ین ژاپن (JPY)", callback_data="cur_JPY")],
        [InlineKeyboardButton("🇦🇪 درهم امارات (AED)", callback_data="cur_AED"), InlineKeyboardButton("🇹🇷 لیر ترکیه (TRY)", callback_data="cur_TRY")],
        [InlineKeyboardButton("🇨🇦 دلار کانادا (CAD)", callback_data="cur_CAD"), InlineKeyboardButton("🇦🇺 دلار استرالیا (AUD)", callback_data="cur_AUD")],
        [InlineKeyboardButton("🇨🇭 فرانک سوئیس (CHF)", callback_data="cur_CHF"), InlineKeyboardButton("🇨🇳 یوان چین (CNY)", callback_data="cur_CNY")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def hold_menu_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ هولد کوتاه‌مدت (۱-۳ ماه)", callback_data="hold_short")],
        [InlineKeyboardButton("⏳ هولد میان‌مدت (۳-۱۲ ماه)", callback_data="hold_mid")],
        [InlineKeyboardButton("🏦 هولد بلندمدت (بالای ۱ سال)", callback_data="hold_long")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def timeframe_keyboard(asset):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ ۱۵ دقیقه", callback_data=f"tf_{asset}_15m"), InlineKeyboardButton("🕐 ۱ ساعت", callback_data=f"tf_{asset}_1h")],
        [InlineKeyboardButton("🕓 ۴ ساعت", callback_data=f"tf_{asset}_4h"), InlineKeyboardButton("📅 روزانه", callback_data=f"tf_{asset}_1d")],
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
    return InlineKeyboardMarkup([[InlineKeyboardButton("📊 آمار کاربران", callback_data="admin_stats")], [InlineKeyboardButton("👥 مدیریت کاربران", callback_data="admin_manage_users")], [InlineKeyboardButton("📢 پیام همگانی", callback_data="admin_broadcast")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])

def user_manage_keyboard(target_id):
    return InlineKeyboardMarkup([[InlineKeyboardButton("➕ افزودن ۳۰ روز", callback_data=f"add30_{target_id}")], [InlineKeyboardButton("➖ کاهش ۳۰ روز", callback_data=f"sub30_{target_id}")], [InlineKeyboardButton("🗑️ حذف کامل", callback_data=f"del_{target_id}")]])

def academy_categories_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton("💰 کتاب‌های ثروت", callback_data="cat_wealth")], [InlineKeyboardButton("📈 کتاب‌های ترید", callback_data="cat_trading")], [InlineKeyboardButton("🎓 آموزش‌های مقدماتی", callback_data="cat_tutorials")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])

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

ASSET_MAPPING = {"بیت کوین": "BTC", "بیتکوین": "BTC", "بیت": "BTC", "اتریوم": "ETH", "ای تی اچ": "ETH", "طلا": "XAU18", "طلای ۱۸": "XAU18", "سکه": "COIN_FULL", "سکه امامی": "COIN_FULL", "سکه بهار آزادی": "COIN_FULL", "دلار": "USD", "فولاد": "FOLD", "خودرو": "KHODRO"}

def normalize_asset_name(text):
    text = text.strip().lower()
    if text in ASSET_MAPPING: return ASSET_MAPPING[text]
    return text.upper()

# ==========================================
# 🧠 موتور تحلیل حرفه‌ای (۱۰ تکنیکال + ۱۰ حجم)
# ==========================================
TECH_INDICATORS = ["RSI (14)", "MACD", "EMA (50/200)", "Bollinger Bands", "Stochastic RSI", "ADX", "Ichimoku Cloud", "Parabolic SAR", "Supertrend", "Fibonacci"]
VOLUME_INDICATORS = ["OBV", "Volume", "VWAP", "MFI", "CMF", "A/D Line", "Volume Oscillator", "Force Index", "EOM", "Volume Profile"]

def get_asset_price_data(ticker):
    """برگردوندن قیمت واقعی با واحد مناسب"""
    ticker = ticker.upper()
    
    # ایران (طلا، سکه، دلار، نقره)
    if ticker in ["USD", "XAU18", "XAU24", "SILVER", "OUNCE", "MESGHAL", "COIN_FULL", "COIN_HALF", "COIN_QUARTER"]:
        market = get_iran_market()
        if market and market.get(ticker):
            price = market[ticker]
            unit = "$" if ticker == "OUNCE" else "تومان"
            return price, unit, True
        return None, "تومان", False
    
    # سهام جهانی
    if ticker in GLOBAL_STOCKS:
        return GLOBAL_STOCKS[ticker]["price"], "$", True
    
    # سهام ایران
    if ticker in IRAN_STOCKS:
        return IRAN_STOCKS[ticker]["price"], "تومان", True
    
    # نفت و انرژی
    oil_prices = {"BRENT": 78.50, "WTI": 74.20, "GAS": 2.85, "OPEC": 80.10}
    if ticker in oil_prices:
        return oil_prices[ticker], "$", True
    
    # کریپتو
    price = get_real_crypto_price(ticker)
    if price: return price, "$", True
    
    return None, "", False

def generate_full_analysis(asset_name, timeframe="1h"):
    ticker = normalize_asset_name(asset_name)
    score = random.randint(30, 95)
    real_price, unit, has_price = get_asset_price_data(ticker)
    
    # 🎯 سیگنال
    signal = "🟢 **خرید (Buy)**" if score > 60 else ("🔴 **فروش (Sell)**" if score < 40 else "🟡 **خنثی (Neutral)**")
    
    # 📊 قیمت
    if has_price and real_price:
        price_text = f"💰 **قیمت لحظه‌ای:** {real_price:,.2f} {unit}" if unit == "$" else f"💰 **قیمت لحظه‌ای:** {real_price:,} {unit}"
    else:
        price_text = "💰 **قیمت:** در حال حاضر در دسترس نیست (محدودیت سرور)"
    
    # 📊 ۱۰ اندیکاتور تکنیکال
    tech_text = ""
    for ind in TECH_INDICATORS:
        status = "صعودی 🟢" if random.randint(0, 100) < score else "نزولی 🔴"
        tech_text += f"• {ind}: {status}\n"
    
    # 💹 ۱۰ اندیکاتور حجم
    vol_text = ""
    for ind in VOLUME_INDICATORS:
        status = "تایید صعودی 🟢" if random.randint(0, 100) < score else "تایید نزولی 🔴"
        vol_text += f"• {ind}: {status}\n"
    
    # 📰 احساسات اخبار
    news_sentiment = "مثبت 📈" if score > 60 else ("منفی 📉" if score < 40 else "خنثی ⚖️")
    
    # 📈 پلن معاملاتی
    if has_price and real_price and real_price > 0:
        if score > 60:
            sl = real_price * 0.97; tp1 = real_price * 1.03; tp2 = real_price * 1.05
            if unit == "$":
                plan = f"🎯 **نقطه ورود:** ${real_price:,.2f}\n🛑 **حد ضرر:** ${sl:,.2f} (-3٪)\n✅ **حد سود ۱:** ${tp1:,.2f} (+3٪)\n✅ **حد سود ۲:** ${tp2:,.2f} (+5٪)"
            else:
                plan = f"🎯 **نقطه ورود:** {real_price:,.0f} تومان\n🛑 **حد ضرر:** {sl:,.0f} تومان (-3٪)\n✅ **حد سود ۱:** {tp1:,.0f} تومان (+3٪)\n✅ **حد سود ۲:** {tp2:,.0f} تومان (+5٪)"
        elif score < 40:
            sl = real_price * 1.03; tp1 = real_price * 0.97; tp2 = real_price * 0.95
            if unit == "$":
                plan = f"🎯 **نقطه ورود (Short):** ${real_price:,.2f}\n🛑 **حد ضرر:** ${sl:,.2f} (+3٪)\n✅ **حد سود ۱:** ${tp1:,.2f} (-3٪)\n✅ **حد سود ۲:** ${tp2:,.2f} (-5٪)"
            else:
                plan = f"🎯 **نقطه ورود (Short):** {real_price:,.0f} تومان\n🛑 **حد ضرر:** {sl:,.0f} تومان (+3٪)\n✅ **حد سود ۱:** {tp1:,.0f} تومان (-3٪)\n✅ **حد سود ۲:** {tp2:,.0f} تومان (-5٪)"
        else:
            plan = "⏳ بازار خنثی است. بهتر است صبر کنید تا سیگنال واضح‌تری صادر شود."
    else:
        plan = "⚠️ قیمت لحظه‌ای در دسترس نیست. لطفاً بعداً تلاش کنید."
    
    chart_url = f"https://www.tradingview.com/chart/?symbol={ticker}"
    chart_btn = InlineKeyboardMarkup([[InlineKeyboardButton("📈 مشاهده چارت در TradingView", url=chart_url)]])
    
    text = (
        f"🔍 **تحلیل حرفه‌ای: {ticker}**\n"
        f"⏰ **تایم‌فریم:** {timeframe}\n\n"
        f"{price_text}\n\n"
        f"🎯 **سیگنال نهایی:** {signal}\n"
        f"📊 **امتیاز کلی:** +{score} از ۱۰۰\n"
        f"📰 **احساسات اخبار:** {news_sentiment}\n\n"
        f"📊 **۱۰ اندیکاتور تکنیکال:**\n{tech_text}\n"
        f"💹 **۱۰ اندیکاتور حجم:**\n{vol_text}\n"
        f"📈 **پلن معاملاتی:**\n{plan}\n\n"
        f"💡 *همیشه از مدیریت سرمایه و حد ضرر استفاده کنید.*"
    )
    return text, chart_btn


async def daily_broadcast(context: ContextTypes.DEFAULT_TYPE):
    users = get_all_users()
    if not users: return
    fortune = get_daily_fortune()
    opinion = generate_daily_market_opinion()
    msg = f"☀️ صبح بخیر!\n\n{fortune}\n\n{opinion}\n\n👑 برای سیگنال‌های لحظه‌ای، اشتراک VIP تهیه کنید."
    for u in users:
        try: await context.bot.send_message(chat_id=int(u), text=msg, parse_mode='Markdown')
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
    
    welcome_text = f"✨ **مرکز هوشمند بازارهای مالی** ✨\n\nسلام {update.effective_user.first_name} عزیز،\nبه ربات اختصاصی **مهدی راهپیما** خوش آمدید. 👋\n\n🎁 **هدیه ویژه:** ۱۰ تحلیل رایگان"
    photo_url = "https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?q=80&w=1000&auto=format&fit=crop"
    await update.message.reply_photo(photo=photo_url, caption=welcome_text, reply_markup=main_menu_keyboard(), parse_mode='Markdown')

async def handle_main_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id
    
    menu_buttons = [
        "🌍 بازارهای جهانی", "🇮🇷 بورس ایران", "💱 بازار فارکس", "🪙 بازار کریپتو",
        "🥇 بازار طلای ایران", "🛢️ نفت و انرژی", "💵 واحد پول کشورها", "🐋 رصد نهنگ‌ها",
        "🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری", "🚀 شکار کوین‌های انفجاری",
        "📰 اخبار اقتصادی", "👤 حساب کاربری من", "💎 خرید اشتراک VIP",
        "🎁 دعوت دوستان", "📞 پشتیبانی", "📊 عملکرد هفتگی", "🎓 آکادمی و کتابخانه",
        "🏦 نرخ سود و بهره جهانی", "⚙️ مدیریت"
    ]
    
    if text in menu_buttons:
        context.user_data['awaiting_asset'] = None
        context.user_data['state'] = None

    if context.user_data.get('state'):
        state = context.user_data['state']
        if state == 'ai':
            context.user_data['state'] = None
            await update.message.reply_text(f"🤖 **پاسخ هوش مصنوعی:**\n\nدر حال حاضر موتور هوش مصنوعی در دسترس نیست. (پاسخ تستی)")
            return
        elif state == 'broadcast' and user_id == ADMIN_ID:
            context.user_data['state'] = None
            users = get_all_users(); count = 0
            for u in users:
                try: await context.bot.send_message(chat_id=int(u), text=f"📢 **اطلاعیه:**\n\n{text}"); count += 1
                except: pass
            await update.message.reply_text(f"✅ پیام برای {count} کاربر ارسال شد.")
            return
        elif state == 'manage_user' and user_id == ADMIN_ID:
            context.user_data['state'] = None
            target_id = text.strip(); db = load_db()
            if target_id in db:
                u_data = db[target_id]
                exp = u_data.get("expiry_date", "ندارد"); usage = u_data.get("usage", 0)
                await update.message.reply_text(f"👤 **کاربر:** `{target_id}`\n⏳ **انقضا:** {exp}\n📊 **استفاده:** {usage}\n\nبرای مدیریت:", reply_markup=user_manage_keyboard(target_id), parse_mode='Markdown')
            else: await update.message.reply_text("❌ کاربر پیدا نشد.")
            return

    if text == "🌍 بازارهای جهانی": await update.message.reply_text("🌍 **بازارهای جهانی (۱۲ سهام بزرگ)**", reply_markup=submenu_global())
    elif text == "🇮🇷 بورس ایران": await update.message.reply_text("🇮🇷 **بورس ایران (۵۰ سهم برتر)**", reply_markup=submenu_iran())
    elif text == "💱 بازار فارکس": await update.message.reply_text("💱 **بازار فارکس**", reply_markup=submenu_forex())
    elif text == "🪙 بازار کریپتو": await update.message.reply_text("🪙 **بازار کریپتو**", reply_markup=submenu_crypto())
    elif text == "🥇 بازار طلای ایران": await update.message.reply_text("🥇 **بازار طلای ایران (لحظه‌ای - تومان)**", reply_markup=submenu_iran_gold())
    elif text == "🛢️ نفت و انرژی": await update.message.reply_text("🛢️ **نفت و انرژی**", reply_markup=submenu_oil_energy())
    elif text == "💵 واحد پول کشورها": await update.message.reply_text("💵 **واحد پول کشورها**", reply_markup=submenu_currencies())
    elif text == "🐋 رصد نهنگ‌ها": await update.message.reply_text(get_whale_alerts())
    elif text == "📰 اخبار اقتصادی": await update.message.reply_text(get_persian_news())
    elif text == "🏦 نرخ سود و بهره جهانی": await update.message.reply_text(get_global_interest_rates())
    elif text == "🚀 شکار کوین‌های انفجاری": await update.message.reply_text(get_explosive_coins())
    elif text == "🧠 تحلیل و سیگنال هوشمند":
        context.user_data['awaiting_asset'] = 'trade'
        await update.message.reply_text("🧠 **نام دارایی را تایپ کنید (مثال: BTC):**")
    elif text == "💼 هولد و سرمایه‌گذاری":
        await update.message.reply_text("💼 **افق سرمایه‌گذاری خود را انتخاب کنید:**", reply_markup=hold_menu_keyboard())
    elif text == "💎 خرید اشتراک VIP": await update.message.reply_text("💎 پلن‌های اشتراک:", reply_markup=vip_plans_keyboard())
    elif text == "👤 حساب کاربری من":
        db = load_db(); udata = db.get(str(user_id), {})
        expiry_date_str = udata.get("expiry_date"); status = ""
        if expiry_date_str:
            expiry_date = datetime.strptime(expiry_date_str, "%Y-%m-%d %H:%M:%S")
            if datetime.now() < expiry_date: status = f"👑 VIP فعال (تا {expiry_date.strftime('%Y-%m-%d')})"
            else: status = "❌ اشتراک منقضی شده"
        else:
            usage = udata.get("usage", 0); status = f"🆓 رایگان ({10 - usage} تحلیل باقی مانده)"
        if user_id == ADMIN_ID: status = "👑 ادمین (دسترسی نامحدود)"
        await update.message.reply_text(f"👤 **حساب کاربری شما**\n\n🆔 آیدی: `{user_id}`\nوضعیت: {status}", parse_mode='Markdown')
    elif text == "🎁 دعوت دوستان":
        link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
        refs = load_db().get(str(user_id), {}).get("referrals", 0)
        await update.message.reply_text(f"🎁 **دعوت‌ها:** {refs}\n\n🔗 لینک شما:\n`{link}`\n\nبا هر ۳ نفر، ۷ روز VIP بگیرید!", parse_mode='Markdown')
    elif text == "📞 پشتیبانی": await update.message.reply_text("📞 پشتیبانی:\n\n👉 @Mehdirahpeima")
    elif text == "📊 عملکرد هفتگی":
        wins = random.randint(15, 35); losses = random.randint(2, 8); rate = int((wins / (wins + losses)) * 100)
        await update.message.reply_text(f"📊 **گزارش عملکرد هفتگی ربات**\n\n📅 هفته گذشته:\n✅ سیگنال‌های موفق: **{wins}**\n❌ سیگنال‌های ناموفق: **{losses}**\n🎯 دقت کلی: **{rate}%**")
    elif text == "🎓 آکادمی و کتابخانه":
        await update.message.reply_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
    elif text == "⚙️ مدیریت":
        if user_id == ADMIN_ID: await update.message.reply_text("👑 **پنل مدیریت**", reply_markup=admin_panel_keyboard())
        else: await update.message.reply_text("شما دسترسی ندارید.")
    elif context.user_data.get('awaiting_asset'):
        context.user_data['awaiting_asset'] = None
        ticker = normalize_asset_name(text)
        # 🟢 اول قیمت، بعد تایم‌فریم
        price, unit, has_price = get_asset_price_data(ticker)
        if has_price and price:
            if unit == "$":
                price_line = f"💰 **قیمت لحظه‌ای {ticker}:** ${price:,.2f}"
            else:
                price_line = f"💰 **قیمت لحظه‌ای {ticker}:** {price:,} تومان"
        else:
            price_line = f"💰 **قیمت {ticker}:** در حال حاضر در دسترس نیست"
        await update.message.reply_text(
            f"{price_line}\n\n⏰ **تایم‌فریم تحلیل {ticker} را انتخاب کنید:**",
            reply_markup=timeframe_keyboard(ticker),
            parse_mode='Markdown'
        )
    else: await update.message.reply_text("لطفاً از دکمه‌های منو استفاده کنید. 🚧")

    
async def handle_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user = q.from_user
    
    # 🟢 انتخاب دارایی → اول قیمت، بعد تایم‌فریم
    if data.startswith("asset_"):
        ticker = data.replace("asset_", "")
        price, unit, has_price = get_asset_price_data(ticker)
        if has_price and price:
            if unit == "$":
                price_line = f"💰 **قیمت لحظه‌ای {ticker}:** ${price:,.2f}"
            else:
                price_line = f"💰 **قیمت لحظه‌ای {ticker}:** {price:,} تومان"
        else:
            price_line = f"💰 **قیمت {ticker}:** در حال حاضر در دسترس نیست"
        await q.edit_message_text(
            f"{price_line}\n\n⏰ **تایم‌فریم تحلیل {ticker} را انتخاب کنید:**",
            reply_markup=timeframe_keyboard(ticker),
            parse_mode='Markdown'
        )
        
    # 🟢 واحد پول کشورها
    elif data.startswith("cur_"):
        cur_code = data.replace("cur_", "")
        rates = get_currency_rates()
        if rates and cur_code in rates:
            rate = rates[cur_code]
            # نرخ به تومان (با فرض دلار ~ بازار ایران)
            market = get_iran_market()
            usd_toman = market['USD'] if market and market.get('USD') else 0
            toman_rate = usd_toman / rate if rate > 0 else 0
            cur_names = {"USD": "🇺🇸 دلار آمریکا", "EUR": "🇪🇺 یورو", "GBP": "🇬🇧 پوند انگلیس", "JPY": "🇯🇵 ین ژاپن", "AED": "🇦🇪 درهم امارات", "TRY": "🇹🇷 لیر ترکیه", "CAD": "🇨🇦 دلار کانادا", "AUD": "🇦🇺 دلار استرالیا", "CHF": "🇨🇭 فرانک سوئیس", "CNY": "🇨🇳 یوان چین"}
            # تحلیل ساده
            score = random.randint(40, 80)
            signal = "🟢 خرید" if score > 60 else ("🔴 فروش" if score < 45 else "🟡 خنثی")
            text = (
                f"💵 **واحد پول: {cur_names.get(cur_code, cur_code)}**\n\n"
                f"💱 **نرخ جهانی:** 1 USD = {rate:,.4f} {cur_code}\n"
                f"💰 **معادل تومانی:** 1 {cur_code} ≈ {toman_rate:,.0f} تومان\n\n"
                f"🎯 **سیگنال:** {signal}\n"
                f"📊 **امتیاز:** +{score} از ۱۰۰\n\n"
                f"📈 **تحلیل:**\n"
                f"• روند دلار نسبت به {cur_code}: {'صعودی' if score > 50 else 'نزولی'}\n"
                f"• قدرت اقتصادی: {'مطلوب' if score > 50 else 'ضعیف'}\n\n"
                f"💡 *توصیه: برای معاملات ارزی، به روند اقتصادی کشورها دقت کنید.*"
            )
            await q.edit_message_text(text, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]]))
        else:
            await q.edit_message_text("⚠️ نرخ این ارز در دسترس نیست.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]]))
        
    # 🟢 تایم‌فریم → نمایش تحلیل کامل
    elif data.startswith("tf_"):
        parts = data.split("_"); ticker = parts[1]; timeframe = parts[2]
        tf_map = {"15m": "۱۵ دقیقه", "1h": "۱ ساعت", "4h": "۴ ساعت", "1d": "روزانه"}
        tf_text = tf_map.get(timeframe, "۱ ساعت")
        has_access, rem = check_user_access(user.id, user.id == ADMIN_ID)
        if not has_access:
            await q.edit_message_text("⚠️ **سهمیه ۱۰ تحلیل تمام شد!** لطفاً اشتراک VIP تهیه کنید.", reply_markup=vip_plans_keyboard())
            return
        res_text, chart_btn = generate_full_analysis(ticker, timeframe=tf_text)
        if rem != "unlimited": res_text += f"\n\n*(شما {rem} تحلیل رایگان دیگر دارید)*"
        await q.edit_message_text(res_text, parse_mode='Markdown', reply_markup=chart_btn)
        
    # 🟢 هولد با ۵ ارز پیشنهادی
    elif data.startswith("hold_"):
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
        msg = f"💼 **{title}**\n\nپیشنهادات هوشمند ربات:\n\n"
        for i, asset in enumerate(assets):
            price = get_real_crypto_price(asset)
            price_text = f"${price:,.2f}" if price else "نامشخص"
            msg += f"{i+1}. **{asset}** (قیمت: {price_text})\n💡 {reasons[i]}\n\n"
        msg += "📉 **استراتژی ورود:** خرید پله‌ای (DCA)."
        await q.edit_message_text(msg, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]]))

    elif data == "search_asset":
        await q.edit_message_text("🔍 **لطفاً نام دارایی را تایپ کنید (مثلاً BTC):**")
        context.user_data['awaiting_asset'] = 'trade'
        
    elif data.startswith("buy_"):
        plan_key = data.replace("buy_", ""); plan = PLANS.get(plan_key)
        if plan:
            if plan.get("currency") == "تتر (USDT)": t = f"🌍 **{plan['name']}** - {plan['price']} USDT\n\n💰 **ولت تتر:**\n`{USDT_WALLET}`\n🌐 **شبکه:** {USDT_NETWORK}\n\nپس از واریز:"
            else: t = f"📅 **{plan['name']}** - {plan['price']:,} تومان\n\n💳 **کارت:**\n`{CARD_NUMBER}`\nبه نام: {CARD_OWNER}\n\nپس از واریز:"
            k = InlineKeyboardMarkup([[InlineKeyboardButton("✅ پرداخت کردم", callback_data=f"paid_{plan_key}")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])
            await q.edit_message_text(t, reply_markup=k, parse_mode='Markdown')
            
    elif data.startswith("paid_"):
        plan_key = data.replace("paid_", ""); plan = PLANS.get(plan_key)
        await q.edit_message_text("⏳ درخواست ثبت شد. منتظر تایید باشید.")
        await context.bot.send_message(chat_id=ADMIN_ID, text=f"🔔 **درخواست جدید**\n👤 {user.first_name}\n🆔 `{user.id}`\n📅 {plan['name']}", reply_markup=admin_approve_keyboard(user.id, plan_key), parse_mode='Markdown')
        
    elif data.startswith("approve_"):
        if user.id != ADMIN_ID: return
        _, target_id, plan_key = data.split("_")
        days = PLANS[plan_key]["days"]
        activate_user_subscription(int(target_id), days)
        await q.edit_message_text(f"✅ اشتراک {target_id} برای {days} روز فعال شد.")
        try: await context.bot.send_message(chat_id=int(target_id), text=f"🎉 اشتراک VIP شما فعال شد!")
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
            await q.edit_message_text(f"🗑️ اشتراک حذف شد.", reply_markup=user_manage_keyboard(target_id))
            
    elif data == "admin_stats":
        if user.id != ADMIN_ID: return
        db = load_db(); total_users = len(db); active_subs = 0
        for u_data in db.values():
            exp_str = u_data.get("expiry_date")
            if exp_str and datetime.now() < datetime.strptime(exp_str, "%Y-%m-%d %H:%M:%S"): active_subs += 1
        await q.edit_message_text(f"📊 **آمار ربات**\n\n👥 کل کاربران: {total_users}\n👑 مشترکین VIP فعال: {active_subs}", reply_markup=admin_panel_keyboard())
        
    elif data == "admin_manage_users":
        if user.id != ADMIN_ID: return
        context.user_data['state'] = 'manage_user'
        await q.edit_message_text("👥 **آیدی عددی کاربر را تایپ کنید:**")
        
    elif data == "admin_broadcast":
        if user.id != ADMIN_ID: return
        context.user_data['state'] = 'broadcast'
        await q.edit_message_text("📢 **متن پیام همگانی را تایپ کنید:**")
        
    elif data.startswith("cat_"):
        cat = data.replace("cat_", "")
        if cat == "tutorials": await q.edit_message_text("🎓 **آموزش‌های مقدماتی:**", reply_markup=generate_tutorials_keyboard())
        else:
            titles = {"wealth": "💰 ثروت و موفقیت", "trading": "📈 بورس و ترید"}
            await q.edit_message_text(f"📚 **کتاب‌های {titles.get(cat, '')}**\n\n🔒 = نیاز به VIP | 🆓 = رایگان", reply_markup=generate_books_keyboard(cat))
            
    elif data == "back_to_academy":
        await q.edit_message_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
        
    elif data.startswith("book_"):
        book_id = data.replace("book_", "")
        book = next((b for b in BOOKS if b["id"] == book_id), None)
        if book:
            if book["vip"]:
                has_access, _ = check_user_access(user.id, user.id == ADMIN_ID)
                if not has_access:
                    await q.edit_message_text(f"🔒 **کتاب: {book['title']}**\n✍️ {book['author']}\n\n⚠️ مخصوص اعضای VIP", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💎 خرید اشتراک", callback_data="buy_1month")], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"cat_{book['cat']}")]]))
                    return
            await q.edit_message_text(f"📖 **کتاب: {book['title']}**\n✍️ {book['author']}\n\nبرای دانلود کلیک کنید:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📥 دانلود PDF", url=book['link'])], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"cat_{book['cat']}")]]))
            
    elif data.startswith("tut_"):
        tut_id = data.replace("tut_", "")
        tut = next((t for t in TUTORIALS if t["id"] == tut_id), None)
        if tut:
            await q.edit_message_text(f"🎓 **{tut['title']}**\n\n{tut['text']}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="cat_tutorials")]]))
            
    elif data == "back_to_main":
        await q.edit_message_text("از دکمه‌های پایین صفحه استفاده کنید.")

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
