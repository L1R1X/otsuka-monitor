# -*- coding: utf-8 -*-
"""Чистый парсер только для fishing-otsuka.co.jp (без доп. магазинов)"""
import re, time, urllib.request, urllib.parse, json, html

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*", "Accept-Language": "ja,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")

OTSUKA_SEARCH = "https://www.fishing-otsuka.co.jp/troutshopjp/ja/index.php"

# Otsuka troutshop: ключевые слова для поиска оригиналок
KEYWORDS = ["オリカラ スプーン", "オリカラ プラグ"]

def fetch_otsuka(keyword="オリカラ スプーン"):
    items = {}
    for kw in KEYWORDS:
        qs = urllib.parse.urlencode({"q": kw, "sort": "n"})
        url = f"{OTSUKA_SEARCH}?{qs}"
        html_text = _get(url)
        # карточки: <a href="?uid=...">NAME</a> + цена
        for m in re.finditer(r'<a href="[^"]*uid=(\d+)[^"]*">([^<]+)</a>.*?([0-9,]+)\s*円', html_text, re.S):
            uid, name, price = m.groups()
            price = int(price.replace(",", ""))
            items[uid] = {"uid": f"ot{uid}", "name": html.unescape(name).strip(), "price": price, "link": f"https://www.fishing-otsuka.co.jp/troutshopjp/ja/index.php?uid={uid}", "shop": "Otsuka", "stock": True}
        time.sleep(1)
    return list(items.values())

SOURCES = [("Otsuka", fetch_otsuka)]
