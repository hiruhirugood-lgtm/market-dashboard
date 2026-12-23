#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Market Dashboard Data Updater
Fetches major market indices and financial/economic/political RSS news feeds
and writes `market_data.js` as `window.MARKET_DATA = {...};` (UTF-8, no CORS).

Uses `yfinance` and `feedparser` if installed; otherwise seamlessly falls back
to Python standard library (`urllib.request` + `xml.etree.ElementTree`).
"""

from __future__ import annotations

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
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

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
MAX_SPARKLINE_POINTS = 28
MAX_ITEMS_PER_FEED = 18
MAX_TOTAL_NEWS = 150

INDICES_CONFIG: list[dict[str, Any]] = [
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
        "id": "dow",
        "name": "NYダウ",
        "short_name": "NYダウ",
        "symbol": "^DJI",
        "tv_symbol": "FOREXCOM:DJI",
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

JP_STOCKS_CONFIG: list[dict[str, Any]] = [
    {"code": "7203", "symbol": "7203.T", "name": "トヨタ自動車", "short": "トヨタ", "sector": "自動車・重工", "weight": 3.4},
    {"code": "7011", "symbol": "7011.T", "name": "三菱重工業", "short": "三菱重工", "sector": "自動車・重工", "weight": 1.6},
    {"code": "6758", "symbol": "6758.T", "name": "ソニーG", "short": "ソニーG", "sector": "電機・半導体", "weight": 2.4},
    {"code": "8035", "symbol": "8035.T", "name": "東京エレクトロン", "short": "東エレク", "sector": "電機・半導体", "weight": 2.1},
    {"code": "6857", "symbol": "6857.T", "name": "アドバンテスト", "short": "アドバン", "sector": "電機・半導体", "weight": 1.8},
    {"code": "6920", "symbol": "6920.T", "name": "レーザーテック", "short": "レーザー", "sector": "電機・半導体", "weight": 1.2},
    {"code": "6146", "symbol": "6146.T", "name": "ディスコ", "short": "ディスコ", "sector": "電機・半導体", "weight": 1.2},
    {"code": "6501", "symbol": "6501.T", "name": "日立製作所", "short": "日立", "sector": "電機・半導体", "weight": 2.0},
    {"code": "6861", "symbol": "6861.T", "name": "キーエンス", "short": "キーエンス", "sector": "電機・半導体", "weight": 1.9},
    {"code": "8306", "symbol": "8306.T", "name": "三菱UFJ", "short": "三菱UFJ", "sector": "金融", "weight": 2.5},
    {"code": "8316", "symbol": "8316.T", "name": "三井住友FG", "short": "三井住友", "sector": "金融", "weight": 1.8},
    {"code": "9984", "symbol": "9984.T", "name": "ソフトバンクG", "short": "SBG", "sector": "情報・通信", "weight": 2.0},
    {"code": "9432", "symbol": "9432.T", "name": "NTT", "short": "NTT", "sector": "情報・通信", "weight": 1.7},
    {"code": "6098", "symbol": "6098.T", "name": "リクルートHD", "short": "リクルート", "sector": "情報・通信", "weight": 1.8},
    {"code": "7974", "symbol": "7974.T", "name": "任天堂", "short": "任天堂", "sector": "情報・通信", "weight": 1.6},
    {"code": "8058", "symbol": "8058.T", "name": "三菱商事", "short": "三菱商事", "sector": "商社・小売", "weight": 1.7},
    {"code": "8001", "symbol": "8001.T", "name": "伊藤忠商事", "short": "伊藤忠", "sector": "商社・小売", "weight": 1.5},
    {"code": "9983", "symbol": "9983.T", "name": "ファーストリテイリング", "short": "ファストリ", "sector": "商社・小売", "weight": 2.1},
    {"code": "4519", "symbol": "4519.T", "name": "中外製薬", "short": "中外製薬", "sector": "医薬・素材", "weight": 1.4},
    {"code": "4063", "symbol": "4063.T", "name": "信越化学", "short": "信越化学", "sector": "医薬・素材", "weight": 1.6},
]

FEEDS_CONFIG: list[dict[str, Any]] = [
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
    last_exc: Exception | None = None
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
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(1.0)
    assert last_exc is not None
    raise last_exc


def safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def downsample(values: list[float], max_points: int = MAX_SPARKLINE_POINTS, decimals: int = 2) -> list[float]:
    clean: list[float] = []
    for v in values:
        sf = safe_float(v)
        if sf is not None:
            clean.append(round(sf, decimals))
    if len(clean) <= max_points:
        return clean
    step = (len(clean) - 1) / float(max_points - 1)
    return [clean[round(i * step)] for i in range(max_points)]


def clean_text(raw: str | None) -> str:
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
            for k in ("ロイター", "Reuters", "Yahoo!", "ファイナンス", "日本経済新聞", "日経", "ブルームバーグ", "Bloomberg", "みんかぶ", "株探", "NHK", "共同通信", "時事", "東洋経済", "ダイヤモンド", "CNN", "BBC")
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


def parse_datetime_to_jst(raw: str | None) -> dt.datetime | None:
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None
    # Try RFC 2822
    try:
        parsed = email.utils.parsedate_to_datetime(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(JST)
    except Exception:
        pass
    # Try ISO 8601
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


def fetch_index_via_chart_api(cfg: dict[str, Any]) -> dict[str, Any]:
    sym = cfg["symbol"]
    enc = urllib.parse.quote(sym, safe="")
    decimals = int(cfg["decimals"])

    url_1d = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?range=1d&interval=5m"
    data_1d = json.loads(http_get_bytes(url_1d).decode("utf-8", errors="replace"))
    res_1d = data_1d["chart"]["result"][0]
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

    # Fallback to 5d daily if intraday points are sparse/empty (e.g. ^TNX)
    if len(spark_vals) < 3 or prev_close is None or price is None:
        url_5d = f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?range=5d&interval=1d"
        data_5d = json.loads(http_get_bytes(url_5d).decode("utf-8", errors="replace"))
        res_5d = data_5d["chart"]["result"][0]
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
            # Prefer last close strictly before latest price if matching last day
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
        market_time = dt.datetime.fromtimestamp(mkt_ts, tz=JST).strftime("%m/%d %H:%M")

    return {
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


def fetch_index_via_yfinance(cfg: dict[str, Any]) -> dict[str, Any]:
    sym = cfg["symbol"]
    decimals = int(cfg["decimals"])
    ticker = yf.Ticker(sym)
    fi = ticker.fast_info
    price = safe_float(fi.get("last_price"))
    prev_close = safe_float(fi.get("previous_close"))
    hist = ticker.history(period="1d", interval="5m")
    spark_vals: list[float] = []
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
    return {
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


def fetch_all_indices() -> tuple[list[dict[str, Any]], list[str]]:
    indices: list[dict[str, Any]] = []
    errors: list[str] = []
    for cfg in INDICES_CONFIG:
        item = None
        try:
            if yf is not None:
                try:
                    item = fetch_index_via_yfinance(cfg)
                except Exception:
                    item = fetch_index_via_chart_api(cfg)
            else:
                item = fetch_index_via_chart_api(cfg)
        except Exception as exc:
            errors.append(f"Index {cfg['symbol']}: {exc}")
        if item is not None:
            indices.append(item)
            sign = "+" if item["change"] >= 0 else ""
            print(
                f"  [OK] {item['name']} ({item['symbol']}): "
                f"{item['price']} ({sign}{item['change_pct']}%)"
            )
        else:
            print(f"  [ERR] {cfg['name']} ({cfg['symbol']})")
    return indices, errors


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()


def parse_feed_stdlib(raw_bytes: bytes) -> list[dict[str, str]]:
    text = raw_bytes.decode("utf-8", errors="replace").lstrip("\ufeff")
    root = ET.fromstring(text)
    entries: list[dict[str, str]] = []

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


def parse_feed(raw_bytes: bytes) -> list[dict[str, str]]:
    if feedparser is not None:
        parsed = feedparser.parse(raw_bytes)
        out: list[dict[str, str]] = []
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


def fetch_all_news(now_jst: dt.datetime) -> tuple[list[dict[str, Any]], list[str]]:
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_titles: set[str] = set()
    seen_links: set[str] = set()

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
                # Remove duplicated Google News HTML link echoes
                if summary == title or (fcfg.get("strip_google_suffix") and len(summary) > 0 and title in summary and len(summary) < len(title) + 40):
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


def fetch_jp_stocks() -> tuple[list[dict[str, Any]], list[str]]:
    stocks: list[dict[str, Any]] = []
    errors: list[str] = []
    for cfg in JP_STOCKS_CONFIG:
        sym = cfg["symbol"]
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym, safe='')}?range=1d&interval=1d"
            data = json.loads(http_get_bytes(url).decode("utf-8", errors="replace"))
            meta = data["chart"]["result"][0].get("meta", {})
            price_f = safe_float(meta.get("regularMarketPrice"))
            prev_f = safe_float(meta.get("previousClose"))
            if prev_f is None:
                prev_f = safe_float(meta.get("chartPreviousClose"))
            if price_f is None:
                raise ValueError("missing or non-finite price")
            prev_f = prev_f if prev_f is not None else price_f
            chg = price_f - prev_f
            pct = (chg / prev_f * 100.0) if prev_f else 0.0
            stocks.append(
                {
                    "code": cfg["code"],
                    "symbol": sym,
                    "name": cfg["name"],
                    "short": cfg["short"],
                    "sector": cfg["sector"],
                    "weight": cfg["weight"],
                    "price": round(price_f, 1),
                    "prev_close": round(prev_f, 1),
                    "change": round(chg, 1),
                    "change_pct": round(pct, 2),
                    "url": f"https://finance.yahoo.co.jp/quote/{sym}",
                }
            )
        except Exception as exc:
            errors.append(f"JP Stock {sym}: {exc}")
    print(f"  [OK] JP Heatmap Stocks: {len(stocks)}/{len(JP_STOCKS_CONFIG)}")
    return stocks, errors


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    now_jst = dt.datetime.now(JST)
    mode_parts = ["python"]
    if yf is not None:
        mode_parts.append("yfinance")
    if feedparser is not None:
        mode_parts.append("feedparser")
    print(f"=== Market Data Update ({now_jst.strftime('%Y-%m-%d %H:%M:%S JST')}) ===")
    print(f"Libs: yfinance={'YES' if yf else 'NO (urllib fallback)'}, feedparser={'YES' if feedparser else 'NO (xml fallback)'}")

    indices: list[dict[str, Any]] = []
    idx_errors: list[str] = []
    jp_stocks: list[dict[str, Any]] = []
    jp_errors: list[str] = []
    news: list[dict[str, Any]] = []
    news_errors: list[str] = []

    print("\n[1/3] Fetching market indices...")
    try:
        indices, idx_errors = fetch_all_indices()
    except Exception as exc:
        msg = f"Indices stage failed: {exc}"
        idx_errors.append(msg)
        print(f"  [ERR] {msg}")

    print("\n[2/3] Fetching JP blue-chip stocks for heatmap...")
    try:
        jp_stocks, jp_errors = fetch_jp_stocks()
    except Exception as exc:
        msg = f"JP Stocks stage failed: {exc}"
        jp_errors.append(msg)
        print(f"  [ERR] {msg}")

    print("\n[3/3] Fetching RSS news feeds...")
    try:
        news, news_errors = fetch_all_news(now_jst)
    except Exception as exc:
        msg = f"News stage failed: {exc}"
        news_errors.append(msg)
        print(f"  [ERR] {msg}")

    all_errors = idx_errors + jp_errors + news_errors
    payload = {
        "updated_at": now_jst.strftime("%Y-%m-%d %H:%M:%S JST"),
        "updated_at_iso": now_jst.isoformat(timespec="seconds"),
        "generator": "python",
        "indices": indices,
        "jp_stocks": jp_stocks,
        "news": news,
        "meta": {
            "news_count": len(news),
            "index_count": len(indices),
            "jp_stock_count": len(jp_stocks),
            "feed_errors": all_errors,
            "engine": "+".join(mode_parts),
        },
    }

    out_path = Path(__file__).resolve().parent / "market_data.js"
    js_content = (
        "// Auto-generated by update_data.py — do not edit manually\n"
        f"window.MARKET_DATA = {json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)};\n"
    )
    out_path.write_text(js_content, encoding="utf-8", newline="\n")

    cats: dict[str, int] = {"markets": 0, "economy": 0, "politics": 0}
    for n in news:
        cats[n["category"]] = cats.get(n["category"], 0) + 1

    print(
        f"\nSaved {out_path} ({len(js_content.encode('utf-8'))} bytes)\n"
        f"  Indices: {len(indices)} | JP Stocks: {len(jp_stocks)} | News: {len(news)} "
        f"(markets={cats['markets']}, economy={cats['economy']}, politics={cats['politics']}) | "
        f"Errors: {len(all_errors)}"
    )
    if all_errors:
        print("  Error details:")
        for err in all_errors:
            print(f"    - {err}")
    return 0 if (indices or news or jp_stocks) else 1


if __name__ == "__main__":
    sys.exit(main())
