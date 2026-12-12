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
            "MATIC": "matic-network", "AVAX": "avalanche-2", "LINK": "chainlink", "LTC": "litecoin",
            "TRX": "tron", "SHIB": "shiba-inu", "UNI": "uniswap", "ATOM": "cosmos", "ETC": "ethereum-classic"
        }
        input_clean = asset_input.strip().lower()
        if input_clean in ["bitcoin", "ethereum", "binancecoin", "solana"]:
            coin_id = input_clean
        else:
            coin_id = symbol_to_id.get(asset_input.upper(), input_clean)
        
        url = f"https://api.coingecko.com/api/v3/simple/price?ids={coin_id}&vs_currencies=usd"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if coin_id in data:
                return data[coin_id]['usd']
    except Exception as e:
        print(f"CoinGecko Error: {e}")
    return None

def get_iran_market_price(asset_key):
    try:
        url = "https://call1.tgju.org/ajax.json"
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            data = response.json()
            current = data.get("current", {})
            mapping = {
                "USD": "price_dollar_rl",
                "XAUUSD": "geram18",
                "GOLD_COIN": "sekeb"
            }
            key = mapping.get(asset_key)
            if key and key in current:
                return current[key]["p"]
    except Exception as e:
        print(f"TGJU Error: {e}")
    return None

def main_menu_keyboard():
    keyboard = [
        ["🌍 بازارهای جهانی", "🇮🇷 بازارهای ایران"],
        ["₿ رمزارزها ۱ تا ۵۰۰", "💱 بازار فارکس"],
        ["🥇 طلا، نقره و انرژی", "🐋 رصد نهنگ‌ها"],
        ["🧠 تحلیل و سیگنال هوشمند", "💼 هولد و سرمایه‌گذاری"],
        ["👤 حساب کاربری من", "💎 خرید اشتراک VIP"],
        ["🎁 دعوت دوستان", "📞 پشتیبانی"],
        ["⚙️ مدیریت"]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)

def submenu_global():
    keyboard = [
        [InlineKeyboardButton("🏢 سهام اپل (AAPL)", callback_data="asset_AAPL")],
        [InlineKeyboardButton("🛢️ نفت برنت (OIL)", callback_data="asset_OIL")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(keyboard)

def submenu_iran():
    keyboard = [
        [InlineKeyboardButton("💵 دلار آمریکا", callback_data="asset_USD")],
        [InlineKeyboardButton("🥇 طلای ۱۸ عیار", callback_data="asset_XAUUSD")],
        [InlineKeyboardButton("🪙 سکه امامی", callback_data="asset_GOLD_COIN")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(keyboard)

def submenu_crypto():
    keyboard = [
        [InlineKeyboardButton("₿ بیت‌کوین (BTC)", callback_data="asset_BTC"), InlineKeyboardButton("Ξ اتریوم (ETH)", callback_data="asset_ETH")],
        [InlineKeyboardButton("🟡 بایننس (BNB)", callback_data="asset_BNB"), InlineKeyboardButton("🟣 سولانا (SOL)", callback_data="asset_SOL")],
        [InlineKeyboardButton("🐕 دوج کوین (DOGE)", callback_data="asset_DOGE"), InlineKeyboardButton("🔍 جستجوی دستی", callback_data="search_crypto")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(keyboard)

def submenu_forex():
    keyboard = [
        [InlineKeyboardButton("💶 یورو / دلار (EURUSD)", callback_data="asset_EURUSD")],
        [InlineKeyboardButton("💷 پوند / دلار (GBPUSD)", callback_data="asset_GBPUSD")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(keyboard)

def submenu_energy():
    keyboard = [
        [InlineKeyboardButton("🥇 طلا (XAU)", callback_data="asset_XAUUSD")],
        [InlineKeyboardButton("🥈 نقره (XAG)", callback_data="asset_XAGUSD")],
        [InlineKeyboardButton("🛢️ نفت برنت", callback_data="asset_OIL")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(keyboard)

def vip_plans_keyboard():
    keyboard = [
        [InlineKeyboardButton("📅 ۱ ماهه - ۳ میلیون تومان", callback_data="buy_1month")],
        [InlineKeyboardButton("📅 ۲ ماهه - ۵ میلیون تومان", callback_data="buy_2months")],
        [InlineKeyboardButton("📅 ۳ ماهه - ۶ میلیون تومان", callback_data="buy_3months")],
        [InlineKeyboardButton("🌍 ۳ ماهه بین‌المللی - ۶۰ USDT", callback_data="buy_3months_intl")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(keyboard)

def admin_approve_keyboard(user_id, plan):
    keyboard = [
        [InlineKeyboardButton("✅ تایید", callback_data=f"approve_{user_id}_{plan}")],
        [InlineKeyboardButton("❌ رد", callback_data=f"reject_{user_id}")]
    ]
    return InlineKeyboardMarkup(keyboard)

def admin_panel_keyboard():
    keyboard = [
        [InlineKeyboardButton("📊 آمار کاربران", callback_data="admin_stats")],
        [InlineKeyboardButton("🔙 بازگشت", callback_data="back_to_main")]
    ]
    return InlineKeyboardMarkup(keyboard)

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
    msg = f"☀️ صبح بخیر!\n\n💵 دلار: ۶۲,۵۰۰\n🥇 طلا: ۳,۱۵۰,۰۰۰\n₿ BTC: $64,250\n\n{fortune}\n\n👑 برای سیگنال‌های لحظه‌ای، اشتراک VIP تهیه کنید."
    for u in users:
        try: await context.bot.send_message(chat_id=int(u), text=msg, parse_mode='Markdown')
        except: pass

async def send_daily_test(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    await daily_broadcast(context)
    await update.message.reply_text("✅ ارسال شد.")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['awaiting_asset'] = None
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

    if context.user_data.get('awaiting_asset'):
        mode = context.user_data['awaiting_asset']
        context.user_data['awaiting_asset'] = None
        has_access, rem = check_user_access(user_id, user_id == ADMIN_ID)
        if not has_access:
            await update.message.reply_text("⚠️ سهمیه ۱۰ تحلیل تمام شد!", reply_markup=vip_plans_keyboard())
            return
        res = generate_mock_analysis(text, mode == 'hold')
        if rem != "unlimited" and mode != 'hold': res += f"\n\n*(شما {rem} تحلیل رایگان دیگر دارید)*"
        await update.message.reply_text(res, reply_markup=main_menu_keyboard())
        return

    if text == "🌍 بازارهای جهانی":
        await update.message.reply_text("🌍 **بازارهای جهانی**\nدسته مورد نظر:", reply_markup=submenu_global())
    elif text == "🇮🇷 بازارهای ایران":
        await update.message.reply_text("🇮🇷 **بازارهای ایران**\nدسته مورد نظر:", reply_markup=submenu_iran())
    elif text == "₿ رمزارزها ۱ تا ۵۰۰":
        await update.message.reply_text("₿ **رمزارزها**\nکدام ارز؟", reply_markup=submenu_crypto())
    elif text == "💱 بازار فارکس":
        await update.message.reply_text("💱 **بازار فارکس**\nکدام جفت‌ارز؟", reply_markup=submenu_forex())
    elif text == "🥇 طلا، نقره و انرژی":
        await update.message.reply_text("🥇 **طلا و انرژی**\nدسته مورد نظر:", reply_markup=submenu_energy())
    elif text == "🐋 رصد نهنگ‌ها":
        await update.message.reply_text("🐋 **رصد نهنگ‌ها**\n(به زودی فعال می‌شود)")
    elif text == "🧠 تحلیل و سیگنال هوشمند":
        context.user_data['awaiting_asset'] = 'trade'
        await update.message.reply_text("🧠 **نام دارایی را تایپ کنید:**", reply_markup=main_menu_keyboard())
    elif text == "💼 هولد و سرمایه‌گذاری":
        context.user_data['awaiting_asset'] = 'hold'
        await update.message.reply_text("💼 **نام دارایی برای هولد را تایپ کنید:**", reply_markup=main_menu_keyboard())
    elif text == "💎 خرید اشتراک VIP":
        await update.message.reply_text("💎 پلن‌های اشتراک:", reply_markup=vip_plans_keyboard())
    elif text == "🎁 دعوت دوستان":
        link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
        refs = load_db().get(str(user_id), {}).get("referrals", 0)
        await update.message.reply_text(f"🎁 دعوت‌ها: {refs}\n\n🔗 لینک شما:\n`{link}`", parse_mode='Markdown')
    elif text == "⚙️ مدیریت":
        if user_id == ADMIN_ID:
            await update.message.reply_text("👑 **پنل مدیریت**", reply_markup=admin_panel_keyboard())
        else:
            await update.message.reply_text("شما دسترسی ندارید.")
    elif text == "🔙 بازگشت":
        context.user_data['awaiting_asset'] = None
        await update.message.reply_text("منوی اصلی.", reply_markup=main_menu_keyboard())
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
