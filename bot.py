import logging
import random
import json
import os
import requests
from datetime import time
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
def home():
    return "Bot is Alive!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app_web.run(host='0.0.0.0', port=port)

def load_db():
    if not os.path.exists(DB_FILE):
        return {}
    with open(DB_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

def check_user_access(user_id, is_admin=False):
    if is_admin: return True, "unlimited"
    db = load_db()
    user_id_str = str(user_id)
    if user_id_str not in db:
        db[user_id_str] = {"usage": 1, "subscribed": False, "referrals": 0}
        save_db(db)
        return True, 9
    user_data = db[user_id_str]
    if user_data.get("subscribed", False): return True, "unlimited"
    if user_data["usage"] < 10:
        user_data["usage"] += 1
        save_db(db)
        return True, 10 - user_data["usage"]
    return False, 0

def activate_user_subscription(user_id):
    db = load_db()
    user_id_str = str(user_id)
    if user_id_str not in db: db[user_id_str] = {"usage": 0}
    db[user_id_str]["subscribed"] = True
    save_db(db)

def add_referral(new_user_id, inviter_id):
    db = load_db()
    new_user_str = str(new_user_id)
    inviter_str = str(inviter_id)
    if new_user_str not in db:
        db[new_user_str] = {"usage": 1, "subscribed": False, "referrals": 0}
        if inviter_str in db:
            db[inviter_str]["referrals"] = db[inviter_str].get("referrals", 0) + 1
            if db[inviter_str]["referrals"] % 3 == 0:
                db[inviter_str]["subscribed"] = True 
                save_db(db)
                return True
        save_db(db)
    return False

def get_all_users():
    return list(load_db().keys())

def get_daily_fortune():
    try:
        response = requests.get("https://api.codebazan.ir/fortune/", timeout=5)
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, dict) and "result" in data:
                return f"🔮 **فال امروز شما:**\n{data['result']}"
    except Exception:
        pass
    fallback = [
        "🌿 فال امروز شما: امروز روزی است که باید صبر پیشه کنید.",
        "🌟 فال امروز شما: ستاره‌ها می‌گویند امروز ذهن شما آماده یادگیری است.",
        "🔮 فال امروز شما: یک خبر خوب مالی در راه دارید.",
        "🌞 فال امروز شما: انرژی امروز شما بالاست.",
        "🍀 فال امروز شما: امروز روز شانس شماست!"
    ]
    return random.choice(fallback)

def get_real_crypto_price(asset_input):
    try:
        symbol_to_id = {
            "BTC": "bitcoin", "ETH": "ethereum", "BNB": "binancecoin", "SOL": "solana",
            "XRP": "ripple", "DOGE": "dogecoin", "ADA": "cardano", "DOT": "polkadot",
            "MATIC": "matic-network", "AVAX": "avalanche-2", "LINK": "chainlink", "LTC": "litecoin"
        }
        input_clean = asset_input.strip().lower()
        coin_id = symbol_to_id.get(asset_input.upper(), input_clean)
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies=usd"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if coin_id in data:
                return data[coin_id]['usd']
    except Exception:
        pass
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
            if key and key in current:
                return current[key]["p"]
    except Exception:
        pass
    return None

def main_menu_keyboard():
    keyboard = [
        ["🌍 بازارهای جهانی", "🇮🇷 بازارهای ایران"],
        ["₿ رمزارزها ۱ تا ۵۰۰", "💱 بازار فارکس"],
        ["🥇 طلا، نقره و انرژی", "🐋 رصد نهنگ‌ها"],
        ["🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری"],
        ["👤 حساب کاربری من", "💎 خرید اشتراک VIP"],
        ["🎁 دعوت دوستان", "📞 پشتیبانی"],
        ["📰 اخبار اقتصادی", "🤖 هوش مصنوعی"],
        ["👑 نظر مهدی درباره بازار", "📊 عملکرد هفتگی"],
        ["🎓 آکادمی و کتابخانه", "⚙️ مدیریت"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

def submenu_global():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏢 سهام اپل (AAPL)", callback_data="asset_AAPL")],
        [InlineKeyboardButton("🛢️ نفت برنت (OIL)", callback_data="asset_OIL")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_iran():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💵 دلار آمریکا", callback_data="asset_USD")],
        [InlineKeyboardButton("🥇 طلای ۱۸ عیار", callback_data="asset_XAUUSD")],
        [InlineKeyboardButton("🪙 سکه امامی", callback_data="asset_GOLD_COIN")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_crypto():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("₿ بیت‌کوین (BTC)", callback_data="asset_BTC"), InlineKeyboardButton("Ξ اتریوم (ETH)", callback_data="asset_ETH")],
        [InlineKeyboardButton("🟡 بایننس (BNB)", callback_data="asset_BNB"), InlineKeyboardButton("🟣 سولانا (SOL)", callback_data="asset_SOL")],
        [InlineKeyboardButton("🔍 جستجوی دستی", callback_data="search_crypto")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_forex():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💶 یورو / دلار (EURUSD)", callback_data="asset_EURUSD")],
        [InlineKeyboardButton("💷 پوند / دلار (GBPUSD)", callback_data="asset_GBPUSD")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def submenu_energy():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🥇 طلا (XAU)", callback_data="asset_XAUUSD")],
        [InlineKeyboardButton("🥈 نقره (XAG)", callback_data="asset_XAGUSD")],
        [InlineKeyboardButton("🛢️ نفت برنت", callback_data="asset_OIL")],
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
        [InlineKeyboardButton("📢 پیام همگانی", callback_data="admin_broadcast")],
        [InlineKeyboardButton("👑 تنظیم نظر مهدی", callback_data="admin_opinion")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

def academy_categories_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💰 روانشناسی ثروت", callback_data="cat_wealth")],
        [InlineKeyboardButton("📈 آموزش مقدماتی ترید", callback_data="cat_trading")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ])

ASSET_MAPPING = {
    "بیت کوین": "BTC", "بیتکوین": "BTC", "بیت": "BTC",
    "اتریوم": "ETH", "ای تی اچ": "ETH",
    "طلا": "XAUUSD", "طلای ۱۸": "XAUUSD", "طلای 21": "XAUUSD", "سکه": "GOLD_COIN", "سکه امامی": "GOLD_COIN",
    "دلار": "USD", "یورو": "EUR", "لیر": "TRY", "لیر ترکیه": "TRY",
    "فولاد": "FOLD", "خودرو": "KHODRO", "شپنا": "SHPNA", "وبملت": "WEBMELAT",
    "نفت": "OIL", "گاز": "GAS", "بورس": "TSE_INDEX", "دوج کوین": "DOGE"
}

def normalize_asset_name(text):
    text = text.strip().lower()
    if text in ASSET_MAPPING:
        return ASSET_MAPPING[text]
    return text.upper()

def generate_mock_analysis(asset_name, is_hold=False):
    ticker = normalize_asset_name(asset_name)
    score = random.randint(30, 95)
    
    real_price = None
    price_text = ""

    if ticker in ["USD", "XAUUSD", "GOLD_COIN"]:
        real_price = get_iran_market_price(ticker)
        if real_price:
            price_text = f"💰 **قیمت لحظه‌ای:** {real_price} تومان\n\n"
    else:
        real_price = get_real_crypto_price(ticker)
        if real_price:
            price_text = f"💰 **قیمت لحظه‌ای:** ${real_price:,.2f}\n\n"

    if is_hold:
        hold_type = "🏦 هولد بلندمدت" if score > 70 else ("⏳ هولد میان‌مدت" if score > 50 else "⚡ هولد کوتاه‌مدت")
        reason = "پتانسیل رشد بالا در بلندمدت." if score > 70 else ("نیاز به تثبیت قیمت." if score > 50 else "نوسانات بالاست.")
        return f"💼 **استراتژی هولد برای: {ticker}**\n\n{price_text}🏦 **پیشنهاد:** {hold_type}\n📊 **امتیاز:** +{score} از ۱۰۰\n\n💡 **دلیل:**\n{reason}\n\n📉 **استراتژی ورود:**\nخرید پله‌ای (DCA)."
    else:
        signal = "🟢 **خرید (Buy)**" if score > 60 else ("🔴 **فروش (Sell)**" if score < 40 else "🟡 **خنثی (Neutral)**")
        action = "ورود با حد ضرر ۳٪." if score > 60 else ("خروج یا شورت." if score < 40 else "منتظر بمانید.")
        return f"🔍 **تحلیل دارایی: {ticker}**\n\n{price_text}🎯 **سیگنال:** {signal}\n📊 **امتیاز:** +{score} از ۱۰۰\n⏰ **تایم‌فریم:** ۱ ساعته\n\n💡 **پیشنهاد:**\n{action}"

async def daily_broadcast(context: ContextTypes.DEFAULT_TYPE):
    users = get_all_users()
    if not users: return
    fortune = get_daily_fortune()
    db = load_db()
    opinion = db.get("mehdi_opinion", "امروز بازار رو زیر نظر داشته باشید و از خریدهای هیجانی پرهیز کنید.")
    msg = f"☀️ صبح بخیر!\n\n💵 دلار: ۶۲,۵۰۰\n🥇 طلا: ۳,۱۵۰,۰۰۰\n₿ BTC: $64,250\n\n{fortune}\n\n👑 **نظر مهدی:**\n{opinion}\n\n👑 برای سیگنال‌های لحظه‌ای، اشتراک VIP تهیه کنید."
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
    
    welcome_text = (
        "✨ **مرکز هوشمند بازارهای مالی** ✨\n\n"
        f"سلام {update.effective_user.first_name} عزیز،\n"
        "به ربات اختصاصی **مهدی راهپیما** خوش آمدید. 👋\n\n"
        "تحلیل • سرمایه‌گذاری • آموزش • هوش مصنوعی\n\n"
        "🎁 **هدیه ویژه:** ۱۰ تحلیل رایگان"
    )
    photo_url = "https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?q=80&w=1000&auto=format&fit=crop"
    await update.message.reply_photo(photo=photo_url, caption=welcome_text, reply_markup=main_menu_keyboard(), parse_mode='Markdown')

async def handle_main_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id
    
    # State Management (For text inputs)
    if context.user_data.get('state'):
        state = context.user_data['state']
        
        # --- AI State ---
        if state == 'ai':
            context.user_data['state'] = None
            await update.message.reply_text(f"🤖 **پاسخ هوش مصنوعی:**\n\nبا توجه به سوال شما درباره «{text}»، پیشنهاد می‌شود همیشه به حجم معاملات و اخبار فاندامنتال دقت کنید. (این یک پاسخ تستی است، بعداً به API واقعی وصل می‌شود).")
            return
            
        # --- Admin States ---
        elif state == 'broadcast' and user_id == ADMIN_ID:
            context.user_data['state'] = None
            users = get_all_users()
            count = 0
            for u in users:
                try: 
                    await context.bot.send_message(chat_id=int(u), text=f"📢 **اطلاعیه:**\n\n{text}")
                    count += 1
                except: pass
            await update.message.reply_text(f"✅ پیام برای {count} کاربر ارسال شد.")
            return
            
        elif state == 'opinion' and user_id == ADMIN_ID:
            context.user_data['state'] = None
            db = load_db()
            db["mehdi_opinion"] = text
            save_db(db)
            await update.message.reply_text("✅ نظر شما با موفقیت ذخیره شد و در پیام صبحگاهی ارسال خواهد شد.")
            return

    # Menu Buttons
    if text in ["🌍 بازارهای جهانی", "🇮🇷 بازارهای ایران", "₿ رمزارزها ۱ تا ۵۰۰", "💱 بازار فارکس", "🥇 طلا، نقره و انرژی"]:
        if text == "🌍 بازارهای جهانی": await update.message.reply_text("🌍 **بازارهای جهانی**", reply_markup=submenu_global())
        elif text == "🇮🇷 بازارهای ایران": await update.message.reply_text("🇮🇷 **بازارهای ایران**", reply_markup=submenu_iran())
        elif text == "₿ رمزارزها ۱ تا ۵۰۰": await update.message.reply_text("₿ **رمزارزها**", reply_markup=submenu_crypto())
        elif text == "💱 بازار فارکس": await update.message.reply_text("💱 **فارکس**", reply_markup=submenu_forex())
        elif text == "🥇 طلا، نقره و انرژی": await update.message.reply_text("🥇 **طلا و انرژی**", reply_markup=submenu_energy())
        
    elif text == "🐋 رصد نهنگ‌ها":
        await update.message.reply_text("🐋 **رصد نهنگ‌ها (تست)**\n\n🔴 انتقال ۵,۰۰۰ BTC (معادل ۳۲۰ میلیون دلار) از کیف پول ناشناس به بایننس.\n🟢 خرید ۱۰,۰۰۰ ETH توسط یک نهنگ.\n\n*(به زودی به API واقعی وصل می‌شود)*")
        
    elif text == "📰 اخبار اقتصادی":
        await update.message.reply_text("📰 **اخبار مهم (تست)**\n\n🔹 فدرال رزرو نرخ بهره را ثابت نگه داشت.\n🔹 تصویب ETF جدید برای اتریوم.\n🔹 رشد شاخص دلار.\n\n*(به زودی به API واقعی وصل می‌شود)*")
        
    elif text == "🤖 هوش مصنوعی":
        context.user_data['state'] = 'ai'
        await update.message.reply_text("🤖 **سوال خود را بپرسید:**\n(مثلاً: وضعیت بیت کوین چطوره؟)")
        
    elif text == "🧠 تحلیل و سیگنال هوشمند":
        context.user_data['awaiting_asset'] = 'trade'
        await update.message.reply_text("🧠 **نام دارایی را تایپ کنید (مثال: BTC یا AAPL):**")
        
    elif text == "💼 هولد و سرمایه‌گذاری":
        context.user_data['awaiting_asset'] = 'hold'
        await update.message.reply_text("💼 **نام دارایی برای هولد را تایپ کنید:**")
        
    elif text == "💎 خرید اشتراک VIP":
        await update.message.reply_text("💎 پلن‌های اشتراک:", reply_markup=vip_plans_keyboard())
        
    elif text == "👤 حساب کاربری من":
        db = load_db()
        udata = db.get(str(user_id), {})
        sub = udata.get("subscribed", False)
        usage = udata.get("usage", 0)
        status = "👑 VIP (نامحدود)" if sub else f"🆓 رایگان ({10 - usage} تحلیل باقی مانده)"
        await update.message.reply_text(f"👤 **حساب کاربری شما**\n\n🆔 آیدی: `{user_id}`\nوضعیت: {status}", parse_mode='Markdown')
        
    elif text == "🎁 دعوت دوستان":
        link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
        refs = load_db().get(str(user_id), {}).get("referrals", 0)
        await update.message.reply_text(f"🎁 **دعوت‌ها:** {refs}\n\n🔗 لینک شما:\n`{link}`", parse_mode='Markdown')
        
    elif text == "📞 پشتیبانی":
        await update.message.reply_text("📞 برای ارتباط با پشتیبانی به آیدی زیر پیام دهید:\n\n👉 @Mehdirahpeima")
        
    elif text == "👑 نظر مهدی درباره بازار":
        db = load_db()
        opinion = db.get("mehdi_opinion", "هنوز نظری ثبت نشده است.")
        await update.message.reply_text(f"👑 **نظر مهدی درباره بازار:**\n\n{opinion}")
        
    elif text == "📊 عملکرد هفتگی":
        await update.message.reply_text("📊 **عملکرد هفتگی (تست)**\n\n✅ سیگنال‌های موفق: ۱۴\n❌ ناموفق: ۳\n🎯 دقت: ۸۲٪")
        
    elif text == "🎓 آکادمی و کتابخانه":
        await update.message.reply_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
        
    elif text == "⚙️ مدیریت":
        if user_id == ADMIN_ID:
            await update.message.reply_text("👑 **پنل مدیریت**", reply_markup=admin_panel_keyboard())
        else:
            await update.message.reply_text("شما دسترسی ندارید.")
            
    elif context.user_data.get('awaiting_asset'):
        mode = context.user_data['awaiting_asset']
        context.user_data['awaiting_asset'] = None
        has_access, rem = check_user_access(user_id, user_id == ADMIN_ID)
        if not has_access:
            await update.message.reply_text("⚠️ سهمیه ۱۰ تحلیل تمام شد!", reply_markup=vip_plans_keyboard())
            return
        res = generate_mock_analysis(text, mode == 'hold')
        if rem != "unlimited" and mode != 'hold': res += f"\n\n*(شما {rem} تحلیل رایگان دیگر دارید)*"
        await update.message.reply_text(res, reply_markup=main_menu_keyboard())
        
    else:
        await update.message.reply_text("لطفاً از دکمه‌های منو استفاده کنید. 🚧")

async def handle_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    user = q.from_user
    
    if data.startswith("asset_"):
        ticker = data.replace("asset_", "")
        has_access, rem = check_user_access(user.id, user.id == ADMIN_ID)
        if not has_access:
            await q.edit_message_text("⚠️ سهمیه ۱۰ تحلیل تمام شد!", reply_markup=vip_plans_keyboard())
            return
        res = generate_mock_analysis(ticker, is_hold=False)
        if rem != "unlimited": res += f"\n\n*(شما {rem} تحلیل رایگان دیگر دارید)*"
        await q.edit_message_text(res, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]]))
        
    elif data == "search_crypto":
        await q.edit_message_text("🔍 **لطفاً نام ارز مورد نظر خود را تایپ کنید (مثلاً BTC):**")
        context.user_data['awaiting_asset'] = 'trade'
        
    elif data.startswith("buy_"):
        plan = PLANS.get(data.replace("buy_", ""))
        if plan:
            if plan.get("currency") == "تتر (USDT)":
                t = f"🌍 **{plan['name']}** - {plan['price']} USDT\n\n💰 **ولت تتر:**\n`{USDT_WALLET}`\n🌐 **شبکه:** {USDT_NETWORK}\n\nپس از واریز:"
            else:
                t = f"📅 **{plan['name']}** - {plan['price']:,} تومان\n\n💳 **کارت:**\n`{CARD_NUMBER}`\nبه نام: {CARD_OWNER}\n\nپس از واریز:"
            k = InlineKeyboardMarkup([[InlineKeyboardButton("✅ پرداخت کردم", callback_data=f"paid_{data.replace('buy_', '')}")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]])
            await q.edit_message_text(t, reply_markup=k, parse_mode='Markdown')
            
    elif data.startswith("paid_"):
        plan = PLANS.get(data.replace("paid_", ""))
        await q.edit_message_text("⏳ درخواست ثبت شد. منتظر تایید باشید.")
        await context.bot.send_message(chat_id=ADMIN_ID, text=f"🔔 **درخواست جدید**\n👤 {user.first_name}\n🆔 `{user.id}`\n📅 {plan['name']}", reply_markup=admin_approve_keyboard(user.id, data.replace("paid_", "")), parse_mode='Markdown')
        
    elif data.startswith("approve_"):
        if user.id != ADMIN_ID: return 
        _, target_id, _ = data.split("_")
        activate_user_subscription(int(target_id))
        await q.edit_message_text(f"✅ اشتراک {target_id} فعال شد.")
        try: await context.bot.send_message(chat_id=int(target_id), text="🎉 اشتراک VIP شما فعال شد!")
        except: pass
        
    elif data == "admin_stats":
        if user.id != ADMIN_ID: return
        db = load_db()
        total_users = len(db)
        active_subs = sum(1 for u in db.values() if u.get("subscribed", False))
        await q.edit_message_text(f"📊 **آمار ربات**\n\n👥 کل کاربران: {total_users}\n👑 مشترکین VIP: {active_subs}", reply_markup=admin_panel_keyboard())
        
    elif data == "admin_broadcast":
        if user.id != ADMIN_ID: return
        context.user_data['state'] = 'broadcast'
        await q.edit_message_text("📢 **لطفاً متن پیام همگانی را تایپ کنید:**")
        
    elif data == "admin_opinion":
        if user.id != ADMIN_ID: return
        context.user_data['state'] = 'opinion'
        await q.edit_message_text("👑 **لطفاً متن نظر خود درباره بازار را برای ارسال در پیام صبحگاهی تایپ کنید:**")
        
    elif data == "cat_wealth":
        books = [[InlineKeyboardButton("📖 بابای پولدار", callback_data="book_1")], [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_academy")]]
        await q.edit_message_text("💰 **روانشناسی ثروت**", reply_markup=InlineKeyboardMarkup(books))
    elif data == "back_to_academy":
        await q.edit_message_text("📚 **آکادمی**", reply_markup=academy_categories_keyboard())
    elif data.startswith("book_"):
        await q.edit_message_text("📖 به زودی...", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 بازگشت", callback_data="cat_wealth")]]))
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
    except Exception as e:
        print("JobQueue error:", e)
        
    print("🤖 ربات ابری با موفقیت روشن شد!")
    app.run_polling()

if __name__ == '__main__':
    main()
