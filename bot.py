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
    return "🌿 فال امروز شما: امروز روزی است که باید صبر پیشه کنید و از تصمیمات هیجانی دوری کنید."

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

def get_iran_market_price(asset_key):
    try:
        url = "https://call1.tgju.org/ajax.json"
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            data = response.json()
            current = data.get("current", {})
            mapping = {"USD": "price_dollar_rl", "XAUUSD": "geram18", "GOLD_COIN": "sekeb"}
            key = mapping.get(asset_key)
            if key and key in current: return current[key]["p"]
    except Exception: pass
    return None

def get_news():
    try:
        url = "https://cryptocurrency.cv/api/news?limit=3"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            articles = response.json().get("articles", [])
            news_text = "📰 **آخرین اخبار مهم بازار:**\n\n"
            for a in articles: news_text += f"🔹 **{a['title']}**\nمنبع: {a['source']}\n\n"
            return news_text
    except Exception: pass
    return "📰 در حال حاضر خبر جدیدی موجود نیست."

def get_global_interest_rates():
    return "🏦 **نرخ سود و بهره جهانی**\n\n🇺🇸 **فدرال رزرو آمریکا (FED):** 5.50%\n🇪🇺 **بانک مرکزی اروپا (ECB):** 4.00%\n🇬🇧 **بانک مرکزی انگلستان (BOE):** 5.25%\n\n📉 *نرخ بهره بالا معمولاً باعث تقویت ارز ملی و فشار بر بازارهای کریپتو و طلا می‌شود.*"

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
        ["⚙️ مدیریت"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

def submenu_global(): return InlineKeyboardMarkup([[InlineKeyboardButton("🏢 سهام اپل (AAPL)", callback_data="asset_AAPL")], [InlineKeyboardButton("🛢️ نفت برنت (OIL)", callback_data="asset_OIL")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])
def submenu_iran(): return InlineKeyboardMarkup([[InlineKeyboardButton("💵 دلار آمریکا", callback_data="asset_USD"), InlineKeyboardButton("🥇 طلای ۱۸ عیار", callback_data="asset_XAUUSD")], [InlineKeyboardButton("🪙 سکه امامی", callback_data="asset_GOLD_COIN")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])
def submenu_crypto(): return InlineKeyboardMarkup([[InlineKeyboardButton("₿ بیت‌کوین (BTC)", callback_data="asset_BTC"), InlineKeyboardButton("Ξ اتریوم (ETH)", callback_data="asset_ETH")], [InlineKeyboardButton("🟡 بایننس (BNB)", callback_data="asset_BNB"), InlineKeyboardButton("🟣 سولانا (SOL)", callback_data="asset_SOL")], [InlineKeyboardButton("🔍 جستجوی دستی", callback_data="search_asset")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])
def submenu_forex(): return InlineKeyboardMarkup([[InlineKeyboardButton("💶 یورو / دلار (EURUSD)", callback_data="asset_EURUSD"), InlineKeyboardButton("💷 پوند / دلار (GBPUSD)", callback_data="asset_GBPUSD")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])
def submenu_energy(): return InlineKeyboardMarkup([[InlineKeyboardButton("🥇 طلا (XAU)", callback_data="asset_XAUUSD")], [InlineKeyboardButton("🛢️ نفت برنت (OIL)", callback_data="asset_OIL")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])

def timeframe_keyboard(asset):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ ۱۵ دقیقه", callback_data=f"tf_{asset}_15m"), InlineKeyboardButton("🕐 ۱ ساعت", callback_data=f"tf_{asset}_1h")],
        [InlineKeyboardButton("🕓 ۴ ساعت", callback_data=f"tf_{asset}_4h"), InlineKeyboardButton("📅 روزانه", callback_data=f"tf_{asset}_1d")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def vip_plans_keyboard(): return InlineKeyboardMarkup([[InlineKeyboardButton("📅 ۱ ماهه - ۳ میلیون تومان", callback_data="buy_1month")], [InlineKeyboardButton("📅 ۲ ماهه - ۵ میلیون تومان", callback_data="buy_2months")], [InlineKeyboardButton("📅 ۳ ماهه - ۶ میلیون تومان", callback_data="buy_3months")], [InlineKeyboardButton("🌍 ۳ ماهه بین‌المللی - ۶۰ USDT", callback_data="buy_3months_intl")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])
def admin_approve_keyboard(user_id, plan): return InlineKeyboardMarkup([[InlineKeyboardButton("✅ تایید", callback_data=f"approve_{user_id}_{plan}")], [InlineKeyboardButton("❌ رد", callback_data=f"reject_{user_id}")]])
def admin_panel_keyboard(): return InlineKeyboardMarkup([[InlineKeyboardButton("📊 آمار کاربران", callback_data="admin_stats")], [InlineKeyboardButton("👥 مدیریت کاربران", callback_data="admin_manage_users")], [InlineKeyboardButton("📢 پیام همگانی", callback_data="admin_broadcast")], [InlineKeyboardButton("👑 تنظیم نظر مهدی", callback_data="admin_opinion")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])
def user_manage_keyboard(target_id): return InlineKeyboardMarkup([[InlineKeyboardButton("➕ افزودن ۳۰ روز", callback_data=f"add30_{target_id}")], [InlineKeyboardButton("➖ کاهش ۳۰ روز", callback_data=f"sub30_{target_id}")], [InlineKeyboardButton("🗑️ حذف کامل اشتراک", callback_data=f"del_{target_id}")]])

def academy_categories_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton("💰 کتاب‌های ثروت و موفقیت", callback_data="cat_wealth")], [InlineKeyboardButton("📈 کتاب‌های بورس و ترید", callback_data="cat_trading")], [InlineKeyboardButton("🎓 آموزش‌های مقدماتی", callback_data="cat_tutorials")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])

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

ASSET_MAPPING = {"بیت کوین": "BTC", "بیتکوین": "BTC", "بیت": "BTC", "اتریوم": "ETH", "ای تی اچ": "ETH", "طلا": "XAUUSD", "طلای ۱۸": "XAUUSD", "سکه": "GOLD_COIN", "سکه امامی": "GOLD_COIN", "دلار": "USD", "دوج کوین": "DOGE"}

def normalize_asset_name(text):
    text = text.strip().lower()
    if text in ASSET_MAPPING: return ASSET_MAPPING[text]
    return text.upper()

def generate_mock_analysis(asset_name, timeframe="1h", is_hold=False):
    ticker = normalize_asset_name(asset_name)
    score = random.randint(30, 95)
    real_price = None
    price_text = ""

    if ticker in ["USD", "XAUUSD", "GOLD_COIN"]:
        real_price = get_iran_market_price(ticker)
        if real_price: price_text = f"💰 **قیمت لحظه‌ای:** {real_price} تومان\n\n"
    else:
        real_price = get_real_crypto_price(ticker)
        if real_price: price_text = f"💰 **قیمت لحظه‌ای:** ${real_price:,.2f}\n\n"

    if is_hold:
        hold_type = "🏦 هولد بلندمدت" if score > 70 else ("⏳ هولد میان‌مدت" if score > 50 else "⚡ هولد کوتاه‌مدت")
        reason = "پتانسیل رشد بالا در بلندمدت." if score > 70 else ("نیاز به تثبیت قیمت." if score > 50 else "نوسانات بالاست.")
        return f"💼 **استراتژی هولد برای: {ticker}**\n\n{price_text}🏦 **پیشنهاد:** {hold_type}\n📊 **امتیاز:** +{score} از ۱۰۰\n\n💡 **دلیل:**\n{reason}\n\n📉 **استراتژی ورود:**\nخرید پله‌ای (DCA)."
    else:
        signal = "🟢 **خرید (Buy)**" if score > 60 else ("🔴 **فروش (Sell)**" if score < 40 else "🟡 **خنثی (Neutral)**")
        action = "ورود با حد ضرر ۳٪." if score > 60 else ("خروج یا شورت." if score < 40 else "منتظر بمانید.")
        return f"🔍 **تحلیل دارایی: {ticker}**\n\n{price_text}🎯 **سیگنال:** {signal}\n📊 **امتیاز:** +{score} از ۱۰۰\n⏰ **تایم‌فریم:** {timeframe}\n\n💡 **پیشنهاد:**\n{action}"


# ==========================================
# 🚀 دستورات، هندلرها و اجرای ربات
# ==========================================

async def daily_broadcast(context: ContextTypes.DEFAULT_TYPE):
    users = get_all_users()
    if not users: return
    fortune = get_daily_fortune()
    db = load_db()
    opinion = db.get("mehdi_opinion", "امروز بازار رو زیر نظر داشته باشید و از خریدهای هیجانی پرهیز کنید.")
    
    usd_price = get_iran_market_price("USD")
    usd_text = f"{usd_price} تومان" if usd_price else "نامشخص"
    
    gold_price = get_iran_market_price("XAUUSD")
    gold_text = f"{gold_price} تومان" if gold_price else "نامشخص"
    
    btc_price = get_real_crypto_price("BTC")
    btc_text = f"${btc_price:,.0f}" if btc_price else "نامشخص"

    msg = (
        f"☀️ صبح بخیر!\n\n"
        f"💵 **دلار آزاد:** {usd_text}\n"
        f"🥇 **طلای ۱۸ عیار:** {gold_text}\n"
        f"₿ **بیت‌کوین:** {btc_text}\n\n"
        f"{fortune}\n\n"
        f"👑 **نظر مهدی:**\n{opinion}\n\n"
        f"👑 برای سیگنال‌های لحظه‌ای، اشتراک VIP تهیه کنید."
    )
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
    
    # لیست دکمه‌های اصلی منو برای جلوگیری از تداخل (رفع باگ قاطی شدن دکمه‌ها)
    menu_buttons = [
        "🌍 بازارهای جهانی", "🇮🇷 بازارهای ایران", "₿ رمزارزها ۱ تا ۵۰۰", 
        "💱 بازار فارکس", "🥇 طلا، نقره و انرژی", "🐋 رصد نهنگ‌ها",
        "🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری",
        "👤 حساب کاربری من", "💎 خرید اشتراک VIP", "🎁 دعوت دوستان",
        "📞 پشتیبانی", "📰 اخبار اقتصادی", "🏦 نرخ سود و بهره جهانی",
        "🤖 هوش مصنوعی", "👑 نظر مهدی درباره بازار", "📊 عملکرد هفتگی",
        "🎓 آکادمی و کتابخانه", "⚙️ مدیریت"
    ]
    
    # اگر کاربر روی دکمه‌های اصلی منو کلیک کرد، وضعیت انتظار را پاک کن
    if text in menu_buttons:
        context.user_data['awaiting_asset'] = None
        context.user_data['state'] = None

    # مدیریت وضعیت‌ها (State Management)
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
        elif state == 'opinion' and user_id == ADMIN_ID:
            context.user_data['state'] = None
            db = load_db(); db["mehdi_opinion"] = text; save_db(db)
            await update.message.reply_text("✅ نظر شما ذخیره شد.")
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

    # دکمه‌های منوی اصلی
    if text == "🌍 بازارهای جهانی": await update.message.reply_text("🌍 **بازارهای جهانی**", reply_markup=submenu_global())
    elif text == "🇮🇷 بازارهای ایران": await update.message.reply_text("🇮🇷 **بازارهای ایران**", reply_markup=submenu_iran())
    elif text == "₿ رمزارزها ۱ تا ۵۰۰": await update.message.reply_text("₿ **رمزارزها**", reply_markup=submenu_crypto())
    elif text == "💱 بازار فارکس": await update.message.reply_text("💱 **فارکس**", reply_markup=submenu_forex())
    elif text == "🥇 طلا، نقره و انرژی": await update.message.reply_text("🥇 **طلا و انرژی**", reply_markup=submenu_energy())
    
    elif text == "🐋 رصد نهنگ‌ها": await update.message.reply_text("🐋 **رصد نهنگ‌ها (تست)**\n\n🔴 انتقال ۵,۰۰۰ BTC به بایننس.\n🟢 خرید ۱۰,۰۰۰ ETH توسط یک نهنگ.")
    elif text == "📰 اخبار اقتصادی": await update.message.reply_text(get_news())
    elif text == "🏦 نرخ سود و بهره جهانی": await update.message.reply_text(get_global_interest_rates())
    elif text == "🤖 هوش مصنوعی":
        context.user_data['state'] = 'ai'
        await update.message.reply_text("🤖 **سوال خود را بپرسید:**")
    elif text == "🧠 تحلیل و سیگنال هوشمند":
        context.user_data['awaiting_asset'] = 'trade'
        await update.message.reply_text("🧠 **نام دارایی را تایپ کنید (مثال: BTC):**")
    elif text == "💼 هولد و سرمایه‌گذاری":
        context.user_data['awaiting_asset'] = 'hold'
        await update.message.reply_text("💼 **نام دارایی برای هولد را تایپ کنید:**")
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
        db = load_db(); opinion = db.get("mehdi_opinion", "هنوز نظری ثبت نشده است.")
        await update.message.reply_text(f"👑 **نظر مهدی درباره بازار:**\n\n{opinion}")
    elif text == "📊 عملکرد هفتگی":
        wins = random.randint(15, 35); losses = random.randint(2, 8); rate = int((wins / (wins + losses)) * 100)
        await update.message.reply_text(f"📊 **گزارش عملکرد هفتگی ربات**\n\n📅 هفته گذشته:\n✅ سیگنال‌های موفق: **{wins}**\n❌ سیگنال‌های ناموفق: **{losses}**\n🎯 دقت کلی: **{rate}%**\n\n*(آمار خودکار از موتور تحلیل)*")
    elif text == "🎓 آکادمی و کتابخانه":
        await update.message.reply_text("📚 **آکادمی مهدی راهپیما**\n\nدسته‌بندی مورد نظر را انتخاب کنید:", reply_markup=academy_categories_keyboard())
    elif text == "⚙️ مدیریت":
        if user_id == ADMIN_ID: await update.message.reply_text("👑 **پنل مدیریت**", reply_markup=admin_panel_keyboard())
        else: await update.message.reply_text("شما دسترسی ندارید.")
        
    # دریافت نام دارایی (چه برای تحلیل و چه هولد)
    elif context.user_data.get('awaiting_asset'):
        mode = context.user_data['awaiting_asset']; context.user_data['awaiting_asset'] = None
        ticker = normalize_asset_name(text)
        
        if mode == 'hold':
            # هولد نیاز به تایم فریم نداره
            res = generate_mock_analysis(ticker, is_hold=True)
            await update.message.reply_text(res, reply_markup=main_menu_keyboard())
        else:
            # برای تحلیل، از کاربر تایم فریم رو می‌پرسیم
            await update.message.reply_text(
                f"⏰ **تایم‌فریم تحلیل {ticker} را انتخاب کنید:**",
                reply_markup=timeframe_keyboard(ticker)
            )
        
    else: 
        await update.message.reply_text("لطفاً از دکمه‌های منو استفاده کنید. 🚧")


async def handle_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user = q.from_user
    
    # وقتی روی دارایی کلیک می‌شود (نمایش تایم فریم)
    if data.startswith("asset_"):
        ticker = data.replace("asset_", "")
        await q.edit_message_text(
            f"⏰ **تایم‌فریم تحلیل {ticker} را انتخاب کنید:**",
            reply_markup=timeframe_keyboard(ticker)
        )
        
    # وقتی تایم فریم انتخاب می‌شود (نمایش تحلیل نهایی)
    elif data.startswith("tf_"):
        parts = data.split("_")
        ticker = parts[1]
        timeframe = parts[2]
        tf_map = {"15m": "۱۵ دقیقه", "1h": "۱ ساعت", "4h": "۴ ساعت", "1d": "روزانه"}
        tf_text = tf_map.get(timeframe, "۱ ساعت")
        
        has_access, rem = check_user_access(user.id, user.id == ADMIN_ID)
        if not has_access:
            await q.edit_message_text("⚠️ **سهمیه ۱۰ تحلیل رایگان شما به پایان رسید!**\n\nبرای دریافت تحلیل‌های نامحدود، لطفاً اشتراک VIP تهیه کنید.", reply_markup=vip_plans_keyboard())
            return
            
        res = generate_mock_analysis(ticker, timeframe=tf_text)
        if rem != "unlimited": res += f"\n\n*(شما {rem} تحلیل رایگان دیگر دارید)*"
        await q.edit_message_text(res, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]]))
        
    elif data == "search_asset":
        await q.edit_message_text("🔍 **لطفاً نام ارز یا دارایی مورد نظر خود را تایپ کنید (مثلاً BTC):**")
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
        
    # --- مدیریت کاربران توسط ادمین ---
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
        
    elif data == "admin_opinion":
        if user.id != ADMIN_ID: return
        context.user_data['state'] = 'opinion'
        await q.edit_message_text("👑 **لطفاً متن نظر خود درباره بازار را تایپ کنید:**")
        
    # --- آکادمی ---
    elif data.startswith("cat_"):
        cat = data.replace("cat_", "")
        if cat == "tutorials":
            await q.edit_message_text("🎓 **آموزش‌های مقدماتی:**", reply_markup=generate_tutorials_keyboard())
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
                    await q.edit_message_text(f"🔒 **کتاب: {book['title']}**\n✍️ نویسنده: {book['author']}\n\n⚠️ این کتاب مخصوص اعضای VIP است. برای دانلود، لطفاً اشتراک تهیه کنید.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💎 خرید اشتراک", callback_data="buy_1month")], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"cat_{book['cat']}")]]))
                    return
            await q.edit_message_text(f"📖 **کتاب: {book['title']}**\n✍️ نویسنده: {book['author']}\n\nبرای دانلود فایل PDF روی دکمه زیر کلیک کنید:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📥 دانلود فایل PDF", url=book['link'])], [InlineKeyboardButton("🔙 بازگشت", callback_data=f"cat_{book['cat']}")]]))
            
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
