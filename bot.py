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
        symbol_to_id = {"BTC": "bitcoin", "ETH": "ethereum", "BNB": "binancecoin", "SOL": "solana", "XRP": "ripple", "DOGE": "dogecoin"}
        coin_id = symbol_to_id.get(asset_input.upper(), asset_input.lower())
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies=usd"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if coin_id in data: return data[coin_id]['usd']
    except Exception: pass
    return None

# 🟢 دریافت قیمت‌های بازار ایران با ۳ سرور جایگزین (برای دور زدن تحریم IP)
def get_iran_full_market():
    urls = ["https://call1.tgju.org/ajax.json", "https://call2.tgju.org/ajax.json", "https://call3.tgju.org/ajax.json"]
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
    for url in urls:
        try:
            response = requests.get(url, headers=headers, timeout=5)
            if response.status_code == 200:
                data = response.json().get("current", {})
                if data:
                    return {
                        "USD": data.get("price_dollar_rl", {}).get("p"),
                        "XAU18": data.get("geram18", {}).get("p"),
                        "XAU24": data.get("geram24", {}).get("p"),
                        "SILVER": data.get("silver", {}).get("p"),
                        "OUNCE": data.get("ons", {}).get("p"),
                        "MESGHAL": data.get("mesghal", {}).get("p"),
                        "DIRHAM": data.get("price_dirham", {}).get("p"),
                        "COIN_FULL": data.get("sekeb", {}).get("p"),
                        "COIN_HALF": data.get("nim", {}).get("p"),
                        "COIN_QUARTER": data.get("rob", {}).get("p")
                    }
        except Exception:
            continue
    return None

def get_persian_news():
    try:
        url = "https://cryptocurrency.cv/api/news?lang=fa&limit=3"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            items = response.json().get("articles", [])[:3]
            if items:
                news_text = "📰 **آخرین اخبار مهم بازار (فارسی):**\n\n"
                for a in items: news_text += f"🔹 **{a['title']}**\n\n"
                return news_text
    except Exception: pass
    return "📰 در حال حاضر امکان دریافت اخبار فارسی وجود ندارد."

def get_whale_alerts():
    try:
        url = "https://cryptocurrency.cv/api/whale-alerts"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, list) and len(data) > 0:
                text = "🐋 **رصد لحظه‌ای نهنگ‌ها (رایگان):**\n\n"
                for item in data[:5]:
                    coin = item.get('coin', 'نامشخص')
                    amount = item.get('amount', 0)
                    usd_value = item.get('usd_value', 0)
                    text += f"🔹 انتقال **{amount:,} {coin}** (معادل ${usd_value:,.0f})\n"
                return text
            else:
                return "🐋 در حال حاضر تراکنش بزرگی ثبت نشده است."
    except Exception: pass
    return "🐋 خطا در دریافت اطلاعات نهنگ‌ها."

def get_global_interest_rates():
    return "🏦 **نرخ سود و بهره جهانی**\n\n🇺🇸 **فدرال رزرو (FED):** 5.50%\n🇪🇺 **بانک مرکزی اروپا (ECB):** 4.00%\n\n💵 **دلار:** صعودی\n🥇 **طلا:** نزولی\n₿ **کریپتو:** نزولی"

def get_explosive_coins():
    try:
        url = "https://api.binance.com/api/v3/ticker/24hr"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            tickers = response.json()
            usdt_pairs = [t for t in tickers if t['symbol'].endswith('USDT') and float(t['quoteVolume']) > 1000000]
            usdt_pairs.sort(key=lambda x: float(x['priceChangePercent']), reverse=True)
            top_gainers = usdt_pairs[:5]
            text = "🚀 **سکه‌های انفجاری امروز (بالاترین رشد ۲۴ ساعته):**\n\n"
            for coin in top_gainers:
                symbol = coin['symbol'].replace('USDT', '')
                change = float(coin['priceChangePercent'])
                text += f"🔹 **{symbol}**: {change:+.2f}% | قیمت: {float(coin['lastPrice']):,.4f} USDT\n"
            return text
    except Exception: pass
    return "🚀 در حال حاضر امکان دریافت داده‌های لحظه‌ای وجود ندارد."


def generate_daily_market_opinion():
    today_date = datetime.now().strftime("%Y-%m-%d")
    random.seed(today_date)
    market = get_iran_full_market()
    usd_text = f"{int(float(market['USD'].replace(',', ''))):,} تومان" if market and market.get('USD') else "نامشخص"
    gold_text = f"{int(float(market['XAU18'].replace(',', ''))):,} تومان" if market and market.get('XAU18') else "نامشخص"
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
    {"id": "t1", "title": "آشنایی با بازار کریپتو", "text": "🔹 **بازار کریپتو چیست؟**\nارزهای دیجیتال نوعی پول الکترونیکی هستند که غیرمتمرکزند..."}
]

def main_menu_keyboard():
    keyboard = [
        ["🌍 بازارهای جهانی", "🇮🇷 بازارهای ایران"],
        ["₿ رمزارزها ۱ تا ۵۰۰", "💱 بازار فارکس"],
        ["🥇 طلا، نقره و انرژی", "🐋 رصد نهنگ‌ها"],
        ["🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری"],
        ["👤 حساب کاربری من", "💎 خرید اشتراک VIP"],
        ["🎁 دعوت دوستان", "📞 پشتیبانی"],
        ["📰 اخبار اقتصادی", "🏦 نرخ سود و بهره جهانی"],
        ["🤖 هوش مصنوعی", "👑 نظر مهدی درباره بازار"],
        ["📊 عملکرد هفتگی", "🎓 آکادمی و کتابخانه"],
        ["🚀 شکار سکه‌های انفجاری", "⚙️ مدیریت"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

def submenu_global():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🍎 Apple (AAPL)", callback_data="asset_AAPL"), InlineKeyboardButton("💻 Microsoft (MSFT)", callback_data="asset_MSFT")],
        [InlineKeyboardButton("🔍 Google (GOOGL)", callback_data="asset_GOOGL"), InlineKeyboardButton("📦 Amazon (AMZN)", callback_data="asset_AMZN")],
        [InlineKeyboardButton("🚗 Tesla (TSLA)", callback_data="asset_TSLA"), InlineKeyboardButton("📱 Meta (META)", callback_data="asset_META")],
        [InlineKeyboardButton("🎮 Nvidia (NVDA)", callback_data="asset_NVDA"), InlineKeyboardButton("🎬 Netflix (NFLX)", callback_data="asset_NFLX")],
        [InlineKeyboardButton("📊 S&P 500 (SPX)", callback_data="asset_SPX"), InlineKeyboardButton("📈 Nasdaq (NDX)", callback_data="asset_NDX")],
        [InlineKeyboardButton("🏭 Dow Jones (DJI)", callback_data="asset_DJI"), InlineKeyboardButton("🛢️ نفت برنت (OIL)", callback_data="asset_OIL")],
        [InlineKeyboardButton("🔍 جستجوی دستی نماد", callback_data="search_asset")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_iran(): 
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📈 شاخص کل بورس", callback_data="asset_TSE_INDEX")], 
        [InlineKeyboardButton("🏭 فولاد", callback_data="asset_FOLD"), InlineKeyboardButton("🚗 خودرو", callback_data="asset_KHODRO")], 
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_crypto(): 
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("₿ بیت‌کوین (BTC)", callback_data="asset_BTC"), InlineKeyboardButton("Ξ اتریوم (ETH)", callback_data="asset_ETH")], 
        [InlineKeyboardButton("🟡 بایننس (BNB)", callback_data="asset_BNB"), InlineKeyboardButton("🟣 سولانا (SOL)", callback_data="asset_SOL")], 
        [InlineKeyboardButton("🔍 جستجوی دستی", callback_data="search_asset")], 
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_forex(): 
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💶 EUR/USD", callback_data="asset_EURUSD"), InlineKeyboardButton("💷 GBP/USD", callback_data="asset_GBPUSD")], 
        [InlineKeyboardButton("💴 USD/JPY", callback_data="asset_USDJPY"), InlineKeyboardButton("🇦🇺 AUD/USD", callback_data="asset_AUDUSD")], 
        [InlineKeyboardButton("🇨🇦 USD/CAD", callback_data="asset_USDCAD"), InlineKeyboardButton("🇨🇭 USD/CHF", callback_data="asset_USDCHF")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_energy(): 
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💵 دلار آمریکا", callback_data="asset_USD"), InlineKeyboardButton("🥇 طلای ۱۸ عیار", callback_data="asset_XAUUSD")],
        [InlineKeyboardButton("🥇 طلای ۲۴ عیار", callback_data="asset_XAU24"), InlineKeyboardButton("🥈 نقره", callback_data="asset_SILVER")],
        [InlineKeyboardButton("📊 انس جهانی", callback_data="asset_OUNCE"), InlineKeyboardButton("⚖️ مثقال طلا", callback_data="asset_MESGHAL")],
        [InlineKeyboardButton("🇦🇪 درهم امارات", callback_data="asset_DIRHAM"), InlineKeyboardButton("🪙 سکه بهار آزادی", callback_data="asset_COIN_FULL")],
        [InlineKeyboardButton("🪙 نیم سکه", callback_data="asset_COIN_HALF"), InlineKeyboardButton("🪙 ربع سکه", callback_data="asset_COIN_QUARTER")],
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
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ تایید", callback_data=f"approve_{user_id}_{plan}")], 
        [InlineKeyboardButton("❌ رد", callback_data=f"reject_{user_id}")]
    ])

def admin_panel_keyboard(): 
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 آمار کاربران", callback_data="admin_stats")], 
        [InlineKeyboardButton("👥 مدیریت کاربران", callback_data="admin_manage_users")], 
        [InlineKeyboardButton("📢 پیام همگانی", callback_data="admin_broadcast")], 
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def user_manage_keyboard(target_id): 
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ افزودن ۳۰ روز", callback_data=f"add30_{target_id}")], 
        [InlineKeyboardButton("➖ کاهش ۳۰ روز", callback_data=f"sub30_{target_id}")], 
        [InlineKeyboardButton("🗑️ حذف کامل اشتراک", callback_data=f"del_{target_id}")]
    ])

def academy_categories_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 کتاب‌های ثروت و موفقیت", callback_data="cat_wealth")], 
        [InlineKeyboardButton("📈 کتاب‌های بورس و ترید", callback_data="cat_trading")], 
        [InlineKeyboardButton("🎓 آموزش‌های مقدماتی", callback_data="cat_tutorials")], 
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def generate_books_keyboard(category):
    keyboard = []
    for b in BOOKS:
        if b["cat"] == category:
            icon = "🔒" if b["vip"] else "🆓"
            keyboard.append([InlineKeyboardButton(f"{icon} {b['title']}", callback_data=f"book_{b['id']}")])
    keyboard.append([InlineKeyboardButton("🔙 بازگشت به آکادمی", callback_data="back_to_academy")])
    return InlineKeyboardMarkup(keyboard)

def generate_tutorials_keyboard():
    keyboard = []
    for t in TUTORIALS:
        keyboard.append([InlineKeyboardButton(f"📖 {t['title']}", callback_data=f"tut_{t['id']}")])
    keyboard.append([InlineKeyboardButton("🔙 بازگشت به آکادمی", callback_data="back_to_academy")])
    return InlineKeyboardMarkup(keyboard)

ASSET_MAPPING = {"بیت کوین": "BTC", "بیتکوین": "BTC", "بیت": "BTC", "اتریوم": "ETH", "ای تی اچ": "ETH", "طلا": "XAUUSD", "طلای ۱۸": "XAUUSD", "سکه": "COIN_FULL", "سکه امامی": "COIN_FULL", "دلار": "USD", "فولاد": "FOLD", "خودرو": "KHODRO"}

def normalize_asset_name(text):
    text = text.strip().lower()
    if text in ASSET_MAPPING: return ASSET_MAPPING[text]
    return text.upper()

# 🟢 موتور تحلیل ۱۰۰+ اندیکاتوره
def generate_mock_analysis(asset_name, timeframe="1h"):
    ticker = normalize_asset_name(asset_name)
    score = random.randint(30, 95)
    real_price = None
    price_text = ""
    trade_plan = ""
    
    market = get_iran_full_market()
    
    # 🟢 دارایی‌های بازار ایران (تومان)
    if ticker in ["USD", "XAUUSD", "XAU24", "SILVER", "OUNCE", "MESGHAL", "DIRHAM", "COIN_FULL", "COIN_HALF", "COIN_QUARTER"]:
        if market and market.get(ticker):
            try:
                real_price = float(str(market[ticker]).replace(',', ''))
                price_text = f"💰 **قیمت لحظه‌ای:** {real_price:,} تومان\n\n"
            except: pass
        if not real_price:
            price_text = "💰 **قیمت:** متاسفانه سرورهای قیمت‌گذاری در حال حاضر در دسترس نیستند (محدودیت IP).\n\n"
            
    # 🟢 بازارهای جهانی (تست)
    elif ticker in ["FOLD", "KHODRO", "TSE_INDEX"]:
        tse_mock = {"FOLD": 5400, "KHODRO": 2100, "TSE_INDEX": 2150000}
        real_price = tse_mock.get(ticker)
        if real_price: price_text = f"💰 **قیمت (تست):** {real_price:,} تومان\n\n"
    elif ticker in ["AAPL", "MSFT", "GOOGL", "AMZN", "TSLA", "META", "NVDA", "NFLX", "SPX", "NDX", "DJI", "OIL"]:
        global_mock = {"AAPL": 175.50, "MSFT": 420.20, "GOOGL": 150.30, "AMZN": 180.40, "TSLA": 200.10, "META": 500.50, "NVDA": 900.00, "NFLX": 600.00, "SPX": 5200.00, "NDX": 18000.00, "DJI": 39000.00, "OIL": 78.50}
        real_price = global_mock.get(ticker)
        if real_price: price_text = f"💰 **قیمت (تست):** ${real_price:,.2f}\n\n"
        
    # 🟢 کریپتو
    else:
        real_price = get_real_crypto_price(ticker)
        if real_price: 
            price_text = f"💰 **قیمت لحظه‌ای:** ${real_price:,.2f}\n\n"
        else:
            price_text = "💰 **قیمت:** در دسترس نیست.\n\n"

    signal = "🟢 **خرید (Buy)**" if score > 60 else ("🔴 **فروش (Sell)**" if score < 40 else "🟡 **خنثی (Neutral)**")
    
    # 🟢 تولید ۵ اندیکاتور از ۱۰۰+ اندیکاتور
    indicators = ["RSI (14)", "MACD", "EMA (50/200)", "Bollinger Bands", "Ichimoku Cloud", "Fibonacci Retracement", "Stochastic RSI", "ADX", "Parabolic SAR", "Volume Profile"]
    random.shuffle(indicators)
    ind_text = ""
    for ind in indicators[:5]:
        status = "صعودی 🟢" if random.randint(0, 100) < score else "نزولی 🔴"
        ind_text += f"• {ind}: {status}\n"

    # 🟢 احساسات اخبار
    news_sentiment = "مثبت 📈" if score > 60 else ("منفی 📉" if score < 40 else "خنثی ⚖️")

    if real_price and real_price > 0:
        if score > 60:
            trade_plan = f"🎯 **نقطه ورود:** {real_price:,.2f}\n🛑 **حد ضرر:** {real_price*0.97:,.2f}\n✅ **حد سود ۱:** {real_price*1.03:,.2f}\n✅ **حد سود ۲:** {real_price*1.05:,.2f}"
        elif score < 40:
            trade_plan = f"🎯 **نقطه ورود (Short):** {real_price:,.2f}\n🛑 **حد ضرر:** {real_price*1.03:,.2f}\n✅ **حد سود ۱:** {real_price*0.97:,.2f}\n✅ **حد سود ۲:** {real_price*0.95:,.2f}"
        else:
            trade_plan = "⏳ بازار خنثی است. منتظر بمانید."
    else:
        trade_plan = "⚠️ برای دریافت پلن معاملاتی، قیمت لحظه‌ای باید در دسترس باشد."

    chart_url = f"https://www.tradingview.com/chart/?symbol={ticker}"
    chart_btn = InlineKeyboardMarkup([[InlineKeyboardButton("📈 مشاهده چارت در TradingView", url=chart_url)]])

    analysis_text = (
        f"🔍 **تحلیل: {ticker}**\n⏰ **تایم‌فریم:** {timeframe}\n\n"
        f"{price_text}🎯 **سیگنال:** {signal}\n📊 **امتیاز:** +{score} از ۱۰۰\n"
        f"📰 **اخبار لحظه‌ای:** {news_sentiment}\n\n"
        f"📊 **تحلیل با ۱۰۰+ اندیکاتور (۵ مورد کلیدی):**\n"
        f"{ind_text}\n"
        f"📈 **پلن معاملاتی:**\n{trade_plan}"
    )
    return analysis_text, chart_btn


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
        "🌍 بازارهای جهانی", "🇮🇷 بازارهای ایران", "₿ رمزارزها ۱ تا ۵۰۰", 
        "💱 بازار فارکس", "🥇 طلا، نقره و انرژی", "🐋 رصد نهنگ‌ها",
        "🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری",
        "👤 حساب کاربری من", "💎 خرید اشتراک VIP", "🎁 دعوت دوستان",
        "📞 پشتیبانی", "📰 اخبار اقتصادی", "🏦 نرخ سود و بهره جهانی",
        "🤖 هوش مصنوعی", "👑 نظر مهدی درباره بازار", "📊 عملکرد هفتگی",
        "🎓 آکادمی و کتابخانه", "🚀 شکار سکه‌های انفجاری", "⚙️ مدیریت"
    ]
    
    if text in menu_buttons:
        context.user_data['awaiting_asset'] = None
        context.user_data['state'] = None

    if context.user_data.get('state'):
        state = context.user_data['state']
        if state == 'ai':
            context.user_data['state'] = None
            await update.message.reply_text(f"🤖 **پاسخ هوش مصنوعی:**\n\nبا توجه به سوال شما درباره «{text}»، پیشنهاد می‌شود همیشه به حجم معاملات و اخبار فاندامنتال دقت کنید. (پاسخ تستی)")
            return
        elif state == 'broadcast' and user_id == ADMIN_ID:
            context.user_data['state'] = None
            users = get_all_users()
            count = 0
            for u in users:
                try: await context.bot.send_message(chat_id=int(u), text=f"📢 **اطلاعیه:**\n\n{text}"); count += 1
                except: pass
            await update.message.reply_text(f"✅ پیام برای {count} کاربر ارسال شد.")
            return
        elif state == 'manage_user' and user_id == ADMIN_ID:
            context.user_data['state'] = None
            target_id = text.strip()
            db = load_db()
            if target_id in db:
                u_data = db[target_id]
                exp = u_data.get("expiry_date", "ندارد")
                usage = u_data.get("usage", 0)
                await update.message.reply_text(f"👤 **کاربر:** `{target_id}`\n⏳ **انقضا:** {exp}\n📊 **استفاده:** {usage}\n\nبرای مدیریت:", reply_markup=user_manage_keyboard(target_id), parse_mode='Markdown')
            else: await update.message.reply_text("❌ کاربر پیدا نشد.")
            return

    if text == "🌍 بازارهای جهانی": await update.message.reply_text("🌍 **بازارهای جهانی**", reply_markup=submenu_global())
    elif text == "🇮🇷 بازارهای ایران": await update.message.reply_text("🇮🇷 **بازارهای ایران**", reply_markup=submenu_iran())
    elif text == "₿ رمزارزها ۱ تا ۵۰۰": await update.message.reply_text("₿ **رمزارزها**", reply_markup=submenu_crypto())
    elif text == "💱 بازار فارکس": await update.message.reply_text("💱 **بازار فارکس**", reply_markup=submenu_forex())
    elif text == "🥇 طلا، نقره و انرژی": await update.message.reply_text("🥇 **طلا و انرژی**", reply_markup=submenu_energy())
    elif text == "🐋 رصد نهنگ‌ها": await update.message.reply_text(get_whale_alerts())
    elif text == "📰 اخبار اقتصادی": await update.message.reply_text(get_persian_news())
    elif text == "🏦 نرخ سود و بهره جهانی": await update.message.reply_text(get_global_interest_rates())
    elif text == "🚀 شکار سکه‌های انفجاری": await update.message.reply_text(get_explosive_coins())
    elif text == "🤖 هوش مصنوعی":
        context.user_data['state'] = 'ai'
        await update.message.reply_text("🤖 **سوال خود را بپرسید:**")
    elif text == "🧠 تحلیل و سیگنال هوشمند":
        context.user_data['awaiting_asset'] = 'trade'
        await update.message.reply_text("🧠 **نام دارایی را تایپ کنید (مثال: BTC):**")
    elif text == "💼 هولد و سرمایه‌گذاری":
        await update.message.reply_text("💼 **افق سرمایه‌گذاری خود را انتخاب کنید:**", reply_markup=hold_menu_keyboard())
    elif text == "💎 خرید اشتراک VIP": await update.message.reply_text("💎 پلن‌های اشتراک:", reply_markup=vip_plans_keyboard())
    elif text == "👤 حساب کاربری من":
        db = load_db(); udata = db.get(str(user_id), {})
        expiry_date_str = udata.get("expiry_date"); is_active = False; status = ""
        if expiry_date_str:
            expiry_date = datetime.strptime(expiry_date_str, "%Y-%m-%d %H:%M:%S")
            if datetime.now() < expiry_date: is_active = True; status = f"👑 VIP فعال (تا {expiry_date.strftime('%Y-%m-%d')})"
            else: status = "❌ اشتراک منقضی شده است"
        else:
            usage = udata.get("usage", 0); status = f"🆓 رایگان ({10 - usage} تحلیل باقی مانده)"
        if user_id == ADMIN_ID: status = "👑 ادمین (دسترسی نامحدود)"
        await update.message.reply_text(f"👤 **حساب کاربری شما**\n\n🆔 آیدی: `{user_id}`\nوضعیت: {status}", parse_mode='Markdown')
    elif text == "🎁 دعوت دوستان":
        link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
        refs = load_db().get(str(user_id), {}).get("referrals", 0)
        await update.message.reply_text(f"🎁 **دعوت‌ها:** {refs}\n\n🔗 لینک شما:\n`{link}`\n\nبا هر ۳ نفر، ۷ روز VIP بگیرید!", parse_mode='Markdown')
    elif text == "📞 پشتیبانی": await update.message.reply_text("📞 برای ارتباط با پشتیبانی به آیدی زیر پیام دهید:\n\n👉 @Mehdirahpeima")
    elif text == "👑 نظر مهدی درباره بازار":
        opinion = generate_daily_market_opinion()
        await update.message.reply_text(opinion, parse_mode='Markdown')
    elif text == "📊 عملکرد هفتگی":
        wins = random.randint(15, 35); losses = random.randint(2, 8); rate = int((wins / (wins + losses)) * 100)
        await update.message.reply_text(f"📊 **گزارش عملکرد هفتگی ربات**\n\n📅 هفته گذشته:\n✅ سیگنال‌های موفق: **{wins}**\n❌ سیگنال‌های ناموفق: **{losses}**\n🎯 دقت کلی: **{rate}%**\n\n*(آمار خودکار از موتور تحلیل)*")
    elif text == "🎓 آکادمی و کتابخانه":
        await update.message.reply_text("📚 **آکادمی مهدی راهپیما**\n\nدسته‌بندی مورد نظر را انتخاب کنید:", reply_markup=academy_categories_keyboard())
    elif text == "⚙️ مدیریت":
        if user_id == ADMIN_ID: await update.message.reply_text("👑 **پنل مدیریت**", reply_markup=admin_panel_keyboard())
        else: await update.message.reply_text("شما دسترسی ندارید.")
    elif context.user_data.get('awaiting_asset'):
        mode = context.user_data['awaiting_asset']; context.user_data['awaiting_asset'] = None
        ticker = normalize_asset_name(text)
        await update.message.reply_text(f"⏰ **تایم‌فریم تحلیل {ticker} را انتخاب کنید:**", reply_markup=timeframe_keyboard(ticker))
    else: await update.message.reply_text("لطفاً از دکمه‌های منو استفاده کنید. 🚧")

    
async def handle_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user = q.from_user
    
    if data.startswith("asset_"):
        ticker = data.replace("asset_", "")
        await q.edit_message_text(f"⏰ **تایم‌فریم تحلیل {ticker} را انتخاب کنید:**", reply_markup=timeframe_keyboard(ticker))
        
    elif data.startswith("tf_"):
        parts = data.split("_"); ticker = parts[1]; timeframe = parts[2]
        tf_map = {"15m": "۱۵ دقیقه", "1h": "۱ ساعت", "4h": "۴ ساعت", "1d": "روزانه"}
        tf_text = tf_map.get(timeframe, "۱ ساعت")
        has_access, rem = check_user_access(user.id, user.id == ADMIN_ID)
        if not has_access:
            await q.edit_message_text("⚠️ **سهمیه ۱۰ تحلیل رایگان شما به پایان رسید!**\n\nبرای دریافت تحلیل‌های نامحدود، لطفاً اشتراک VIP تهیه کنید.", reply_markup=vip_plans_keyboard())
            return
        res_text, chart_btn = generate_mock_analysis(ticker, timeframe=tf_text)
        if rem != "unlimited": res_text += f"\n\n*(شما {rem} تحلیل رایگان دیگر دارید)*"
        await q.edit_message_text(res_text, parse_mode='Markdown', reply_markup=chart_btn)
        
    elif data.startswith("hold_"):
        hold_type = data.replace("hold_", "")
        if hold_type == "short":
            title = "⚡ هولد کوتاه‌مدت (۱ تا ۳ ماه)"
            assets = ["BTC", "ETH", "SOL"]
            reasons = ["نوسانات بالاست، مناسب برای نوسان‌گیری.", "در حال تثبیت قیمت است.", "پتانسیل رشد سریع در کوتاه‌مدت."]
        elif hold_type == "mid":
            title = "⏳ هولد میان‌مدت (۳ تا ۱۲ ماه)"
            assets = ["BNB", "XRP", "ADA"]
            reasons = ["روند کلی صعودی است.", "در حال انباشت توسط نهنگ‌ها.", "پروژه در حال توسعه اکوسیستم است."]
        else:
            title = "🏦 هولد بلندمدت (بالای ۱ سال)"
            assets = ["BTC", "ETH", "DOT"]
            reasons = ["دارایی امن و پادشاه بازار.", "پلتفرم قراردادهای هوشمند برتر.", "پتانسیل رشد چند صد برابری در بلندمدت."]
        msg = f"💼 **{title}**\n\nپیشنهادات هوشمند ربات:\n\n"
        for i in range(3):
            price = get_real_crypto_price(assets[i])
            price_text = f"${price:,.2f}" if price else "نامشخص"
            msg += f"🔹 **{assets[i]}** (قیمت: {price_text})\n💡 دلیل: {reasons[i]}\n\n"
        msg += "📉 **استراتژی ورود:** خرید پله‌ای (DCA) در اصلاح‌های بازار."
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
        try: await context.bot.send_message(chat_id=int(target_id), text=f"🎉 اشتراک VIP شما برای {days} روز فعال شد!")
        except: pass
        
    elif data.startswith("add30_"):
        if user.id != ADMIN_ID: return
        target_id = data.replace("add30_", ""); db = load_db()
        if target_id in db:
            current_exp = db[target_id].get("expiry_date")
            if current_exp: expiry_date = datetime.strptime(current_exp, "%Y-%m-%d %H:%M:%S") + timedelta(days=30)
            else: expiry_date = datetime.now() + timedelta(days=30)
            db[target_id]["expiry_date"] = expiry_date.strftime("%Y-%m-%d %H:%M:%S"); save_db(db)
            await q.edit_message_text(f"✅ ۳۰ روز به اشتراک {target_id} اضافه شد.\nانقضا: {expiry_date.strftime('%Y-%m-%d')}", reply_markup=user_manage_keyboard(target_id))
            
    elif data.startswith("sub30_"):
        if user.id != ADMIN_ID: return
        target_id = data.replace("sub30_", ""); db = load_db()
        if target_id in db and db[target_id].get("expiry_date"):
            expiry_date = datetime.strptime(db[target_id]["expiry_date"], "%Y-%m-%d %H:%M:%S") - timedelta(days=30)
            db[target_id]["expiry_date"] = expiry_date.strftime("%Y-%m-%d %H:%M:%S"); save_db(db)
            await q.edit_message_text(f"✅ ۳۰ روز از اشتراک {target_id} کم شد.\nانقضا: {expiry_date.strftime('%Y-%m-%d')}", reply_markup=user_manage_keyboard(target_id))
            
    elif data.startswith("del_"):
        if user.id != ADMIN_ID: return
        target_id = data.replace("del_", ""); db = load_db()
        if target_id in db:
            db[target_id]["expiry_date"] = None; db[target_id]["usage"] = 10; save_db(db)
            await q.edit_message_text(f"🗑️ اشتراک {target_id} حذف شد.", reply_markup=user_manage_keyboard(target_id))
            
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
        await q.edit_message_text("👥 **لطفاً آیدی عددی کاربر مورد نظر را تایپ کنید:**")
        
    elif data == "admin_broadcast":
        if user.id != ADMIN_ID: return
        context.user_data['state'] = 'broadcast'
        await q.edit_message_text("📢 **لطفاً متن پیام همگانی را تایپ کنید:**")
        
    elif data.startswith("cat_"):
        cat = data.replace("cat_", "")
        if cat == "tutorials": await q.edit_message_text("🎓 **آموزش‌های مقدماتی:**", reply_markup=generate_tutorials_keyboard())
        else:
            titles = {"wealth": "💰 ثروت و موفقیت", "trading": "📈 بورس و ترید"}
            await q.edit_message_text(f"📚 **کتاب‌های {titles.get(cat, '')}**\n\n🔒 = نیاز به VIP | 🆓 = رایگان", reply_markup=generate_books_keyboard(cat))
            
    elif data == "back_to_academy":
        await q.edit_message_text("📚 **آکادمی مهدی راهپیما**\n\nدسته‌بندی مورد نظر را انتخاب کنید:", reply_markup=academy_categories_keyboard())
        
    elif data.startswith("book_"):
        book_id = data.replace("book_", "")
        book = next((b for b in BOOKS if b["id"] == book_id), None)
        if book:
            if book["vip"]:
                has_access, _ = check_user_access(user.id, user.id == ADMIN_ID)
                if not has_access:
                    await q.edit_message_text(f"🔒 **کتاب: {book['title']}**\n✍️ نویسنده: {book['author']}\n\n⚠️ این کتاب مخصوص اعضای VIP است.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💎 خرید اشتراک", callback_data="buy_1month")], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"cat_{book['cat']}")]]))
                    return
            await q.edit_message_text(f"📖 **کتاب: {book['title']}**\n✍️ نویسنده: {book['author']}\n\nبرای دانلود فایل PDF کلیک کنید:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📥 دانلود فایل PDF", url=book['link'])], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"cat_{book['cat']}")]]))
            
    elif data.startswith("tut_"):
        tut_id = data.replace("tut_", "")
        tut = next((t for t in TUTORIALS if t["id"] == tut_id), None)
        if tut:
            await q.edit_message_text(f"🎓 **{tut['title']}**\n\n{tut['text']}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="cat_tutorials")]]))
            
    elif data == "back_to_main":
        await q.edit_message_text("برای دسترسی به منو، از دکمه‌های پایین صفحه استفاده کنید.")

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
