"""
SMART TRADER AI - Telegram signal bot
Data sources:
- Forex/metals: MetaTrader 5 terminal (must be installed, logged in, and running)
- Crypto: Binance public OHLCV via ccxt
Signal-only. It does not place orders.
"""
import os, asyncio, logging
from datetime import datetime, timezone
import pandas as pd
import numpy as np
import ccxt
import MetaTrader5 as mt5
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
EXCHANGE_ID = os.getenv("CRYPTO_EXCHANGE", "binance")
DEFAULT_TIMEFRAMES = {"scalp": "5m", "swing": "4h"}

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("smart-trader")

def ema(s, n): return s.ewm(span=n, adjust=False).mean()
def rsi(s, n=14):
    d=s.diff(); up=d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn=(-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    rs=up/dn.replace(0, np.nan)
    return 100-(100/(1+rs))
def macd(s):
    line=ema(s,12)-ema(s,26); signal=ema(line,9)
    return line, signal
def atr(df, n=14):
    pc=df.close.shift(1)
    tr=pd.concat([(df.high-df.low),(df.high-pc).abs(),(df.low-pc).abs()],axis=1).max(axis=1)
    return tr.ewm(alpha=1/n,adjust=False).mean()
def adx(df, n=14):
    up=df.high.diff(); down=-df.low.diff()
    plus=np.where((up>down)&(up>0),up,0.0)
    minus=np.where((down>up)&(down>0),down,0.0)
    a=atr(df,n).replace(0,np.nan)
    pdi=100*pd.Series(plus,index=df.index).ewm(alpha=1/n,adjust=False).mean()/a
    mdi=100*pd.Series(minus,index=df.index).ewm(alpha=1/n,adjust=False).mean()/a
    dx=100*(pdi-mdi).abs()/(pdi+mdi).replace(0,np.nan)
    return dx.ewm(alpha=1/n,adjust=False).mean()

def indicators(df):
    c=df.close
    df=df.copy()
    df["ema20"]=ema(c,20); df["ema50"]=ema(c,50); df["ema200"]=ema(c,200)
    df["rsi"]=rsi(c); df["macd"],df["macd_signal"]=macd(c)
    df["atr"]=atr(df); df["adx"]=adx(df)
    return df.dropna()

def score(df):
    x=df.iloc[-2]  # last fully closed candle; avoid live-candle repaint
    bull=bear=0
    if x.ema20>x.ema50>x.ema200: bull+=1
    elif x.ema20<x.ema50<x.ema200: bear+=1
    if 52<x.rsi<70: bull+=1
    elif 30<x.rsi<48: bear+=1
    if x.macd>x.macd_signal: bull+=1
    elif x.macd<x.macd_signal: bear+=1
    if x.adx>=18:
        if x.ema20>x.ema50: bull+=1
        elif x.ema20<x.ema50: bear+=1
    if x.close>x.ema20: bull+=1
    elif x.close<x.ema20: bear+=1
    if x.macd>0: bull+=1
    elif x.macd<0: bear+=1
    if bull>=4 and bull>bear: side="BULLISH"
    elif bear>=4 and bear>bull: side="BEARISH"
    else: side="WAIT / NEUTRAL"
    confidence=round(max(bull,bear)/6*100)
    # ATR-based educational levels, not guaranteed support/resistance
    entry=float(x.close); volatility=float(x.atr)
    if side=="BULLISH":
        stop=entry-1.5*volatility; tp1=entry+1.5*volatility; tp2=entry+2.5*volatility
    elif side=="BEARISH":
        stop=entry+1.5*volatility; tp1=entry-1.5*volatility; tp2=entry-2.5*volatility
    else: stop=tp1=tp2=None
    return side,confidence,x,entry,stop,tp1,tp2,bull,bear

def fetch_forex(symbol, timeframe, limit=350):
    if not mt5.initialize():
        raise RuntimeError("MetaTrader 5 is not connected. Open and log in to MT5 first.")
    rates=mt5.copy_rates_from_pos(symbol,timeframe,0,limit)
    if rates is None or len(rates)<220:
        raise RuntimeError(f"No MT5 data for {symbol}. Check broker symbol name (e.g. EURUSD.a).")
    return pd.DataFrame(rates)[["time","open","high","low","close","tick_volume"]].assign(
        time=lambda d:pd.to_datetime(d.time,unit="s")).set_index("time")

def fetch_crypto(symbol, timeframe, limit=350):
    ex=getattr(ccxt,EXCHANGE_ID)({"enableRateLimit":True})
    rows=ex.fetch_ohlcv(symbol,timeframe=timeframe,limit=limit)
    if not rows: raise RuntimeError("No crypto candles returned.")
    return pd.DataFrame(rows,columns=["time","open","high","low","close","volume"]).assign(
        time=lambda d:pd.to_datetime(d.time,unit="ms",utc=True)).set_index("time")

def analyze(market,symbol,timeframe):
    tf_map={"1m":mt5.TIMEFRAME_M1,"5m":mt5.TIMEFRAME_M5,"15m":mt5.TIMEFRAME_M15,
            "30m":mt5.TIMEFRAME_M30,"1h":mt5.TIMEFRAME_H1,"4h":mt5.TIMEFRAME_H4,
            "1d":mt5.TIMEFRAME_D1}
    if timeframe not in tf_map: raise ValueError("Timeframe: 1m, 5m, 15m, 30m, 1h, 4h, 1d")
    df=fetch_forex(symbol,tf_map[timeframe]) if market=="forex" else fetch_crypto(symbol,timeframe)
    df=indicators(df)
    if len(df)<5: raise RuntimeError("Not enough candles for analysis.")
    return score(df)

def fmt(v):
    return "—" if v is None else f"{v:.6g}"

async def start(update:Update, context:ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 SMART TRADER AI آماده است.\n\n"
        "/forex EURUSD 15m\n/crypto BTC/USDT 5m\n"
        "/scan EURUSD 4h (پیش‌فرض فارکس)\n\n"
        "تایم‌فریم‌ها: 1m, 5m, 15m, 30m, 1h, 4h, 1d\n"
        "این ربات فقط تحلیل و سیگنال می‌دهد؛ معامله خودکار انجام نمی‌دهد."
    )

async def run_scan(update, market, symbol, tf):
    try:
        side,conf,x,entry,sl,tp1,tp2,bull,bear=await asyncio.to_thread(analyze,market,symbol,tf)
        icon="🟢" if side=="BULLISH" else "🔴" if side=="BEARISH" else "🟡"
        msg=(f"{icon} SMART TRADER AI\n{market.upper()} | {symbol} | {tf}\n\n"
             f"جهت: {side}\nامتیاز رأی‌ها: خرید {bull}/6 | فروش {bear}/6\n"
             f"قدرت توافق اندیکاتورها: {conf}/100\n\n"
             f"قیمت بسته‌شدن کندل: {fmt(entry)}\nRSI: {x.rsi:.1f} | ADX: {x.adx:.1f}\n"
             f"EMA20/50/200: {fmt(x.ema20)} / {fmt(x.ema50)} / {fmt(x.ema200)}\n"
             f"ATR: {fmt(x.atr)}\nحد ضرر آزمایشی: {fmt(sl)}\n"
             f"هدف ۱: {fmt(tp1)} | هدف ۲: {fmt(tp2)}\n\n"
             "⚠️ آموزشی و احتمالی؛ امتیاز توافق اندیکاتورها احتمال موفقیتِ آماری نیست. "
             "پیش از معامله، اسپرد، خبرها، تایم‌فریم بالاتر و اندازه موقعیت را بررسی کن.")
        await update.message.reply_text(msg)
    except Exception as e:
        await update.message.reply_text(f"خطا در تحلیل: {e}")

async def forex_cmd(update, context):
    if len(context.args)<1:
        return await update.message.reply_text("مثال: /forex EURUSD 15m")
    await run_scan(update,"forex",context.args[0],context.args[1] if len(context.args)>1 else "15m")
async def crypto_cmd(update, context):
    if len(context.args)<1:
        return await update.message.reply_text("مثال: /crypto BTC/USDT 5m")
    await run_scan(update,"crypto",context.args[0],context.args[1] if len(context.args)>1 else "5m")
async def scan_cmd(update, context):
    if len(context.args)<1:
        return await update.message.reply_text("مثال: /scan EURUSD 1h")
    await run_scan(update,"forex",context.args[0],context.args[1] if len(context.args)>1 else "1h")

def main():
    if not TOKEN:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN environment variable first.")
    app=Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start",start))
    app.add_handler(CommandHandler("forex",forex_cmd))
    app.add_handler(CommandHandler("crypto",crypto_cmd))
    app.add_handler(CommandHandler("scan",scan_cmd))
    print("SMART TRADER AI bot running...")
    app.run_polling()

if __name__=="__main__": main()
