# -*- coding: utf-8 -*-
"""
Парсеры дополнительных магазинов:
  t-route.net       — Shopify, отдаёт products.json
  ority.shop-pro.jp — Colorme, обычный HTML (EUC-JP)
"""
import json
import re
import time
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def _get(url, timeout=40):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "*/*",
        "Accept-Language": "ja,en;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- t-route
TROUTE_NAME = "t-Route"
TROUTE_URL = "https://t-route.net"


def _get_json(url, tries=3):
    """JSON по адресу. Если сайт не пускает напрямую (сервера GitHub
    иногда блокируются), пробуем через читающее зеркало r.jina.ai."""
    last = None
    for attempt in range(tries):
        try:
            return json.loads(_get(url).decode("utf-8"))
        except Exception as e:
            last = e
            time.sleep(2 + attempt * 3)
    # прямой путь не сработал - идём через зеркало
    try:
        req = urllib.request.Request("https://r.jina.ai/" + url,
                                     headers={"Accept": "text/plain"})
        with urllib.request.urlopen(req, timeout=90) as r:
            text = r.read().decode("utf-8", "replace")
        i = text.find('{"products"')
        if i >= 0:
            return json.loads(text[i:])
    except Exception:
        pass
    raise last


def fetch_shopify(base_url, shop_name, prefix, max_pages=14):
    """Товары любого магазина на Shopify (у всех одинаковый products.json)."""
    items = []
    for page in range(1, max_pages + 1):
        url = f"{base_url}/products.json?limit=250&page={page}"
        data = _get_json(url)
        chunk = data.get("products", [])
        if not chunk:
            break
        for p in chunk:
            variants = p.get("variants") or [{}]
            price = variants[0].get("price") or "?"
            available = any(v.get("available") for v in variants)
            items.append({
                "uid": f"{prefix}{p['id']}",
                "title": p.get("title", "").strip(),
                "price": f"{int(float(price)):,}".replace(",", " ") + " ¥"
                         if price != "?" else "?",
                "link": f"{base_url}/products/{p['handle']}",
                "shop": shop_name,
                "extra": "" if available else "нет в наличии",
            })
        if len(chunk) < 250:
            break
    return items


def fetch_troute():
    return fetch_shopify(TROUTE_URL, TROUTE_NAME, "tr")


# ---------------------------------------------------------------- Velvet Arts
VELVET_NAME = "Velvet Arts"
VELVET_URL = "https://velvetarts.co.jp"


def fetch_velvet():
    return fetch_shopify(VELVET_URL, VELVET_NAME, "vl")


# ---------------------------------------------------------------- Zarky
ZARKY_NAME = "Zarky"
ZARKY_URL = "https://fishingshop-zarky.com"


def fetch_zarky():
    return fetch_shopify(ZARKY_URL, ZARKY_NAME, "zk")


# ---------------------------------------------------------------- ority
ORITY_NAME = "Ority"
ORITY_URL = "https://ority.shop-pro.jp"
ORITY_SEARCH = ORITY_URL + "/?mode=srh&sort=n&keyword="

# у распроданных вместо class="price" стоит class="soldout",
# а у части карточек блока с ценой нет вовсе — он необязателен
_LI_RE = re.compile(
    r'<li>\s*<a href="\?pid=(\d+)">(.*?)</a>\s*'
    r'(?:<span class="(price|soldout)">([^<]*)</span>)?',
    re.S)
_TAG_RE = re.compile(r"<[^>]+>")


def _ority_page(page):
    """Одна страница выдачи: список товаров."""
    url = ORITY_SEARCH if page == 1 else f"{ORITY_SEARCH}&page={page}"
    html = _get(url).decode("euc_jp", "replace")

    # товары лежат в блоке <div class="product"> ... </div>,
    # внутри которого много рядов <ul class="product"> по 4 карточки
    start = html.find('<div class="product">')
    if start == -1:
        return []
    end = html.find('<div id="footer"', start)
    if end == -1:
        end = len(html)
    block = html[start:end]

    items = []
    seen_pid = set()
    for pid, inner, kind, price in _LI_RE.findall(block):
        if pid in seen_pid:          # карточка повторилась в блоке
            continue
        seen_pid.add(pid)
        title = _TAG_RE.sub("", inner)
        title = re.sub(r"\s+", " ", title).strip()
        if not title:
            continue
        sold = (kind == "soldout")
        items.append({
            "uid": f"or{pid}",
            "title": title,
            "price": ("—" if sold or not price
                      else price.strip().replace("円", " ¥")),
            "link": f"{ORITY_URL}/?pid={pid}",
            "shop": ORITY_NAME,
            "extra": "распродано" if sold else "",
        })
    return items


def fetch_ority(max_pages=60):
    """Все товары магазина ority.shop-pro.jp (Colorme, EUC-JP).

    На странице 24 карточки, но часть из них — повтор блока
    «рекомендуем», поэтому новых обычно 12. Пустая страница
    (совсем без карточек) означает конец списка.
    """
    items = []
    seen = set()
    empty_in_row = 0
    for page in range(1, max_pages + 1):
        chunk = _ority_page(page)
        if not chunk:                    # страницы кончились
            break
        fresh = [c for c in chunk if c["uid"] not in seen]
        if fresh:
            empty_in_row = 0
            seen.update(c["uid"] for c in fresh)
            items.extend(fresh)
        else:
            empty_in_row += 1
            if empty_in_row >= 3:        # три страницы подряд без новинок
                break
    return items


# ---------------------------------------------------------------- JH
# Движок Colorme, но вёрстка другая: карточки в <li class="productlist_list">.
# Магазин огромный (10000+ товаров, по 60 на страницу), поэтому берём
# только несколько первых страниц с сортировкой по новизне - новинки
# всегда там. Полный каталог качать каждые 5 минут смысла нет.
JH_NAME = "JH"
JH_URL = "https://fishing-shop-jh.com"

_JH_LI_RE = re.compile(
    r'<li[^>]*productlist_list[^>]*>(.*?)</li>', re.S)
_JH_PID_RE = re.compile(r'\?pid=(\d+)')
# у новинок внутри item_name стоит значок NEW (<img ...>),
# поэтому берём всё до закрывающего </span>, а теги вырезаем потом
_JH_NAME_RE = re.compile(r'class="item_name[^"]*">(.*?)</span>', re.S)
_JH_PRICE_RE = re.compile(r'class="item_price[^"]*">(.*?)</span>', re.S)
_JH_SOLD_RE = re.compile(r'(SOLD\s*OUT|売り切れ|完売)', re.I)


# Два раздела каталога, которые отслеживаем. Сортировка sort=n -
# сначала новые, поэтому новинки всегда на первых страницах и качать
# весь раздел (а это 3000-3600 товаров) не нужно.
JH_CATES = [
    ("cate&cbid=2032714&csid=0", "トラウト エリアルアー", "🎣 приманка"),
    ("cate&cbid=2032716&csid=0", "トラウト エリアスプーン", "🥄 блесна"),
]
JH_PAGES = 5          # 60 товаров на страницу -> по 300 свежайших


def _jh_cards(html, tag):
    """Разбор карточек productlist_list со страницы JH."""
    items = []
    for block in _JH_LI_RE.findall(html):
        m = _JH_PID_RE.search(block)
        if not m:
            continue
        pid = m.group(1)
        nm = _JH_NAME_RE.search(block)
        title = _TAG_RE.sub("", nm.group(1)) if nm else ""
        title = re.sub(r"\s+", " ", title).strip()
        if not title:
            continue
        pm = _JH_PRICE_RE.search(block)
        price = re.sub(r"\s+", " ", _TAG_RE.sub("", pm.group(1))).strip() \
            if pm else ""
        sold = bool(_JH_SOLD_RE.search(block))
        items.append({
            "uid": f"jh{pid}",
            "title": title,
            "price": price.replace("円", " ¥") if price else "—",
            "link": f"{JH_URL}/?pid={pid}",
            "shop": JH_NAME,
            "extra": "распродано" if sold else "",
            # раздел каталога сам по себе гарантирует, что это снасть,
            # поэтому словарный фильтр не применяем
            "prefiltered": True,
            "tag": tag,
        })
    return items


def fetch_jh(max_pages=JH_PAGES):
    """JH - свежие позиции из разделов эриа-приманок и эриа-блёсен.

    Раздел «城峰 オリジナルカラー» магазин завёл, но так и не заполнил:
    там лежат подсачек и кепка, а все 26 подразделов по брендам пустые.
    Сами оригиналки разложены по этим двум разделам, поэтому следим
    за ними.
    """
    items, seen = [], set()
    for path, _name, tag in JH_CATES:
        for page in range(1, max_pages + 1):
            url = f"{JH_URL}/?mode={path}&sort=n"
            if page > 1:
                url += f"&page={page}"
            raw = _get(url)
            # euc_jisx0213 - расширенный EUC-JP: понимает символы
            # вроде Ⅱ, Ⅸ, на которых обычный euc_jp даёт кракозябры
            try:
                html = raw.decode("euc_jisx0213")
            except (UnicodeDecodeError, LookupError):
                html = raw.decode("euc_jp", "replace")
            chunk = _jh_cards(html, tag)
            if not chunk:
                break
            fresh = [c for c in chunk if c["uid"] not in seen]
            if not fresh:
                break
            seen.update(c["uid"] for c in fresh)
            items.extend(fresh)
    return items


# fetch_jh_info - парсит главную fishing-shop-jh.com блок ИНФОРМАЦИЯ

JH_INFO_URL = "https://fishing-shop-jh.com/"
_JH_INFO_BLOCK_RE = re.compile(r'<div class="info">.*?<dl class="info_detail[^"]*">(.*?)</dl>', re.S)

def fetch_jh_info():
    """JH Info - лента INFORMATION с главной fishing-shop-jh.com (予約/販売/再入荷/新入荷)"""
    raw = _get(JH_INFO_URL)
    try:
        html = raw.decode("euc_jp", errors="replace")
    except:
        html = raw.decode("utf-8", errors="replace")
    m = _JH_INFO_BLOCK_RE.search(html)
    block = m.group(1) if m else html
    items = []
    # каждая запись - <a href="..."> ... 【TITLE】 ... </a>
    for href, inner in re.findall(r'<a href="([^"]+)">(.*?)</a>', block, re.S):
        text = re.sub(r"<[^>]+>", "", inner)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        # текст вида: "予約 【ベルベットアーツ Daisy 0.7g】" или "販売 【ラッキー...】"
        # отделяем статус
        status = ""
        title = text
        for s in ["予約", "販売", "再入荷", "新入荷", "再販", "入荷"]:
            if text.startswith(s):
                status = s
                title = text[len(s):].strip()
                break
        if title.startswith("【") and title.endswith("】"):
            title = title[1:-1].strip()
        if not title:
            continue
        import hashlib
        uid_hash = hashlib.md5(f"{status}|{title}|{href}".encode()).hexdigest()[:12]
        if href.startswith("?"):
            href = JH_URL + "/" + href
        elif href.startswith("/"):
            href = JH_URL + href
        elif href.startswith("http://"):
            href = href.replace("http://", "https://")
        tag_map = {
            "予約": "📦 предзаказ",
            "販売": "🔥 распродажа",
            "再入荷": "📥 пополнение",
            "新入荷": "🆕 новинка",
            "再販": "🔁 перевыпуск",
            "入荷": "📥 поступление",
        }
        items.append({
            "uid": f"jhinfo{uid_hash}",
            "title": f"{status} {title}" if status else title,
            "price": "—",
            "link": href,
            "shop": "JH",
            "extra": "",
            "prefiltered": True,
            "tag": tag_map.get(status, ""),
        })
    return items[:50]


# ------------------------------------------------- Area Island / Pro Shop Tomo
# Оба магазина на Colorme, вёрстка с <div class="product_item">.
# Нас интересуют ТОЛЬКО оригинальные (эксклюзивные) расцветки,
# поэтому не качаем каталог целиком, а спрашиваем поиск магазина
# по нескольким словам и объединяем результаты.

ORIG_KEYWORDS = ["オリカラ", "オリジナルカラー", "限定カラー", "別注"]

_PI_NAME_RE = re.compile(
    r'<div class="name"><a href="\?pid=(\d+)">(.*?)</a></div>', re.S)
_PI_PRICE_RE = re.compile(r'<div class="price">(.*?)(?:</div>|$)', re.S)
_PI_SOLD_RE = re.compile(r'(SOLD\s*OUT|売り切れ|完売|在庫切れ)', re.I)


def _colorme_orig_page(base, keyword, page, prefix, shop_name):
    """Одна страница поиска магазина на Colorme (вёрстка product_item)."""
    kw = urllib.parse.quote(keyword.encode("euc_jp"))
    url = f"{base}/?mode=srh&sort=n&keyword={kw}"
    if page > 1:
        url += f"&page={page}"
    raw = _get(url)
    try:
        html = raw.decode("euc_jisx0213")
    except (UnicodeDecodeError, LookupError):
        html = raw.decode("euc_jp", "replace")

    # каждая карточка - отдельный блок <div class="product_item">
    items = []
    for block in html.split('<div class="product_item"')[1:]:
        nm = _PI_NAME_RE.search(block)
        if not nm:
            continue
        pid, name_html = nm.group(1), nm.group(2)
        title = re.sub(r"\s+", " ", _TAG_RE.sub("", name_html)).strip()
        if not title:
            continue
        tail = block[nm.end():]
        pm = _PI_PRICE_RE.search(tail)
        price = re.sub(r"\s+", " ", _TAG_RE.sub("", pm.group(1))).strip() \
            if pm else ""
        sold = bool(_PI_SOLD_RE.search(tail))
        items.append({
            "uid": f"{prefix}{pid}",
            "title": title,
            # цену показываем и у распроданных: оригиналки часто
            # возвращаются в продажу, полезно видеть сколько стоило
            "price": price.replace("円", " ¥") if price else "—",
            "link": f"{base}/?pid={pid}",
            "shop": shop_name,
            "extra": "распродано" if sold else "",
            # магазин отобран своим поиском оригиналок:
            # общему фильтру тут доверять нельзя
            "prefiltered": True,
        })
    return items


def _fetch_colorme_orig(base, shop_name, prefix, max_pages=4,
                        page_fn=None):
    """Только оригинальные расцветки: поиск по нескольким словам.

    page_fn - разборщик одной страницы. У магазинов на Colorme темы
    разные, поэтому вёрстку подставляем снаружи.
    """
    page_fn = page_fn or _colorme_orig_page
    items = []
    seen = set()
    for kw in ORIG_KEYWORDS:
        for page in range(1, max_pages + 1):
            chunk = page_fn(base, kw, page, prefix, shop_name)
            if not chunk:
                break
            fresh = [c for c in chunk if c["uid"] not in seen]
            if not fresh:
                break
            seen.update(c["uid"] for c in fresh)
            items.extend(fresh)
    return items


# --- Kitiya: своя тема оформления, вёрстка c-item-list -------------
_KI_TTL_RE = re.compile(
    r'<div class="c-item-list__ttl">.*?<a href="\?pid=(\d+)">(.*?)</a>',
    re.S)
_KI_PRICE_RE = re.compile(
    r'<div class="c-item-list__price([^"]*)">(.*?)</div>', re.S)


def _kitiya_page(base, keyword, page, prefix, shop_name):
    """Одна страница поиска Kitiya (вёрстка c-item-list__item)."""
    kw = urllib.parse.quote(keyword.encode("euc_jp"))
    url = f"{base}/?mode=srh&sort=n&keyword={kw}"
    if page > 1:
        url += f"&page={page}"
    raw = _get(url)
    try:
        html = raw.decode("euc_jisx0213")
    except (UnicodeDecodeError, LookupError):
        html = raw.decode("euc_jp", "replace")

    return _kitiya_cards(html, base, prefix, shop_name)


def _kitiya_cards(html, base, prefix, shop_name, prefiltered=True,
                  tag=""):
    """Разбор карточек c-item-list из любого куска страницы Kitiya."""
    items = []
    for block in html.split('<li class="c-item-list__item">')[1:]:
        nm = _KI_TTL_RE.search(block)
        if not nm:
            continue
        pid, name_html = nm.group(1), nm.group(2)
        # внутри названия сидит плашка <div class='mark1'>新入荷</div> -
        # теги режем, иначе новинки потеряются
        title = re.sub(r"\s+", " ", _TAG_RE.sub("", name_html)).strip()
        # плашка приклеивается к имени вплотную: «新入荷【吉やオリカラ…»
        title = re.sub(r"^(新色入荷|新入荷|再入荷|予約|SALE|NEW|■)\s*",
                       "", title).strip()
        if not title:
            continue
        pm = _KI_PRICE_RE.search(block)
        # у распроданных вместо цены стоит 売り切れ и класс is-soldout
        sold = bool(pm and "is-soldout" in pm.group(1))
        price = re.sub(r"\s+", " ", _TAG_RE.sub("", pm.group(2))).strip() \
            if pm else ""
        if sold:
            price = ""
        items.append({
            "uid": f"{prefix}{pid}",
            "title": title,
            "price": price.replace("円", " ¥") if price else "—",
            "link": f"{base}/?pid={pid}",
            "shop": shop_name,
            "extra": "распродано" if sold else "",
            "prefiltered": prefiltered,
            "tag": tag,
        })
    return items


KITIYA_NAME = "Kitiya"
KITIYA_URL = "https://www.kitiya.jp"


# Рекомендованные товары лежат прямо на главной: два блока
# <h3 class="ktya-sub">PICK UP ピックアップ商品</h3>, по 12 позиций
# (форель и бас). Отдельной страницы у них нет.
_KI_PICKUP_RE = re.compile(
    r'<h3[^>]*class="ktya-sub"[^>]*>.*?ピックアップ商品.*?</h3>'
    r'\s*(<ul class="c-item-list">.*?</ul>)', re.S)


def fetch_kitiya():
    """Kitiya - рекомендованные магазином товары (PICK UP)."""
    raw = _get(KITIYA_URL + "/")
    try:
        html = raw.decode("euc_jisx0213")
    except (UnicodeDecodeError, LookupError):
        html = raw.decode("euc_jp", "replace")

    items, seen = [], set()
    for block in _KI_PICKUP_RE.findall(html):
        # PICK UP - подборка магазина, а не отбор по оригинальности.
        # Словарь тут мимо: басовые приманки он не знает, зато
        # удилище с 【...】 в названии принимает за расцветку.
        # Поэтому показываем всё, кроме снаряжения, своей меткой.
        for c in _kitiya_cards(block, KITIYA_URL, "ki", KITIYA_NAME,
                               tag="⭐ рекомендует магазин"):
            if c["uid"] in seen:
                continue
            seen.add(c["uid"])
            items.append(c)
    return items


AREA_ISLAND_NAME = "Area Island"
AREA_ISLAND_URL = "https://www.area-island.com"


def fetch_area_island():
    return _fetch_colorme_orig(AREA_ISLAND_URL, AREA_ISLAND_NAME, "ai")


TOMO_NAME = "Pro Shop Tomo"
TOMO_URL = "https://www.proshoptomo.com"


def fetch_tomo():
    return _fetch_colorme_orig(TOMO_URL, TOMO_NAME, "pt", max_pages=6)


# ---------------------------------------------------------------- Wild-1
# Магазин на движке EC-Orange: товары отдаёт не HTML, а внутренний API.
# Нужны кука сессии и заголовок X-XSRF-TOKEN, иначе ответ 400.
WILD1_NAME = "Wild-1"
WILD1_URL = "https://webshop.wild1.co.jp"
WILD1_PAGE = WILD1_URL + "/websitevue/onlinestore/search"
WILD1_API = WILD1_URL + "/websiteapi/product/list"

_WILD1_SEARCH = {
    "product_name": "",
    "product_category_id": "",
    "brand_id": "",
    "feature_id": "",
    "tag_name": "",
    "product_sku_price_selling_list_from": "",
    "product_sku_price_selling_list_to": "",
    "variation_size_ids": [],
    "variation_color_ids": [],
    "sale_only": False,
    "stock_only": False,
    "sort_parts": "1",
}


def fetch_wild1(page_row=500, max_pages=12):
    """Товары Wild-1 через внутренний API магазина."""
    import http.cookiejar
    import urllib.parse

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar))

    # 1) заходим на страницу поиска - сервер выдаёт куки и XSRF-токен
    req = urllib.request.Request(WILD1_PAGE, headers={"User-Agent": UA})
    opener.open(req, timeout=60).read()

    token = ""
    for c in jar:
        if c.name == "XSRF-TOKEN":
            token = urllib.parse.unquote(c.value)
            break
    if not token:
        raise RuntimeError("Wild-1: не выдан XSRF-токен")

    # 2) постранично забираем каталог
    items = []
    seen = set()
    for page in range(max_pages):
        body = json.dumps({
            "search": _WILD1_SEARCH,
            "request": {},
            "page": page,
            "page_row": page_row,
        }).encode("utf-8")
        req = urllib.request.Request(WILD1_API, data=body, headers={
            "User-Agent": UA,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-XSRF-TOKEN": token,
            "Referer": WILD1_PAGE,
        })
        data = json.loads(opener.open(req, timeout=90).read().decode("utf-8"))
        if not data.get("success"):
            raise RuntimeError("Wild-1: запрос каталога не выполнен")
        chunk = (data.get("result") or {}).get("data") or []
        if not chunk:
            break
        for p in chunk:
            pid = p.get("product_id")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            lo = p.get("product_sku_price_selling_min_taxed")
            hi = p.get("product_sku_price_selling_max_taxed")
            def _yen(v):
                return f"{int(float(v)):,}".replace(",", " ") + " ¥"
            try:
                price_text = _yen(lo)
                if hi and float(hi) != float(lo):
                    price_text += "–" + _yen(hi)
            except (TypeError, ValueError):
                price_text = "—"
            brand = (p.get("brand_name") or "").strip()
            name = (p.get("product_name") or "").strip()
            items.append({
                "uid": f"w1{pid}",
                "title": (brand + " " + name).strip() if brand else name,
                "price": price_text,
                "link": f"{WILD1_URL}/websitevue/onlinestore/product/{pid}",
                "shop": WILD1_NAME,
                "extra": "",
            })
        if len(chunk) < page_row:
            break
    return items


# ---------------------------------------------------------------- общий вход
# --- Kitiya Limited: лимитки по ключевым словам ---
LIMITED_KEYWORDS = ["1091", "限定", "オリカラ", "HERO'S"]

def fetch_kitiya_limited(max_pages=3):
    """Kitiya - лимитки (поиск по словам 1091/限定/オリカラ)."""
    items, seen = [], set()
    for kw in LIMITED_KEYWORDS:
        for page in range(1, max_pages+1):
            chunk = _kitiya_page(KITIYA_URL, kw, page, "ki", KITIYA_NAME)
            if not chunk:
                break
            fresh = [c for c in chunk if c["uid"] not in seen]
            if not fresh:
                break
            seen.update(c["uid"] for c in fresh)
            items.extend(fresh)
    return items

SOURCES = [("Kitiya", fetch_kitiya),
    ("Kitiya Limited", fetch_kitiya_limited),]


if __name__ == "__main__":
    for name, fn in SOURCES:
        try:
            got = fn()
            print(f"{name}: {len(got)} товаров")
            for it in got[:3]:
                print("   ", it["title"][:55], "|", it["price"])
        except Exception as e:
            print(f"{name}: ОШИБКА {type(e).__name__}: {e}")

