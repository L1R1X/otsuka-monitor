# -*- coding: utf-8 -*-
"""Otsuka troutshop - только оригинал (спун/плаг) - GitHub-friendly: direct + r.jina.ai fallback"""
import http.client, re, time, urllib.parse, urllib.request

HOST = "www.fishing-otsuka.co.jp"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja-JP,ja;q=0.9,en;q=0.8",
}
KEYWORDS = ["オリカラ\u3000スプーン", "オリカラ\u3000プラグ"]

TAG_RE = re.compile(r"<[^>]+>")

# --- direct HTML parsing (works locally, may be blocked on GitHub) ---
PRICE_RE = re.compile(r'<span data-jpy="(\d+)"')
UID_RE = re.compile(r'href="/troutshopjp/ja/index\.php\?uid=([^"]+)"')
NAME_RE = re.compile(r'<a class="product-name"[^>]*>(.*?)</a>', re.S)
SPEC_RE = re.compile(r'<p class="product-spec">(.*?)</p>', re.S)
MAKER_RE = re.compile(r'<small class="maker-name">(.*?)</small>', re.S)
STOCK_RE = re.compile(r'<small class="stock">(.*?)</small>', re.S)

def _fetch_direct(path, max_redirect=2):
    try:
        for _ in range(max_redirect+1):
            conn = http.client.HTTPSConnection(HOST, timeout=20)
            conn.request("GET", path, headers=HEADERS)
            resp = conn.getresponse()
            loc = resp.getheader("Location")
            body = resp.read()
            conn.close()
            if loc:
                if loc.startswith("https://"):
                    from urllib.parse import urlparse
                    p = urlparse(loc)
                    path = p.path + ("?"+p.query if p.query else "")
                    continue
                else:
                    path = loc
                    continue
            return body.decode("utf-8", errors="replace")
    except Exception:
        return ""
    return ""

def _parse_html(html):
    items=[]
    for block in html.split('<article class="product-card"')[1:]:
        m_uid = UID_RE.search(block)
        if not m_uid:
            continue
        uid=m_uid.group(1)
        m_name = NAME_RE.search(block)
        name = re.sub(r"\s+"," ", TAG_RE.sub("", m_name.group(1))).strip() if m_name else ""
        m_spec = SPEC_RE.search(block)
        spec = re.sub(r"\s+"," ", TAG_RE.sub("", m_spec.group(1))).strip() if m_spec else ""
        m_maker = MAKER_RE.search(block)
        maker = re.sub(r"\s+"," ", TAG_RE.sub("", m_maker.group(1))).strip() if m_maker else ""
        m_price = PRICE_RE.search(block)
        price = f"{int(m_price.group(1)):,}".replace(","," ")+" ¥" if m_price else "—"
        m_stock = STOCK_RE.search(block)
        stock_text = m_stock.group(1).strip() if m_stock else ""
        sold = "在庫 0" in stock_text
        title = re.sub(r"\s+"," ", f"{maker} {name} {spec}".strip())
        items.append({"uid":f"ot{uid}","title":title,"name":title,"price":price,"link":f"https://{HOST}/troutshopjp/ja/index.php?uid={uid}","shop":"Otsuka","stock":not sold,"extra":"" if not sold else "распродано","prefiltered":True})
    return items

# --- r.jina.ai fallback (GitHub IP friendly) ---
JINA_JP_RE = re.compile(r'\[([^\]]+)\]\(https://www\.fishing-otsuka\.co\.jp/troutshopjp/ja/index\.php\?uid=([^\)]+)\)')
# maker is text immediately before [ - we capture via preceding chars on same line
JINA_MAKER_RE = re.compile(r'([^\n\[\]]*)\[([^\]]+)\]\(https://www\.fishing-otsuka\.co\.jp/troutshopjp/ja/index\.php\?uid=([^\)]+)\)')

def _fetch_jina(path):
    url = "https://r.jina.ai/https://"+HOST+path
    for attempt in range(3):
        for u in [url, url.replace("https://","http://")]:
            try:
                req = urllib.request.Request(u, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=40) as r:
                    txt=r.read().decode("utf-8", errors="replace")
                    if txt and "オオツカオリカラ" in txt:
                        return txt
            except Exception as e:
                time.sleep(2+attempt*2)
                continue
        time.sleep(2)
    return ""

def _parse_jina(md):
    items=[]
    # each product in markdown appears as: Maker[Name](https://...uid=XXX)
    # plus next lines contain 1.4g spec and **¥605** В stock
    for m in JINA_MAKER_RE.finditer(md):
        maker_raw, name, uid = m.groups()
        maker = maker_raw.strip().split("\n")[-1].strip()
        # maker may be empty or contain image markdown - take last word
        maker = re.sub(r'!\[.*?\]\(.*?\)','',maker).strip()
        maker = TAG_RE.sub("", maker).strip()
        # look ahead 600 chars for price/stock/spec
        tail = md[m.end():m.end()+700]
        # spec is line after link: usually "1.4g オオツカオリカラ / #イワマン"
        spec_m = re.search(r'\n\n([^\n]*オオツカオリカラ[^\n]*)\n', tail)
        spec = spec_m.group(1).strip() if spec_m else ""
        price_m = re.search(r'\*\*¥([\d,]+)\*\*', tail)
        price = f"{int(price_m.group(1).replace(',','')):,}".replace(","," ")+" ¥" if price_m else "—"
        stock_m = re.search(r'在庫\s*(\d+)', tail)
        sold = False
        if stock_m:
            sold = stock_m.group(1)=="0"
        else:
            sold = "売り切れ" in tail
        title = re.sub(r"\s+"," ", f"{maker} {name} {spec}".strip())
        # filter out non-product links like "Troutshop" etc - must have spec with オオツカオリカラ or price
        if not spec and price=="—":
            continue
        if "オオツカオリカラ" not in spec and "オオツカオリカラ" not in title:
            # still keep if price exists - jina may have spec on next line not captured
            if price=="—":
                continue
        items.append({"uid":f"ot{uid}","title":title,"name":title,"price":price,"link":f"https://{HOST}/troutshopjp/ja/index.php?uid={uid}","shop":"Otsuka","stock":not sold,"extra":"" if not sold else "распродано","prefiltered":True})
    # dedup by uid preserving order
    seen={}
    for it in items:
        if it["uid"] not in seen:
            seen[it["uid"]]=it
    return list(seen.values())

def fetch_otsuka():
    all_items={}
    for kw in KEYWORDS:
        kw_enc = urllib.parse.quote(kw)
        for page in range(1, 30):
            path = f"/troutshopjp/ja/index.php?keyword={kw_enc}&m=keyword&size=100"
            if page>1:
                path+=f"&p={page}"
            # try direct first
            html = _fetch_direct(path)
            chunk=[]
            if html and "product-card" in html:
                chunk=_parse_html(html)
            # fallback to jina if direct empty
            if not chunk:
                md = _fetch_jina(path)
                if md:
                    chunk=_parse_jina(md)
            if not chunk:
                break
            fresh=0
            for it in chunk:
                if it["uid"] not in all_items:
                    all_items[it["uid"]]=it
                    fresh+=1
            # stop if no fresh or last page small
            if len(chunk)<100 and f"p={page+1}" not in (html+md if 'md' in locals() else html):
                # also check jina md for pagination indicator - if fresh==0 break
                if fresh==0:
                    break
                # if chunk<100 we assume last page
                if fresh>0 and len(chunk)<100:
                    # check if next page exists in html/md
                    pass
            if len(chunk)<100:
                # but continue only if next page indicator exists - we already fresh logic
                # Use fresh==0 as break
                if fresh==0:
                    break
                # peek next page existence: if "p=2" not in html/md for page1, break
                # For safety break when <100 and page>1
                # Actually for Otsuka spoon there are 180 items -> 2 pages of 100: first 100, second 80
                # So we need to continue once more even if <100? No, second page <100 means last.
                # So break after we processed <100 chunk
                # But we still need to allow second page: first 100 -> len==100 continue, second 80 -> len<100 break after
                if len(chunk)<100:
                    # if we are on page where chunk<100, it's last page for this keyword
                    break
            time.sleep(0.8)
    return list(all_items.values())

SOURCES=[("Otsuka", fetch_otsuka)]

if __name__=="__main__":
    got=fetch_otsuka()
    print(f"Otsuka: {len(got)}")
    for it in got[:5]:
        print(it["title"], "|", it["price"])
