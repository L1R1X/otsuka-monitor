# -*- coding: utf-8 -*-
"""Чистый парсер только для fishing-otsuka.co.jp troutshop - только оригинал Otsuka (спун/плаг)"""
import http.client, re, time, urllib.parse

HOST = "www.fishing-otsuka.co.jp"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja-JP,ja;q=0.9,en;q=0.8",
}

# Otsuka original - две категории
KEYWORDS = ["オリカラ\u3000スプーン", "オリカラ\u3000プラグ"]  # \u3000 = full-width space

TAG_RE = re.compile(r"<[^>]+>")
PRICE_RE = re.compile(r'<span data-jpy="(\d+)"')
UID_RE = re.compile(r'href="/troutshopjp/ja/index\.php\?uid=([^"]+)"')
NAME_RE = re.compile(r'<a class="product-name"[^>]*>(.*?)</a>', re.S)
SPEC_RE = re.compile(r'<p class="product-spec">(.*?)</p>', re.S)
MAKER_RE = re.compile(r'<small class="maker-name">(.*?)</small>', re.S)
STOCK_RE = re.compile(r'<small class="stock">(.*?)</small>', re.S)

def _fetch(path, max_redirect=2):
    for _ in range(max_redirect+1):
        conn = http.client.HTTPSConnection(HOST, timeout=30)
        conn.request("GET", path, headers=HEADERS)
        resp = conn.getresponse()
        loc = resp.getheader("Location")
        body = resp.read()
        conn.close()
        if loc:
            # follow redirect
            if loc.startswith("https://"):
                from urllib.parse import urlparse
                p = urlparse(loc)
                path = p.path + ("?"+p.query if p.query else "")
                continue
            else:
                path = loc
                continue
        return body.decode("utf-8", errors="replace")
    return ""

def _parse_cards(html):
    items = []
    for block in html.split('<article class="product-card"')[1:]:
        m_uid = UID_RE.search(block)
        if not m_uid:
            continue
        uid = m_uid.group(1)
        m_name = NAME_RE.search(block)
        name = re.sub(r"\s+", " ", TAG_RE.sub("", m_name.group(1))).strip() if m_name else ""
        m_spec = SPEC_RE.search(block)
        spec = re.sub(r"\s+", " ", TAG_RE.sub("", m_spec.group(1))).strip() if m_spec else ""
        m_maker = MAKER_RE.search(block)
        maker = re.sub(r"\s+", " ", TAG_RE.sub("", m_maker.group(1))).strip() if m_maker else ""
        m_price = PRICE_RE.search(block)
        price = f"{int(m_price.group(1)):,}".replace(",", " ") + " ¥" if m_price else "—"
        m_stock = STOCK_RE.search(block)
        stock_text = m_stock.group(1).strip() if m_stock else ""
        sold = "在庫 0" in stock_text or "売り切れ" in block
        # full title
        title = f"{maker} {name} {spec}".strip()
        # remove duplicate maker
        title = re.sub(r"\s+", " ", title)
        items.append({
            "uid": f"ot{uid}",
            "title": title,
            "name": title,
            "price": price,
            "link": f"https://{HOST}/troutshopjp/ja/index.php?uid={uid}",
            "shop": "Otsuka",
            "stock": not sold,
            "extra": "" if "在庫" in stock_text and not sold else ("распродано" if sold else ""),
            "prefiltered": True,
        })
    return items

def fetch_otsuka():
    all_items = {}
    for kw in KEYWORDS:
        kw_enc = urllib.parse.quote(kw)
        for page in range(1, 30):
            path = f"/troutshopjp/ja/index.php?keyword={kw_enc}&m=keyword&size=100"
            if page > 1:
                path += f"&p={page}"
            html = _fetch(path)
            if not html or "product-card" not in html:
                break
            chunk = _parse_cards(html)
            if not chunk:
                break
            fresh = 0
            for it in chunk:
                if it["uid"] not in all_items:
                    all_items[it["uid"]] = it
                    fresh += 1
            # pagination check: if last page has <100, break? But we check fresh
            if len(chunk) < 100:
                # still check next page existence via pagination link
                if f"p={page+1}" not in html:
                    break
                if fresh == 0:
                    break
            time.sleep(0.7)
    return list(all_items.values())

SOURCES = [("Otsuka", fetch_otsuka)]

if __name__ == "__main__":
    got = fetch_otsuka()
    print(f"Otsuka: {len(got)} товаров")
    for it in got[:5]:
        print(it["title"], "|", it["price"], "|", it["link"])
