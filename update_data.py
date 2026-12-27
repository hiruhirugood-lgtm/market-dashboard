#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Market Dashboard Data Updater
Fetches major market indices (TOPIX ETF first, Nikkei 225 second, no NY Dow),
TOPIX native chart time-series, TOPIX Core30 + TOPIX-17 sector ETFs,
personal watchlist from watchlist.json, RSS news feeds, and optional
Gemini REST API AI news briefing.

Writes `market_data.js` as `window.MARKET_DATA = {...};` (UTF-8, no CORS).
Compatible with Python 3.8+ and GitHub Actions Python 3.12.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import email.utils
import hashlib
import html
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import feedparser  # type: ignore
except ImportError:
    feedparser = None

try:
    import yfinance as yf  # type: ignore
except ImportError:
    yf = None

JST = dt.timezone(dt.timedelta(hours=9), name="JST")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
REQUEST_TIMEOUT = 15
GEMINI_TIMEOUT = 30
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
MAX_SPARKLINE_POINTS = 28
MAX_ITEMS_PER_FEED = 18
MAX_TOTAL_NEWS = 150
MAX_AI_NEWS_INPUT = 40
YAHOO_HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")

INDICES_CONFIG: List[Dict[str, Any]] = [
    {
        "id": "topix",
        "name": "TOPIX (連動ETF 1306)",
        "short_name": "TOPIX(1306)",
        "symbol": "1306.T",
        "fallback_symbols": [
            ("1305.T", "TOPIX (連動ETF 1305)", "TOPIX(1305)"),
            ("1475.T", "TOPIX (連動ETF 1475)", "TOPIX(1475)"),
        ],
        "tv_symbol": "NATIVE:TOPIX",
        "decimals": 1,
        "prefix": "",
        "suffix": "円",
        "category": "JP",
        "is_primary": True,
    },
    {
        "id": "nikkei",
        "name": "日経平均",
        "short_name": "日経225",
        "symbol": "^N225",
        "tv_symbol": "FOREXCOM:JP225",
        "decimals": 2,
        "prefix": "",
        "suffix": "",
        "category": "JP",
    },
    {
        "id": "sp500",
        "name": "S&P 500",
        "short_name": "S&P500",
        "symbol": "^GSPC",
        "tv_symbol": "FOREXCOM:SPXUSD",
        "decimals": 2,
        "prefix": "",
        "suffix": "",
        "category": "US",
    },
    {
        "id": "nasdaq",
        "name": "NASDAQ",
        "short_name": "NASDAQ",
        "symbol": "^IXIC",
        "tv_symbol": "FOREXCOM:NSXUSD",
        "decimals": 2,
        "prefix": "",
        "suffix": "",
        "category": "US",
    },
    {
        "id": "sox",
        "name": "SOX半導体",
        "short_name": "SOX",
        "symbol": "^SOX",
        "tv_symbol": "NASDAQ:SOXX",
        "decimals": 2,
        "prefix": "",
        "suffix": "",
        "category": "US",
    },
    {
        "id": "usdjpy",
        "name": "ドル円",
        "short_name": "USD/JPY",
        "symbol": "JPY=X",
        "tv_symbol": "FX:USDJPY",
        "decimals": 2,
        "prefix": "",
        "suffix": "円",
        "category": "FX",
    },
    {
        "id": "us10y",
        "name": "米10年債利回り",
        "short_name": "米10Y",
        "symbol": "^TNX",
        "tv_symbol": "FRED:DGS10",
        "decimals": 3,
        "prefix": "",
        "suffix": "%",
        "category": "BOND",
    },
    {
        "id": "gold",
        "name": "金 (Gold)",
        "short_name": "金",
        "symbol": "GC=F",
        "tv_symbol": "TVC:GOLD",
        "decimals": 1,
        "prefix": "$",
        "suffix": "",
        "category": "CMD",
    },
    {
        "id": "crude",
        "name": "WTI原油",
        "short_name": "原油",
        "symbol": "CL=F",
        "tv_symbol": "TVC:USOIL",
        "decimals": 2,
        "prefix": "$",
        "suffix": "",
        "category": "CMD",
    },
    {
        "id": "vix",
        "name": "VIX指数",
        "short_name": "VIX",
        "symbol": "^VIX",
        "tv_symbol": "CAPITALCOM:VIX",
        "decimals": 2,
        "prefix": "",
        "suffix": "",
        "category": "VOL",
    },
]

# TOPIX Core30 constituents (30 stocks across 6 sectors)
JP_STOCKS_CONFIG: List[Dict[str, Any]] = [
    # 半導体・電機 (6)
    {"code": "8035", "symbol": "8035.T", "name": "東京エレクトロン", "short": "東エレク", "sector": "半導体・電機", "weight": 2.4},
    {"code": "6857", "symbol": "6857.T", "name": "アドバンテスト", "short": "アドバン", "sector": "半導体・電機", "weight": 2.0},
    {"code": "6861", "symbol": "6861.T", "name": "キーエンス", "short": "キーエンス", "sector": "半導体・電機", "weight": 2.0},
    {"code": "6758", "symbol": "6758.T", "name": "ソニーG", "short": "ソニーG", "sector": "半導体・電機", "weight": 2.6},
    {"code": "6501", "symbol": "6501.T", "name": "日立製作所", "short": "日立", "sector": "半導体・電機", "weight": 2.2},
    {"code": "7741", "symbol": "7741.T", "name": "HOYA", "short": "HOYA", "sector": "半導体・電機", "weight": 1.4},
    # 重工・製造・自動車 (6)
    {"code": "7203", "symbol": "7203.T", "name": "トヨタ自動車", "short": "トヨタ", "sector": "重工・製造・自動車", "weight": 3.4},
    {"code": "7011", "symbol": "7011.T", "name": "三菱重工業", "short": "三菱重工", "sector": "重工・製造・自動車", "weight": 1.7},
    {"code": "6503", "symbol": "6503.T", "name": "三菱電機", "short": "三菱電機", "sector": "重工・製造・自動車", "weight": 1.5},
    {"code": "6981", "symbol": "6981.T", "name": "村田製作所", "short": "村田製", "sector": "重工・製造・自動車", "weight": 1.3},
    {"code": "6752", "symbol": "6752.T", "name": "パナソニックHD", "short": "パナHD", "sector": "重工・製造・自動車", "weight": 1.3},
    {"code": "5803", "symbol": "5803.T", "name": "フジクラ", "short": "フジクラ", "sector": "重工・製造・自動車", "weight": 1.2},
    # 金融 (4)
    {"code": "8306", "symbol": "8306.T", "name": "三菱UFJ", "short": "三菱UFJ", "sector": "金融", "weight": 2.6},
    {"code": "8316", "symbol": "8316.T", "name": "三井住友FG", "short": "三井住友", "sector": "金融", "weight": 1.9},
    {"code": "8411", "symbol": "8411.T", "name": "みずほFG", "short": "みずほFG", "sector": "金融", "weight": 1.6},
    {"code": "8766", "symbol": "8766.T", "name": "東京海上HD", "short": "東京海上", "sector": "金融", "weight": 1.6},
    # 情報・通信・エンタメ (5)
    {"code": "9984", "symbol": "9984.T", "name": "ソフトバンクG", "short": "SBG", "sector": "情報・通信・エンタメ", "weight": 2.1},
    {"code": "9432", "symbol": "9432.T", "name": "NTT", "short": "NTT", "sector": "情報・通信・エンタメ", "weight": 1.8},
    {"code": "9433", "symbol": "9433.T", "name": "KDDI", "short": "KDDI", "sector": "情報・通信・エンタメ", "weight": 1.7},
    {"code": "9434", "symbol": "9434.T", "name": "ソフトバンク", "short": "SB", "sector": "情報・通信・エンタメ", "weight": 1.3},
    {"code": "7974", "symbol": "7974.T", "name": "任天堂", "short": "任天堂", "sector": "情報・通信・エンタメ", "weight": 1.7},
    # 商社・小売・サービス (6)
    {"code": "8058", "symbol": "8058.T", "name": "三菱商事", "short": "三菱商事", "sector": "商社・小売・サービス", "weight": 1.9},
    {"code": "8001", "symbol": "8001.T", "name": "伊藤忠商事", "short": "伊藤忠", "sector": "商社・小売・サービス", "weight": 1.7},
    {"code": "8031", "symbol": "8031.T", "name": "三井物産", "short": "三井物産", "sector": "商社・小売・サービス", "weight": 1.7},
    {"code": "8053", "symbol": "8053.T", "name": "住友商事", "short": "住友商事", "sector": "商社・小売・サービス", "weight": 1.3},
    {"code": "9983", "symbol": "9983.T", "name": "ファーストリテイリング", "short": "ファストリ", "sector": "商社・小売・サービス", "weight": 2.2},
    {"code": "6098", "symbol": "6098.T", "name": "リクルートHD", "short": "リクルート", "sector": "商社・小売・サービス", "weight": 2.0},
    # 素材・医薬・食品 (3)
    {"code": "4063", "symbol": "4063.T", "name": "信越化学", "short": "信越化学", "sector": "素材・医薬・食品", "weight": 1.8},
    {"code": "4502", "symbol": "4502.T", "name": "武田薬品", "short": "武田薬品", "sector": "素材・医薬・食品", "weight": 1.4},
    {"code": "2914", "symbol": "2914.T", "name": "JT", "short": "JT", "sector": "素材・医薬・食品", "weight": 1.5},
]

# NEXT FUNDS TOPIX-17 Sector ETFs (1617.T - 1633.T)
TOPIX17_CONFIG: List[Dict[str, Any]] = [
    {"code": "1617", "symbol": "1617.T", "name": "食品", "short": "食品"},
    {"code": "1618", "symbol": "1618.T", "name": "エネルギー資源", "short": "エネルギー"},
    {"code": "1619", "symbol": "1619.T", "name": "建設・資材", "short": "建設・資材"},
    {"code": "1620", "symbol": "1620.T", "name": "素材・化学", "short": "素材・化学"},
    {"code": "1621", "symbol": "1621.T", "name": "医薬品", "short": "医薬品"},
    {"code": "1622", "symbol": "1622.T", "name": "自動車・輸送機", "short": "自動車・輸送"},
    {"code": "1623", "symbol": "1623.T", "name": "鉄鋼・非鉄", "short": "鉄鋼・非鉄"},
    {"code": "1624", "symbol": "1624.T", "name": "機械", "short": "機械"},
    {"code": "1625", "symbol": "1625.T", "name": "電機・精密", "short": "電機・精密"},
    {"code": "1626", "symbol": "1626.T", "name": "情報通信・サービス", "short": "情報通信"},
    {"code": "1627", "symbol": "1627.T", "name": "電力・ガス", "short": "電力・ガス"},
    {"code": "1628", "symbol": "1628.T", "name": "運輸・物流", "short": "運輸・物流"},
    {"code": "1629", "symbol": "1629.T", "name": "商社・卸売", "short": "商社・卸売"},
    {"code": "1630", "symbol": "1630.T", "name": "小売", "short": "小売"},
    {"code": "1631", "symbol": "1631.T", "name": "銀行", "short": "銀行"},
    {"code": "1632", "symbol": "1632.T", "name": "金融(除銀行)", "short": "金融(除銀)"},
    {"code": "1633", "symbol": "1633.T", "name": "不動産", "short": "不動産"},
]

FEEDS_CONFIG: List[Dict[str, Any]] = [
    # Markets (株式・市場)
    {
        "url": "https://news.google.com/rss/search?q=site:finance.yahoo.co.jp+OR+%E6%97%A5%E7%B5%8C%E5%B9%B3%E5%9D%87+OR+%E6%A0%AA%E4%BE%A1&hl=ja&gl=JP&ceid=JP:ja",
        "source": "Yahoo!ファイナンス",
        "source_key": "yahoo_jp",
        "category": "markets",
        "strip_google_suffix": True,
    },
    {
        "url": "https://assets.wor.jp/rss/rdf/nikkei/news.rdf",
        "source": "日経新聞",
        "source_key": "nikkei",
        "category": "economy",
        "auto_classify": True,
        "strip_google_suffix": False,
    },
    {
        "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664",
        "source": "CNBC Markets",
        "source_key": "cnbc",
        "category": "markets",
        "strip_google_suffix": False,
    },
    {
        "url": "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EGSPC&region=US&lang=en-US",
        "source": "Yahoo! Finance",
        "source_key": "yahoo_us",
        "category": "markets",
        "strip_google_suffix": False,
    },
    # Economy (経済・金融)
    {
        "url": "https://www3.nhk.or.jp/rss/news/cat5.xml",
        "source": "NHK経済",
        "source_key": "nhk_econ",
        "category": "economy",
        "strip_google_suffix": False,
    },
    {
        "url": "https://news.yahoo.co.jp/rss/categories/business.xml",
        "source": "Yahoo!経済",
        "source_key": "yahoo_econ",
        "category": "economy",
        "strip_google_suffix": False,
    },
    {
        "url": "https://news.google.com/rss/search?q=site:jp.reuters.com&hl=ja&gl=JP&ceid=JP:ja",
        "source": "ロイター",
        "source_key": "reuters",
        "category": "economy",
        "auto_classify": True,
        "strip_google_suffix": True,
    },
    {
        "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258",
        "source": "CNBC Economy",
        "source_key": "cnbc",
        "category": "economy",
        "strip_google_suffix": False,
    },
    # Politics & International (政治・国際)
    {
        "url": "https://www3.nhk.or.jp/rss/news/cat4.xml",
        "source": "NHK政治",
        "source_key": "nhk_pol",
        "category": "politics",
        "strip_google_suffix": False,
    },
    {
        "url": "https://www3.nhk.or.jp/rss/news/cat6.xml",
        "source": "NHK国際",
        "source_key": "nhk_world",
        "category": "politics",
        "strip_google_suffix": False,
    },
    {
        "url": "https://news.yahoo.co.jp/rss/topics/world.xml",
        "source": "Yahoo!国際",
        "source_key": "yahoo_world",
        "category": "politics",
        "strip_google_suffix": False,
    },
]

MARKET_KEYWORDS = (
    "日経", "株価", "株式", "東証", "TOPIX", "S&P", "ナスダック", "ダウ", "SOX",
    "半導体", "相場", "NY株", "米株", "日本株", "決算", "上場", "IPO", "配当",
    "自社株", "為替", "ドル円", "円安", "円高", "先物", "原油", "金相場", "ビットコイン",
    "国債", "利回り", "長期金利", "エヌビディア", "テスラ", "アップル", "投資",
)
POLITICS_KEYWORDS = (
    "大統領", "首相", "トランプ", "政府", "国会", "法案", "選挙", "外交", "首脳",
    "与党", "野党", "自民", "維新", "立憲", "公明", "党大会", "派閥", "安倍派",
    "内閣", "大臣", "制裁", "ウクライナ", "ロシア", "中国", "台湾",
    "中東", "イスラエル", "イラン", "北朝鮮", "EU", "G7", "G20", "NATO", "国連",
    "安全保障", "防衛", "条約", "大使", "関税", "政権", "政治",
)


def http_get_bytes(url: str, retries: int = 2) -> bytes:
    last_exc: Optional[Exception] = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json, application/xml, text/xml, application/rss+xml, */*",
                    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code == 429 and attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            if attempt + 1 < retries and exc.code >= 500:
                time.sleep(1.0)
                continue
            raise
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(1.0)
    assert last_exc is not None
    raise last_exc


def fetch_yahoo_chart_json(sym: str, query_str: str) -> Dict[str, Any]:
    enc = urllib.parse.quote(sym, safe="")
    last_exc: Optional[Exception] = None
    for host in YAHOO_HOSTS:
        url = f"https://{host}/v8/finance/chart/{enc}?{query_str}"
        try:
            raw = http_get_bytes(url, retries=2)
            data = json.loads(raw.decode("utf-8", errors="replace"))
            results = data.get("chart", {}).get("result")
            if not results:
                raise ValueError(f"Empty chart result for {sym}")
            return results[0]
        except Exception as exc:
            last_exc = exc
            time.sleep(0.2)
    assert last_exc is not None
    raise last_exc


def safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def downsample(values: List[float], max_points: int = MAX_SPARKLINE_POINTS, decimals: int = 2) -> List[float]:
    clean: List[float] = []
    for v in values:
        sf = safe_float(v)
        if sf is not None:
            clean.append(round(sf, decimals))
    if len(clean) <= max_points:
        return clean
    step = (len(clean) - 1) / float(max_points - 1)
    return [clean[round(i * step)] for i in range(max_points)]


def clean_text(raw: Optional[str]) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_google_title(title: str) -> str:
    parts = re.split(r"\s+-\s+", title)
    if len(parts) >= 2:
        tail = parts[-1].strip()
        if any(
            k in tail
            for k in (
                "ロイター", "Reuters", "Yahoo!", "ファイナンス", "日本経済新聞", "日経",
                "ブルームバーグ", "Bloomberg", "みんかぶ", "株探", "NHK", "共同通信",
                "時事", "東洋経済", "ダイヤモンド", "CNN", "BBC",
            )
        ):
            return " - ".join(parts[:-1]).strip()
    return title.strip()


def classify_reuters_category(title: str, summary: str) -> str:
    blob = f"{title} {summary}"
    market_score = sum(1 for kw in MARKET_KEYWORDS if kw in blob)
    pol_score = sum(1 for kw in POLITICS_KEYWORDS if kw in blob)
    if market_score > pol_score and market_score >= 1:
        return "markets"
    if pol_score > market_score and pol_score >= 1:
        return "politics"
    return "economy"


def parse_datetime_to_jst(raw: Optional[str]) -> Optional[dt.datetime]:
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(JST)
    except Exception:
        pass
    try:
        iso = s.replace("Z", "+00:00")
        parsed = dt.datetime.fromisoformat(iso)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=JST)
        return parsed.astimezone(JST)
    except Exception:
        pass
    return None


def normalize_title_key(title: str) -> str:
    return re.sub(r"[\s\W_]+", "", title.lower())[:60]


def quote_url_for_symbol(symbol: str, market: str = "") -> str:
    if symbol.upper().endswith(".T") or market.upper() == "JP":
        return f"https://finance.yahoo.co.jp/quote/{urllib.parse.quote(symbol, safe='.')}"
    return f"https://finance.yahoo.com/quote/{urllib.parse.quote(symbol, safe='.-^=')}"


def load_previous_market_data(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"window\.MARKET_DATA\s*=\s*(\{.*\})\s*;?\s*$", text, flags=re.S)
        if not m:
            return {}
        data = json.loads(m.group(1))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def fetch_index_via_chart_api(cfg: Dict[str, Any], override_sym: Optional[str] = None,
                              override_name: Optional[str] = None,
                              override_short: Optional[str] = None) -> Dict[str, Any]:
    sym = override_sym or cfg["symbol"]
    name = override_name or cfg["name"]
    short_name = override_short or cfg["short_name"]
    decimals = int(cfg["decimals"])

    res_1d = fetch_yahoo_chart_json(sym, "range=1d&interval=5m")
    meta = res_1d.get("meta", {})

    price = safe_float(meta.get("regularMarketPrice"))
    prev_close = safe_float(meta.get("previousClose"))
    if prev_close is None:
        prev_close = safe_float(meta.get("chartPreviousClose"))

    raw_closes = (
        res_1d.get("indicators", {})
        .get("quote", [{}])[0]
        .get("close", [])
    )
    spark_vals = [v for v in (safe_float(x) for x in raw_closes) if v is not None]

    if len(spark_vals) < 3 or prev_close is None or price is None:
        res_5d = fetch_yahoo_chart_json(sym, "range=5d&interval=1d")
        meta_5d = res_5d.get("meta", {})
        if price is None:
            price = safe_float(meta_5d.get("regularMarketPrice"))
        daily_closes = [
            v
            for v in (
                safe_float(x)
                for x in res_5d.get("indicators", {}).get("quote", [{}])[0].get("close", [])
            )
            if v is not None
        ]
        if len(spark_vals) < 3 and daily_closes:
            spark_vals = daily_closes
        if prev_close is None and len(daily_closes) >= 2:
            prev_close = daily_closes[-2]
        elif prev_close is None and daily_closes:
            prev_close = daily_closes[-1]

    if price is None:
        raise ValueError(f"Missing price for {sym}")
    prev_close = prev_close if prev_close is not None else price

    if spark_vals:
        if abs(spark_vals[-1] - price) > 1e-6:
            spark_vals.append(price)
    else:
        spark_vals = [prev_close, price]

    change = price - prev_close
    change_pct = (change / prev_close * 100.0) if prev_close else 0.0

    mkt_ts = meta.get("regularMarketTime")
    market_time = ""
    if isinstance(mkt_ts, (int, float)):
        market_time = dt.datetime.fromtimestamp(float(mkt_ts), tz=JST).strftime("%m/%d %H:%M")

    item: Dict[str, Any] = {
        "id": cfg["id"],
        "name": name,
        "short_name": short_name,
        "symbol": sym,
        "tv_symbol": cfg["tv_symbol"],
        "price": round(price, decimals),
        "prev_close": round(prev_close, decimals),
        "change": round(change, decimals),
        "change_pct": round(change_pct, 2),
        "decimals": decimals,
        "prefix": cfg["prefix"],
        "suffix": cfg["suffix"],
        "category": cfg["category"],
        "sparkline": downsample(spark_vals, MAX_SPARKLINE_POINTS, max(decimals, 2)),
        "market_time": market_time,
    }
    if cfg.get("is_primary"):
        item["is_primary"] = True
    return item


def fetch_index_via_yfinance(cfg: Dict[str, Any]) -> Dict[str, Any]:
    sym = cfg["symbol"]
    decimals = int(cfg["decimals"])
    ticker = yf.Ticker(sym)
    fi = ticker.fast_info
    price = safe_float(fi.get("last_price"))
    prev_close = safe_float(fi.get("previous_close"))
    hist = ticker.history(period="1d", interval="5m")
    spark_vals: List[float] = []
    if hist is not None and not hist.empty and "Close" in hist:
        spark_vals = [v for v in (safe_float(x) for x in hist["Close"].dropna().tolist()) if v is not None]
    if len(spark_vals) < 3:
        hist5 = ticker.history(period="5d", interval="1d")
        if hist5 is not None and not hist5.empty and "Close" in hist5:
            daily = [v for v in (safe_float(x) for x in hist5["Close"].dropna().tolist()) if v is not None]
            if not spark_vals:
                spark_vals = daily
            if prev_close is None and len(daily) >= 2:
                prev_close = daily[-2]
            if price is None and daily:
                price = daily[-1]
    if price is None:
        return fetch_index_via_chart_api(cfg)
    prev_close = prev_close if prev_close is not None else price
    if not spark_vals:
        spark_vals = [prev_close, price]
    change = price - prev_close
    change_pct = (change / prev_close * 100.0) if prev_close else 0.0
    market_time = dt.datetime.now(JST).strftime("%m/%d %H:%M")
    item: Dict[str, Any] = {
        "id": cfg["id"],
        "name": cfg["name"],
        "short_name": cfg["short_name"],
        "symbol": sym,
        "tv_symbol": cfg["tv_symbol"],
        "price": round(price, decimals),
        "prev_close": round(prev_close, decimals),
        "change": round(change, decimals),
        "change_pct": round(change_pct, 2),
        "decimals": decimals,
        "prefix": cfg["prefix"],
        "suffix": cfg["suffix"],
        "category": cfg["category"],
        "sparkline": downsample(spark_vals, MAX_SPARKLINE_POINTS, max(decimals, 2)),
        "market_time": market_time,
    }
    if cfg.get("is_primary"):
        item["is_primary"] = True
    return item


def fetch_all_indices() -> Tuple[List[Dict[str, Any]], List[str]]:
    indices: List[Dict[str, Any]] = []
    errors: List[str] = []
    for cfg in INDICES_CONFIG:
        item = None
        last_err: Optional[Exception] = None
        try:
            if yf is not None:
                try:
                    item = fetch_index_via_yfinance(cfg)
                except Exception:
                    item = fetch_index_via_chart_api(cfg)
            else:
                item = fetch_index_via_chart_api(cfg)
        except Exception as exc:
            last_err = exc
            for fb in cfg.get("fallback_symbols", []):
                fb_sym, fb_name, fb_short = fb
                try:
                    item = fetch_index_via_chart_api(
                        cfg,
                        override_sym=fb_sym,
                        override_name=fb_name,
                        override_short=fb_short,
                    )
                    print(f"  [FALLBACK] {cfg['symbol']} -> {fb_sym}")
                    last_err = None
                    break
                except Exception as fb_exc:
                    last_err = fb_exc

        if item is not None:
            indices.append(item)
            sign = "+" if item["change"] >= 0 else ""
            print(
                f"  [OK] {item['name']} ({item['symbol']}): "
                f"{item['price']} ({sign}{item['change_pct']}%)"
            )
        else:
            errors.append(f"Index {cfg['symbol']}: {last_err}")
            print(f"  [ERR] {cfg['name']} ({cfg['symbol']}): {last_err}")
    return indices, errors


def fetch_topix_chart(topix_item: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[str]]:
    errors: List[str] = []
    sym = topix_item["symbol"] if topix_item else "1306.T"
    name = topix_item["name"] if topix_item else "TOPIX (連動ETF 1306)"
    prev_close = safe_float(topix_item.get("prev_close")) if topix_item else None
    price = safe_float(topix_item.get("price")) if topix_item else None
    change = safe_float(topix_item.get("change")) if topix_item else None
    change_pct = safe_float(topix_item.get("change_pct")) if topix_item else None

    range_specs = [
        ("1d", "range=1d&interval=5m", "%H:%M"),
        ("1m", "range=1mo&interval=1d", "%m/%d"),
        ("3m", "range=3mo&interval=1d", "%m/%d"),
        ("1y", "range=1y&interval=1d", "%y/%m/%d"),
    ]
    ranges: Dict[str, List[List[Any]]] = {}

    for key, qs, fmt in range_specs:
        try:
            res = fetch_yahoo_chart_json(sym, qs)
            meta = res.get("meta", {})
            if prev_close is None:
                prev_close = safe_float(meta.get("previousClose")) or safe_float(meta.get("chartPreviousClose"))
            timestamps = res.get("timestamp") or []
            q = (res.get("indicators", {}).get("quote") or [{}])[0]
            opens = q.get("open") or []
            highs = q.get("high") or []
            lows = q.get("low") or []
            closes = q.get("close") or []
            pts: List[List[Any]] = []
            for i, ts in enumerate(timestamps):
                if not isinstance(ts, (int, float)):
                    continue
                c = safe_float(closes[i]) if i < len(closes) else None
                if c is None:
                    continue
                o = safe_float(opens[i]) if i < len(opens) else c
                h = safe_float(highs[i]) if i < len(highs) else max(o or c, c)
                l = safe_float(lows[i]) if i < len(lows) else min(o or c, c)
                if o is None:
                    o = c
                if h is None:
                    h = max(o, c)
                if l is None:
                    l = min(o, c)
                label = dt.datetime.fromtimestamp(float(ts), tz=JST).strftime(fmt)
                pts.append([label, round(o, 1), round(h, 1), round(l, 1), round(c, 1)])
            ranges[key] = pts
            print(f"  [OK] TOPIX chart {sym} [{key}]: {len(pts)} pts")
        except Exception as exc:
            ranges[key] = []
            msg = f"TOPIX chart {sym} [{key}]: {exc}"
            errors.append(msg)
            print(f"  [ERR] {msg}")

    return (
        {
            "symbol": sym,
            "name": name,
            "currency": "JPY",
            "price": price,
            "prev_close": prev_close,
            "change": change,
            "change_pct": change_pct,
            "ranges": ranges,
            "url": quote_url_for_symbol(sym, "JP"),
        },
        errors,
    )


def _fetch_single_jp_quote(cfg: Dict[str, Any], include_sector: bool = True) -> Dict[str, Any]:
    sym = cfg["symbol"]
    res = fetch_yahoo_chart_json(sym, "range=1d&interval=1d")
    meta = res.get("meta", {})
    price_f = safe_float(meta.get("regularMarketPrice"))
    prev_f = safe_float(meta.get("previousClose"))
    if prev_f is None:
        prev_f = safe_float(meta.get("chartPreviousClose"))
    if price_f is None:
        raise ValueError("missing or non-finite price")
    prev_f = prev_f if prev_f is not None else price_f
    chg = price_f - prev_f
    pct = (chg / prev_f * 100.0) if prev_f else 0.0
    out: Dict[str, Any] = {
        "code": cfg["code"],
        "symbol": sym,
        "name": cfg["name"],
        "short": cfg.get("short", cfg["name"]),
        "price": round(price_f, 1),
        "prev_close": round(prev_f, 1),
        "change": round(chg, 1),
        "change_pct": round(pct, 2),
        "url": quote_url_for_symbol(sym, "JP"),
    }
    if include_sector:
        out["sector"] = cfg.get("sector", "その他")
        out["weight"] = cfg.get("weight", 1.2)
    return out


def fetch_jp_stocks() -> Tuple[List[Dict[str, Any]], List[str]]:
    stocks_by_code: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        fut_map = {executor.submit(_fetch_single_jp_quote, cfg, True): cfg for cfg in JP_STOCKS_CONFIG}
        for fut in concurrent.futures.as_completed(fut_map):
            cfg = fut_map[fut]
            try:
                item = fut.result()
                stocks_by_code[cfg["code"]] = item
            except Exception as exc:
                errors.append(f"JP Stock {cfg['symbol']}: {exc}")
    ordered = [stocks_by_code[c["code"]] for c in JP_STOCKS_CONFIG if c["code"] in stocks_by_code]
    print(f"  [OK] TOPIX Core30 Stocks: {len(ordered)}/{len(JP_STOCKS_CONFIG)}")
    return ordered, errors


def fetch_topix17() -> Tuple[List[Dict[str, Any]], List[str]]:
    items_by_code: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        fut_map = {executor.submit(_fetch_single_jp_quote, cfg, False): cfg for cfg in TOPIX17_CONFIG}
        for fut in concurrent.futures.as_completed(fut_map):
            cfg = fut_map[fut]
            try:
                item = fut.result()
                items_by_code[cfg["code"]] = item
            except Exception as exc:
                errors.append(f"TOPIX-17 {cfg['symbol']}: {exc}")
    ordered = [items_by_code[c["code"]] for c in TOPIX17_CONFIG if c["code"] in items_by_code]
    print(f"  [OK] TOPIX-17 Sector ETFs: {len(ordered)}/{len(TOPIX17_CONFIG)}")
    return ordered, errors


def fetch_watchlist(base_dir: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    wl_path = base_dir / "watchlist.json"
    errors: List[str] = []
    if not wl_path.exists():
        print("  [WARN] watchlist.json not found — skipping watchlist.")
        return [], errors
    try:
        raw_cfg = json.loads(wl_path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw_cfg, list):
            raise ValueError("watchlist.json must be a JSON array")
    except Exception as exc:
        msg = f"Watchlist config error: {exc}"
        errors.append(msg)
        print(f"  [ERR] {msg}")
        return [], errors

    def _fetch_one(entry: Dict[str, Any]) -> Dict[str, Any]:
        sym = str(entry.get("symbol", "")).strip()
        if not sym:
            raise ValueError("empty symbol in watchlist.json")
        name = str(entry.get("name", sym)).strip() or sym
        market = str(entry.get("market", "JP" if sym.upper().endswith(".T") else "US")).strip().upper()
        note = str(entry.get("note", "")).strip()

        res_1d = fetch_yahoo_chart_json(sym, "range=1d&interval=5m")
        meta = res_1d.get("meta", {})
        price = safe_float(meta.get("regularMarketPrice"))
        prev_close = safe_float(meta.get("previousClose"))
        if prev_close is None:
            prev_close = safe_float(meta.get("chartPreviousClose"))
        currency = str(meta.get("currency") or ("JPY" if market == "JP" else "USD")).upper()

        raw_closes = res_1d.get("indicators", {}).get("quote", [{}])[0].get("close", [])
        spark_vals = [v for v in (safe_float(x) for x in raw_closes) if v is not None]

        if len(spark_vals) < 3 or price is None or prev_close is None:
            res_5d = fetch_yahoo_chart_json(sym, "range=5d&interval=1d")
            meta_5d = res_5d.get("meta", {})
            if price is None:
                price = safe_float(meta_5d.get("regularMarketPrice"))
            if not currency:
                currency = str(meta_5d.get("currency") or ("JPY" if market == "JP" else "USD")).upper()
            daily_closes = [
                v
                for v in (
                    safe_float(x)
                    for x in res_5d.get("indicators", {}).get("quote", [{}])[0].get("close", [])
                )
                if v is not None
            ]
            if len(spark_vals) < 3 and daily_closes:
                spark_vals = daily_closes
            if prev_close is None and len(daily_closes) >= 2:
                prev_close = daily_closes[-2]
            elif prev_close is None and daily_closes:
                prev_close = daily_closes[-1]

        if price is None:
            raise ValueError(f"missing price for {sym}")
        prev_close = prev_close if prev_close is not None else price
        if spark_vals:
            if abs(spark_vals[-1] - price) > 1e-6:
                spark_vals.append(price)
        else:
            spark_vals = [prev_close, price]

        change = price - prev_close
        change_pct = (change / prev_close * 100.0) if prev_close else 0.0
        decimals = 1 if currency == "JPY" else 2
        mkt_ts = meta.get("regularMarketTime")
        market_time = ""
        if isinstance(mkt_ts, (int, float)):
            market_time = dt.datetime.fromtimestamp(float(mkt_ts), tz=JST).strftime("%m/%d %H:%M")

        return {
            "symbol": sym,
            "name": name,
            "market": market,
            "note": note,
            "currency": currency,
            "decimals": decimals,
            "price": round(price, decimals),
            "prev_close": round(prev_close, decimals),
            "change": round(change, decimals),
            "change_pct": round(change_pct, 2),
            "sparkline": downsample(spark_vals, MAX_SPARKLINE_POINTS, max(decimals, 2)),
            "market_time": market_time,
            "url": quote_url_for_symbol(sym, market),
        }

    results: List[Optional[Dict[str, Any]]] = [None] * len(raw_cfg)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        fut_map = {}
        for idx, entry in enumerate(raw_cfg):
            if isinstance(entry, dict):
                fut_map[executor.submit(_fetch_one, entry)] = idx
        for fut in concurrent.futures.as_completed(fut_map):
            idx = fut_map[fut]
            try:
                results[idx] = fut.result()
            except Exception as exc:
                sym = str(raw_cfg[idx].get("symbol", f"#{idx}"))
                errors.append(f"Watchlist {sym}: {exc}")

    items = [r for r in results if r is not None]
    print(f"  [OK] Watchlist: {len(items)}/{len(raw_cfg)}")
    return items, errors


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()


def parse_feed_stdlib(raw_bytes: bytes) -> List[Dict[str, str]]:
    text = raw_bytes.decode("utf-8", errors="replace").lstrip("\ufeff")
    root = ET.fromstring(text)
    entries: List[Dict[str, str]] = []

    for elem in root.iter():
        lname = _local_tag(elem.tag)
        if lname not in ("item", "entry"):
            continue
        title = ""
        link = ""
        pub_date = ""
        summary = ""
        for child in elem:
            cname = _local_tag(child.tag)
            ctext = (child.text or "").strip()
            if cname == "title" and not title:
                title = ctext
            elif cname == "link" and not link:
                href = child.attrib.get("href", "").strip()
                link = href if href else ctext
            elif cname in ("pubdate", "date", "updated", "published") and not pub_date:
                pub_date = ctext
            elif cname in ("description", "summary", "encoded") and not summary:
                summary = ctext
        if title and link:
            entries.append(
                {
                    "title": title,
                    "link": link,
                    "pub_date": pub_date,
                    "summary": summary,
                }
            )
    return entries


def parse_feed(raw_bytes: bytes) -> List[Dict[str, str]]:
    if feedparser is not None:
        parsed = feedparser.parse(raw_bytes)
        out: List[Dict[str, str]] = []
        for e in parsed.entries:
            title = str(e.get("title", "")).strip()
            link = str(e.get("link", "")).strip()
            pub_date = str(
                e.get("published") or e.get("updated") or e.get("date") or ""
            ).strip()
            summary = str(e.get("summary") or e.get("description") or "").strip()
            if title and link:
                out.append(
                    {
                        "title": title,
                        "link": link,
                        "pub_date": pub_date,
                        "summary": summary,
                    }
                )
        if out:
            return out
    return parse_feed_stdlib(raw_bytes)


def fetch_all_news(now_jst: dt.datetime) -> Tuple[List[Dict[str, Any]], List[str]]:
    items: List[Dict[str, Any]] = []
    errors: List[str] = []
    seen_titles = set()
    seen_links = set()

    for fcfg in FEEDS_CONFIG:
        url = fcfg["url"]
        source = fcfg["source"]
        try:
            raw_bytes = http_get_bytes(url)
            parsed_entries = parse_feed(raw_bytes)
            added = 0
            for entry in parsed_entries:
                if added >= MAX_ITEMS_PER_FEED:
                    break
                title = clean_text(entry["title"])
                if fcfg.get("strip_google_suffix"):
                    title = clean_google_title(title)
                link = entry["link"].strip()
                if not title or not link:
                    continue
                if not (link.startswith("http://") or link.startswith("https://")):
                    continue

                tkey = normalize_title_key(title)
                if tkey in seen_titles or link in seen_links:
                    continue
                seen_titles.add(tkey)
                seen_links.add(link)

                summary = clean_text(entry["summary"])
                if summary == title or (
                    fcfg.get("strip_google_suffix")
                    and len(summary) > 0
                    and title in summary
                    and len(summary) < len(title) + 40
                ):
                    summary = ""
                if len(summary) > 180:
                    summary = summary[:177].rstrip() + "..."

                pub_dt = parse_datetime_to_jst(entry["pub_date"]) or now_jst
                if pub_dt > now_jst + dt.timedelta(minutes=10):
                    pub_dt = now_jst

                category = fcfg["category"]
                if fcfg.get("auto_classify"):
                    category = classify_reuters_category(title, summary)

                item_id = hashlib.sha1(f"{source}:{link}".encode("utf-8")).hexdigest()[:12]
                items.append(
                    {
                        "id": item_id,
                        "title": title,
                        "link": link,
                        "source": source,
                        "source_key": fcfg["source_key"],
                        "category": category,
                        "published_iso": pub_dt.isoformat(timespec="seconds"),
                        "published_display": pub_dt.strftime("%m/%d %H:%M"),
                        "summary": summary,
                    }
                )
                added += 1
            print(f"  [OK] {source}: {added} items")
        except Exception as exc:
            msg = f"Feed {source}: {exc}"
            errors.append(msg)
            print(f"  [ERR] {msg}")

    items.sort(key=lambda x: x["published_iso"], reverse=True)
    if len(items) > MAX_TOTAL_NEWS:
        items = items[:MAX_TOTAL_NEWS]
    return items, errors


def _extract_json_object(text: str) -> Dict[str, Any]:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s).strip()
    try:
        parsed = json.loads(s)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    m = re.search(r"\{.*\}", s, flags=re.S)
    if m:
        parsed = json.loads(m.group(0))
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Gemini response did not contain a valid JSON object")


def generate_ai_summary(
    news: List[Dict[str, Any]],
    indices: List[Dict[str, Any]],
    now_jst: dt.datetime,
    prev_summary: Optional[Dict[str, Any]],
) -> Tuple[Dict[str, Any], List[str]]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    errors: List[str] = []

    if not api_key:
        print("  [SKIP] GEMINI_API_KEY is not set (status=no_key).")
        return (
            {
                "status": "no_key",
                "model": model,
                "updated_at": "",
                "overview": "",
                "top5": [],
                "message": "APIキー未設定（設定後に毎時自動要約が表示されます）",
            },
            errors,
        )

    if not news:
        msg = "No news items available for AI summarization."
        errors.append(msg)
        if isinstance(prev_summary, dict) and prev_summary.get("status") == "ok" and prev_summary.get("top5"):
            kept = dict(prev_summary)
            kept["stale"] = True
            return kept, errors
        return (
            {
                "status": "error",
                "model": model,
                "updated_at": now_jst.strftime("%Y-%m-%d %H:%M JST"),
                "overview": "",
                "top5": [],
                "message": "要約対象のニュースが取得できませんでした。",
            },
            errors,
        )

    selected_news = news[:MAX_AI_NEWS_INPUT]
    news_lines = []
    for i, item in enumerate(selected_news, start=1):
        news_lines.append(
            f"{i}. [{item.get('category', '')}] ({item.get('source', '')} / {item.get('published_display', '')}) "
            f"{item.get('title', '')} | URL: {item.get('link', '')}"
        )

    idx_lines = []
    for idx in indices[:8]:
        sign = "+" if float(idx.get("change", 0)) >= 0 else ""
        idx_lines.append(f"- {idx.get('name', '')}: {idx.get('price', '')} ({sign}{idx.get('change_pct', '')}%)")

    system_instruction = (
        "あなたは機関投資家向けマーケットアナリストです。"
        "与えられた最新ニュース一覧と主要指数から、株式・為替・金利・商品市場への影響が大きい"
        "「重要ニュースTOP5」と「今日の市場総括（2〜3文）」を日本語で厳選・要約してください。"
        "必ず指定のJSON構造のみを返し、事実に基づかない推測や投資助言（売買推奨）は書かないでください。"
        "sentimentは bullish / bearish / neutral のいずれかのみ使用し、url・source・publishedは入力ニュースの値をそのまま使ってください。"
    )

    prompt = (
        "【最新主要指数】\n"
        + ("\n".join(idx_lines) if idx_lines else "（指数データなし）")
        + "\n\n【最新ニュース一覧】\n"
        + "\n".join(news_lines)
        + "\n\n次のJSONスキーマのみで出力してください:\n"
        '{\n'
        '  "overview": "今日の市場総括（2〜3文、簡潔かつ具体的に）",\n'
        '  "top5": [\n'
        '    {\n'
        '      "rank": 1,\n'
        '      "title": "ニュース見出し（日本語、簡潔に）",\n'
        '      "summary": "要点（3行以内・80〜140文字目安）",\n'
        '      "sentiment": "bullish | bearish | neutral",\n'
        '      "impact": "影響しやすい市場・セクター（例: 日本半導体株・ドル円）",\n'
        '      "source": "配信元",\n'
        '      "url": "入力のURL",\n'
        '      "published": "入力の公開時刻"\n'
        '    }\n'
        '  ]\n'
        '}'
    )

    body_dict = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "maxOutputTokens": 2048,
        },
    }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model, safe='-.')}:generateContent"
    data_bytes = json.dumps(body_dict, ensure_ascii=False).encode("utf-8")

    try:
        req = urllib.request.Request(
            url,
            data=data_bytes,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
                "User-Agent": USER_AGENT,
            },
        )
        with urllib.request.urlopen(req, timeout=GEMINI_TIMEOUT) as resp:
            resp_json = json.loads(resp.read().decode("utf-8", errors="replace"))

        candidates = resp_json.get("candidates") or []
        if not candidates:
            raise ValueError("Empty candidates from Gemini API")
        parts = candidates[0].get("content", {}).get("parts") or []
        text_chunks = [str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("text")]
        raw_text = "\n".join(text_chunks).strip()
        if not raw_text:
            raise ValueError("Empty text content from Gemini API")

        parsed = _extract_json_object(raw_text)
        overview = clean_text(str(parsed.get("overview", "")))
        raw_top5 = parsed.get("top5")
        if not isinstance(raw_top5, list):
            raise ValueError("Gemini JSON missing 'top5' array")

        valid_urls = {str(item.get("link", "")) for item in selected_news}
        sanitized_top5: List[Dict[str, Any]] = []
        for idx_i, entry in enumerate(raw_top5[:5], start=1):
            if not isinstance(entry, dict):
                continue
            sentiment = str(entry.get("sentiment", "neutral")).strip().lower()
            if sentiment not in ("bullish", "bearish", "neutral"):
                sentiment = "neutral"
            entry_url = str(entry.get("url", "")).strip()
            if not (entry_url.startswith("https://") or entry_url.startswith("http://")):
                entry_url = ""
            elif valid_urls and entry_url not in valid_urls:
                # Keep only safe http(s) URLs from inputs if model slightly modified it
                entry_url = ""
            sanitized_top5.append(
                {
                    "rank": int(entry.get("rank") or idx_i),
                    "title": clean_text(str(entry.get("title", "")))[:120],
                    "summary": clean_text(str(entry.get("summary", "")))[:260],
                    "sentiment": sentiment,
                    "impact": clean_text(str(entry.get("impact", "")))[:80],
                    "source": clean_text(str(entry.get("source", "")))[:40],
                    "url": entry_url,
                    "published": clean_text(str(entry.get("published", "")))[:24],
                }
            )

        if not sanitized_top5:
            raise ValueError("Gemini JSON returned empty top5")

        print(f"  [OK] AI Briefing generated via {model}: {len(sanitized_top5)} items")
        return (
            {
                "status": "ok",
                "model": model,
                "updated_at": now_jst.strftime("%Y-%m-%d %H:%M JST"),
                "overview": overview,
                "top5": sanitized_top5,
                "stale": False,
            },
            errors,
        )
    except Exception as exc:
        # Never expose API key in logs or errors
        err_msg = str(exc).replace(api_key, "***") if api_key else str(exc)
        errors.append(f"AI Summary ({model}): {err_msg}")
        print(f"  [WARN] AI Summary failed ({model}): {err_msg}")
        if isinstance(prev_summary, dict) and prev_summary.get("status") == "ok" and prev_summary.get("top5"):
            kept = dict(prev_summary)
            kept["stale"] = True
            kept["last_error"] = "最新要約の取得に失敗したため、前回結果を保持しています。"
            print("  [INFO] Preserved previous aiSummary.")
            return kept, errors
        return (
            {
                "status": "error",
                "model": model,
                "updated_at": now_jst.strftime("%Y-%m-%d %H:%M JST"),
                "overview": "",
                "top5": [],
                "message": "AI要約の一時取得エラー（次回更新時に再試行します）",
            },
            errors,
        )


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    t_start = time.time()
    base_dir = Path(__file__).resolve().parent
    out_path = base_dir / "market_data.js"
    prev_data = load_previous_market_data(out_path)
    prev_ai = prev_data.get("aiSummary") if isinstance(prev_data, dict) else None

    now_jst = dt.datetime.now(JST)
    mode_parts = ["python"]
    if yf is not None:
        mode_parts.append("yfinance")
    if feedparser is not None:
        mode_parts.append("feedparser")
    print(f"=== Market Data Update ({now_jst.strftime('%Y-%m-%d %H:%M:%S JST')}) ===")
    print(f"Libs: yfinance={'YES' if yf else 'NO (urllib fallback)'}, feedparser={'YES' if feedparser else 'NO (xml fallback)'}")

    indices: List[Dict[str, Any]] = []
    idx_errors: List[str] = []
    topix_chart: Dict[str, Any] = {}
    tc_errors: List[str] = []
    jp_stocks: List[Dict[str, Any]] = []
    jp_errors: List[str] = []
    topix17: List[Dict[str, Any]] = []
    t17_errors: List[str] = []
    watchlist: List[Dict[str, Any]] = []
    wl_errors: List[str] = []
    news: List[Dict[str, Any]] = []
    news_errors: List[str] = []
    ai_summary: Dict[str, Any] = {}
    ai_errors: List[str] = []

    print("\n[1/6] Fetching market indices...")
    try:
        indices, idx_errors = fetch_all_indices()
    except Exception as exc:
        msg = f"Indices stage failed: {exc}"
        idx_errors.append(msg)
        print(f"  [ERR] {msg}")

    print("\n[2/6] Fetching TOPIX chart time series...")
    try:
        topix_item = next((x for x in indices if x.get("id") == "topix"), None)
        topix_chart, tc_errors = fetch_topix_chart(topix_item)
    except Exception as exc:
        msg = f"TOPIX chart stage failed: {exc}"
        tc_errors.append(msg)
        print(f"  [ERR] {msg}")

    print("\n[3/6] Fetching TOPIX Core30 & TOPIX-17 ETFs...")
    try:
        jp_stocks, jp_errors = fetch_jp_stocks()
    except Exception as exc:
        msg = f"JP Core30 stage failed: {exc}"
        jp_errors.append(msg)
        print(f"  [ERR] {msg}")
    try:
        topix17, t17_errors = fetch_topix17()
    except Exception as exc:
        msg = f"TOPIX-17 stage failed: {exc}"
        t17_errors.append(msg)
        print(f"  [ERR] {msg}")

    print("\n[4/6] Fetching watchlist quotes...")
    try:
        watchlist, wl_errors = fetch_watchlist(base_dir)
    except Exception as exc:
        msg = f"Watchlist stage failed: {exc}"
        wl_errors.append(msg)
        print(f"  [ERR] {msg}")

    print("\n[5/6] Fetching RSS news feeds...")
    try:
        news, news_errors = fetch_all_news(now_jst)
    except Exception as exc:
        msg = f"News stage failed: {exc}"
        news_errors.append(msg)
        print(f"  [ERR] {msg}")

    print("\n[6/6] Generating AI news briefing (optional)...")
    try:
        ai_summary, ai_errors = generate_ai_summary(news, indices, now_jst, prev_ai)
    except Exception as exc:
        msg = f"AI summary stage failed: {exc}"
        ai_errors.append(msg)
        print(f"  [WARN] {msg}")
        ai_summary = {
            "status": "error",
            "model": DEFAULT_GEMINI_MODEL,
            "updated_at": "",
            "overview": "",
            "top5": [],
            "message": "AI要約処理でエラーが発生しました。",
        }

    all_errors = idx_errors + tc_errors + jp_errors + t17_errors + wl_errors + news_errors + ai_errors
    elapsed_sec = round(time.time() - t_start, 2)

    payload = {
        "updated_at": now_jst.strftime("%Y-%m-%d %H:%M:%S JST"),
        "updated_at_iso": now_jst.isoformat(timespec="seconds"),
        "generator": "python",
        "indices": indices,
        "topix_chart": topix_chart,
        "jp_stocks": jp_stocks,
        "topix17": topix17,
        "watchlist": watchlist,
        "news": news,
        "aiSummary": ai_summary,
        "meta": {
            "news_count": len(news),
            "index_count": len(indices),
            "jp_stock_count": len(jp_stocks),
            "topix17_count": len(topix17),
            "watchlist_count": len(watchlist),
            "ai_status": ai_summary.get("status", "unknown"),
            "elapsed_sec": elapsed_sec,
            "feed_errors": all_errors,
            "engine": "+".join(mode_parts),
        },
    }

    js_content = (
        "// Auto-generated by update_data.py — do not edit manually\n"
        f"window.MARKET_DATA = {json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)};\n"
    )
    with out_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(js_content)

    cats: Dict[str, int] = {"markets": 0, "economy": 0, "politics": 0}
    for n in news:
        cats[n["category"]] = cats.get(n["category"], 0) + 1

    print(
        f"\nSaved {out_path} ({len(js_content.encode('utf-8'))} bytes) in {elapsed_sec}s\n"
        f"  Indices: {len(indices)} | Core30: {len(jp_stocks)} | TOPIX-17: {len(topix17)} | "
        f"Watchlist: {len(watchlist)} | News: {len(news)} "
        f"(markets={cats['markets']}, economy={cats['economy']}, politics={cats['politics']}) | "
        f"AI: {ai_summary.get('status')} | Errors: {len(all_errors)}"
    )
    if all_errors:
        print("  Error details:")
        for err in all_errors:
            print(f"    - {err}")
    return 0 if (indices or news or jp_stocks) else 1


if __name__ == "__main__":
    sys.exit(main())
