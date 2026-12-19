from pathlib import Path
from datetime import datetime, timezone
from io import BytesIO
import os, uuid, sqlite3, json, math

import requests
import numpy as np
import pandas as pd
from PIL import Image
from fastapi import FastAPI, Request, UploadFile, File, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
UPLOADS = DATA / "uploads"
UPLOADS.mkdir(parents=True, exist_ok=True)
DB = DATA / "research.sqlite3"
TIMEOUT = 15

app = FastAPI(title="Global Chart Research")
app.mount("/static", StaticFiles(directory=str(BASE/"app"/"static")), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOADS)), name="uploads")
templates = Jinja2Templates(directory=str(BASE/"app"/"templates"))

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init():
    with conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS shots(
            id TEXT PRIMARY KEY, filename TEXT, symbol TEXT, venue TEXT,
            timeframe TEXT, note TEXT, created TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS paper(
            id INTEGER PRIMARY KEY AUTOINCREMENT, shot_id TEXT, symbol TEXT,
            timeframe TEXT, side TEXT, entry REAL, stop REAL, target REAL,
            outcome_r REAL, status TEXT DEFAULT 'OPEN', created TEXT, closed TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS analyses(
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, venue TEXT,
            timeframe TEXT, signal TEXT, score INTEGER, price REAL,
            source TEXT, metrics TEXT, created TEXT)""")
init()

def get_json(url, params=None):
    r = requests.get(url, params=params, timeout=TIMEOUT, headers={"User-Agent":"GlobalChartResearch/0.3"})
    r.raise_for_status()
    return r.json()

def binance_klines(symbol, interval, limit=1000):
    data = get_json("https://data-api.binance.vision/api/v3/klines",
                    {"symbol":symbol.upper(),"interval":interval,"limit":limit})
    df = pd.DataFrame(data, columns=["time","open","high","low","close","volume","close_time",
        "quote_volume","trades","taker_buy_base","taker_buy_quote","ignore"])
    for k in ["open","high","low","close","volume"]:
        df[k] = pd.to_numeric(df[k], errors="coerce")
    df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
    return df[["time","open","high","low","close","volume"]].dropna()

def kraken_ohlc(pair, interval):
    # Kraken interval is minutes; response includes last row as current, possibly incomplete.
    mins = {"1m":1,"5m":5,"15m":15,"30m":30,"1h":60,"4h":240,"1d":1440}
    if interval not in mins: raise ValueError("Timeframe tidak didukung Kraken.")
    data = get_json("https://api.kraken.com/0/public/OHLC", {"pair":pair.upper(),"interval":mins[interval]})
    if data.get("error"): raise ValueError("; ".join(data["error"]))
    key = next(k for k in data["result"] if k != "last")
    rows = data["result"][key][:-1] # exclude potentially incomplete candle
    df = pd.DataFrame(rows, columns=["time","open","high","low","close","vwap","volume","count"])
    for k in ["open","high","low","close","volume"]: df[k]=pd.to_numeric(df[k],errors="coerce")
    df["time"]=pd.to_datetime(pd.to_numeric(df["time"]),unit="s",utc=True)
    return df[["time","open","high","low","close","volume"]].dropna()

def twelvedata_series(symbol, interval, outputsize=500):
    key = os.getenv("TWELVE_DATA_API_KEY","").strip()
    if not key: raise ValueError("XAU/USD memerlukan TWELVE_DATA_API_KEY di file .env.")
    iv = {"15m":"15min","1h":"1h","4h":"4h","1d":"1day"}.get(interval)
    if not iv: raise ValueError("Timeframe tidak didukung Twelve Data.")
    data = get_json("https://api.twelvedata.com/time_series",
                    {"symbol":symbol,"interval":iv,"outputsize":outputsize,"apikey":key,"format":"JSON"})
    if "values" not in data: raise ValueError(data.get("message","Respons Twelve Data tidak valid"))
    df=pd.DataFrame(data["values"])
    df["time"]=pd.to_datetime(df["datetime"],utc=True)
    for k in ["open","high","low","close"]:
        df[k]=pd.to_numeric(df[k],errors="coerce")
    df["volume"]=pd.to_numeric(df.get("volume",0),errors="coerce").fillna(0)
    return df[["time","open","high","low","close","volume"]].sort_values("time").dropna()

def indodax_public():
    # Public endpoints: ticker, depth, trades. Does not pretend to be OHLC candles.
    ticker=get_json("https://indodax.com/api/btc_idr/ticker")
    depth=get_json("https://indodax.com/api/btc_idr/depth")
    trades=get_json("https://indodax.com/api/btc_idr/trades")
    return ticker, depth, trades

def indicators(df):
    x=df.copy()
    for n in [9,21,50,200]:
        x[f"ema{n}"]=x.close.ewm(span=n,adjust=False).mean()
    delta=x.close.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
    rs=gain/loss.replace(0,np.nan)
    x["rsi"]=100-(100/(1+rs))
    e12=x.close.ewm(span=12,adjust=False).mean()
    e26=x.close.ewm(span=26,adjust=False).mean()
    x["macd"]=e12-e26
    x["macd_signal"]=x.macd.ewm(span=9,adjust=False).mean()
    tr=pd.concat([(x.high-x.low),(x.high-x.close.shift()).abs(),(x.low-x.close.shift()).abs()],axis=1).max(axis=1)
    x["atr"]=tr.ewm(alpha=1/14,adjust=False).mean()
    return x.dropna().reset_index(drop=True)

def rule_signal(x):
    if len(x)<210: return "WAIT",0,["Data belum cukup untuk EMA200."]
    r=x.iloc[-1]; p=x.iloc[-2]
    checks=[
      (r.close>r.ema200,"Harga di atas EMA200"),
      (r.ema9>r.ema21,"EMA9 di atas EMA21"),
      (r.ema21>r.ema50,"EMA21 di atas EMA50"),
      (r.macd>r.macd_signal,"MACD bullish"),
      (45<=r.rsi<=68,"RSI dalam zona momentum"),
      (r.close>p.high,"Close menembus high candle sebelumnya")
    ]
    score=sum(1 for ok,_ in checks if ok)
    if score>=5: side="BUY"
    elif score<=1: side="SELL"
    else: side="WAIT"
    return side,score,[("✓ " if ok else "✗ ")+name for ok,name in checks]

def backtest(df):
    # Baseline illustrative: enter at next bar open after signal; exit on opposite signal.
    # No fees/slippage; reports this explicitly.
    x=indicators(df)
    if len(x)<260: return {"error":"Minimal 260 candle diperlukan untuk uji baseline."}
    split=int(len(x)*0.70)
    test=x.iloc[split:].copy().reset_index(drop=True)
    pos=0; entry=0.0; trades=[]; equity=0.0; peak=0.0; maxdd=0.0
    for i in range(1,len(test)-1):
        row=test.iloc[i]; nxt=test.iloc[i+1]
        bull=(row.close>row.ema200 and row.ema9>row.ema21 and row.macd>row.macd_signal and 45<=row.rsi<=68)
        bear=(row.close<row.ema200 and row.ema9<row.ema21 and row.macd<row.macd_signal and row.rsi<50)
        if pos==0 and bull:
            pos=1; entry=float(nxt.open)
        elif pos==0 and bear:
            pos=-1; entry=float(nxt.open)
        elif pos==1 and (bear or i==len(test)-2):
            ret=(float(nxt.open)-entry)/entry
            trades.append(ret); equity+=ret; pos=0
        elif pos==-1 and (bull or i==len(test)-2):
            ret=(entry-float(nxt.open))/entry
            trades.append(ret); equity+=ret; pos=0
        peak=max(peak,equity); maxdd=max(maxdd,peak-equity)
    if not trades: return {"error":"Tidak ada trade pada periode uji."}
    arr=np.array(trades,dtype=float)
    wins=arr[arr>0]; losses=arr[arr<0]
    pf=float(wins.sum()/abs(losses.sum())) if losses.sum()!=0 else None
    return {"n":len(arr),"win_rate":round(float((arr>0).mean()*100),2),
      "profit_factor":round(pf,3) if pf is not None else "∞",
      "expectancy_pct":round(float(arr.mean()*100),4),
      "max_drawdown_pct":round(float(maxdd*100),3),
      "test_candles":len(test),"train_candles":split,
      "warning":"Uji baseline out-of-sample kronologis 70/30; belum memasukkan fee, spread, slippage, funding, pajak, latency, atau eksekusi nyata."}

def fetch_market(venue,symbol,tf):
    if venue=="Binance":
        return binance_klines(symbol,tf), "Binance public klines"
    if venue=="Kraken":
        return kraken_ohlc(symbol,tf), "Kraken public OHLC"
    if venue=="Twelve Data":
        return twelvedata_series(symbol,tf), "Twelve Data (API key)"
    raise ValueError("Pilih Binance, Kraken, atau Twelve Data untuk candle. Indodax hanya ticker/depth/trades di versi ini.")

@app.get("/",response_class=HTMLResponse)
def home(request:Request):
    with conn() as c:
        shots=c.execute("SELECT * FROM shots ORDER BY created DESC LIMIT 30").fetchall()
        analyses=c.execute("SELECT * FROM analyses ORDER BY id DESC LIMIT 12").fetchall()
        trades=c.execute("SELECT * FROM paper ORDER BY id DESC LIMIT 20").fetchall()
    return templates.TemplateResponse("index.html",{"request":request,"shots":shots,"analyses":analyses,"trades":trades})

@app.post("/upload")
async def upload(image:UploadFile=File(...),symbol:str=Form(""),venue:str=Form(""),timeframe:str=Form("15m"),note:str=Form("")):
    if image.content_type not in {"image/jpeg","image/png","image/webp"}:
        return HTMLResponse("Format gambar harus JPG/PNG/WebP. <a href='/'>Kembali</a>",status_code=400)
    raw=await image.read()
    if len(raw)>15*1024*1024: return HTMLResponse("Maksimum 15 MB. <a href='/'>Kembali</a>",status_code=400)
    try:
        im=Image.open(BytesIO(raw)); im.verify()
        im=Image.open(BytesIO(raw)).convert("RGB")
    except: return HTMLResponse("Gambar tidak valid. <a href='/'>Kembali</a>",status_code=400)
    sid=uuid.uuid4().hex[:14]; name=sid+".jpg"; im.save(UPLOADS/name,quality=92)
    with conn() as c:
        c.execute("INSERT INTO shots VALUES(?,?,?,?,?,?,?)",(sid,name,symbol,venue,timeframe,note,datetime.now(timezone.utc).isoformat()))
    return RedirectResponse("/",status_code=303)

@app.post("/analyze")
def analyze(symbol:str=Form(...),venue:str=Form(...),timeframe:str=Form("15m")):
    try:
        df,source=fetch_market(venue,symbol,timeframe)
        x=indicators(df)
        signal,score,checks=rule_signal(x)
        bt=backtest(df)
        last=x.iloc[-1]
        metrics={"checks":checks,"backtest":bt,"rsi":round(float(last.rsi),2),
          "ema9":round(float(last.ema9),6),"ema21":round(float(last.ema21),6),
          "ema50":round(float(last.ema50),6),"ema200":round(float(last.ema200),6),
          "macd":round(float(last.macd),6),"atr":round(float(last.atr),6),
          "candles":len(df),"last_candle_utc":str(last.time)}
        # A strategy score is NOT a win probability. Signal is research-only.
        if bt.get("n",0)<30: signal="WAIT"
        with conn() as c:
            c.execute("INSERT INTO analyses(symbol,venue,timeframe,signal,score,price,source,metrics,created) VALUES(?,?,?,?,?,?,?,?,?)",
              (symbol,venue,timeframe,signal,score,float(last.close),source,json.dumps(metrics),datetime.now(timezone.utc).isoformat()))
        return templates.TemplateResponse("result.html",{"request":None,"symbol":symbol,"venue":venue,"tf":timeframe,
           "signal":signal,"score":score,"price":float(last.close),"source":source,"metrics":metrics})
    except Exception as e:
        return HTMLResponse(f"<h2>Analisis gagal</h2><p>{str(e)}</p><a href='/'>Kembali</a>",status_code=400)

@app.get("/indodax")
def indodax():
    try:
        ticker,depth,trades=indodax_public()
        return {"source":"Indodax public API","ticker":ticker,"depth":depth,"recent_trades":trades}
    except Exception as e: return {"error":str(e)}

@app.post("/paper")
def add_paper(symbol:str=Form(...),timeframe:str=Form(...),side:str=Form(...),entry:float=Form(...),stop:float=Form(...),target:float=Form(...)):
    if side not in ("BUY","SELL") or entry==stop: return HTMLResponse("Input tidak valid. <a href='/'>Kembali</a>",status_code=400)
    with conn() as c:
        c.execute("INSERT INTO paper(symbol,timeframe,side,entry,stop,target,created) VALUES(?,?,?,?,?,?,?)",
          (symbol,timeframe,side,entry,stop,target,datetime.now(timezone.utc).isoformat()))
    return RedirectResponse("/",status_code=303)

@app.post("/paper/{trade_id}/close")
def close_paper(trade_id:int,outcome_r:float=Form(...)):
    with conn() as c:
        c.execute("UPDATE paper SET outcome_r=?,status='CLOSED',closed=? WHERE id=? AND status='OPEN'",
          (outcome_r,datetime.now(timezone.utc).isoformat(),trade_id))
    return RedirectResponse("/",status_code=303)

@app.get("/health")
def health(): return {"ok":True,"version":"0.3","mode":"research_only","order_execution":False}
