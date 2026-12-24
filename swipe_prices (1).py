"""Swipe-to-decide price collector (v2).

Run:  python swipe_prices.py
Needs: pip install requests beautifulsoup4

Add products to PRODUCTS: same product + same size, one link per store.
Check each site's terms and robots.txt, and keep the request rate low.
"""
import hashlib
import json
import os
import re
import sys
import sqlite3
import time
from urllib import robotparser
from urllib.parse import parse_qs, unquote, urljoin, urlparse
from datetime import datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

# ---- 1. YOUR PRODUCT LIST (matched by hand) -------------------------------
PRODUCTS = {
    "fresh-fri-10l": {
        "name": "Fresh Fri Cooking Oil", "size": 10, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/fresh-fri-vegetable-cooking-oil-10l",
            "Foodplus": "https://foodplus.co.ke/fresh-fri-10l-cooking-oil.html",
        },
    },
    "fresh-fri-20l": {
        "name": "Fresh Fri Cooking Oil", "size": 20, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/fresh-fri-vegetable-cooking-oil-20l",
        },
    },
    "rina-vegetable-oil-5l": {
        "name": "Rina Vegetable Oil", "size": 5, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/rina-vegetable-oil-5l",
        },
    },
    "brookside-dairy-best-500ml": {
        "name": "Brookside Dairy Best Milk", "size": 0.5, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/brookside-dairy-best-milk-500ml",
            "Foodplus": "https://foodplus.co.ke/brookside-500ml-dairy-best-milk-pouch.html",
        },
    },
    "lato-fino-uht-500ml": {
        "name": "Lato Fino UHT Milk", "size": 0.5, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/lato-fino-500ml-uht",
            "Foodplus": "https://foodplus.co.ke/lato-500ml-fino-uht-milk.html",
        },
    },
    "daima-fino-bora-uht-500ml": {
        "name": "Daima Fino Bora UHT Milk", "size": 0.5, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/daima-uht-fino-bora-500-ml",
        },
    },
    "mt-kenya-uht-500ml": {
        "name": "Mt Kenya UHT Milk (pouch)", "size": 0.5, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/mtkenya-uht-milk-500ml-pouch",
        },
    },
    "soko-maize-meal-10kg": {
        "name": "Soko Maize Meal", "size": 10, "unit": "kg",
        "sellers": {
            "Naivas": "https://www.naivas.online/soko-maize-meal-10kg",
            "Foodplus": "https://foodplus.co.ke/soko-10kg-maize-meal.html",
        },
    },
    "soko-maize-meal-2kg": {
        "name": "Soko Maize Meal", "size": 2, "unit": "kg",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/soko-2kg-maize-meal.html",
        },
    },
    "ndovu-maize-meal-2kg": {
        "name": "Ndovu Maize Meal", "size": 2, "unit": "kg",
        "sellers": {
            "Naivas": "https://www.naivas.online/ndovu-maize-meal-2kg",
        },
    },
    "lotus-wheat-flour-2kg": {
        "name": "Lotus Wheat Flour", "size": 2, "unit": "kg",
        "sellers": {
            "Naivas": "https://www.naivas.online/lotus-wheat-flour-2kg",
        },
    },
    "ajab-home-baking-flour-2kg": {
        "name": "Ajab Home Baking Flour", "size": 2, "unit": "kg",
        "sellers": {
            "Naivas": "https://www.naivas.online/ajab-home-baking-flour-2kg",
        },
    },
    "sunrice-basmati-5kg": {
        "name": "Sunrice Basmati Rice", "size": 5, "unit": "kg",
        "sellers": {
            "Naivas": "https://www.naivas.online/sunrice-basmati-rice-5kg",
        },
    },
    "brookside-butter-salted-500g": {
        "name": "Brookside Butter Salted 500g", "size": 0.5, "unit": "kg",
        "sellers": {
            "Naivas": "https://www.naivas.online/brookside-butter-salted-500g",
        },
    },
    "brookside-butter-unsalted-500g": {
        "name": "Brookside Butter Unsalted 500g", "size": 0.5, "unit": "kg",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/brookside-500g-unsalted-butter-42504.html",
        },
    },
    "coca-cola-2l": {
        "name": "Coca-Cola 2L", "size": 2, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/coca-cola-coke-pet-bottle-2l",
        },
    },
    "coca-cola-zero-2l": {
        "name": "Coca-Cola Zero Sugar 2L", "size": 2, "unit": "L",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/coca-cola-zero-sugar-2l-pet-soda.html",
        },
    },
    "dormans-decaf-100g": {
        "name": "Dormans Decaffeinated Instant Coffee 100g", "size": 1, "unit": "pc",
        "sellers": {
            "Naivas": "https://www.naivas.online/dormans-decaffenated-instant-100gm",
        },
    },
    "dormans-instant-100g": {
        "name": "Dormans Instant Coffee 100g", "size": 1, "unit": "pc",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/dormans-100g-instant-coffee.html",
        },
    },
    "menengai-cream-bar-800g": {
        "name": "Menengai Cream Washing Bar 800g", "size": 1, "unit": "pc",
        "sellers": {
            "Naivas": "https://www.naivas.online/menengai-cream-washing-bar-800g",
        },
    },
    "dove-cotton-wool-400g": {
        "name": "Dove Cotton Wool 400g", "size": 1, "unit": "pack",
        "sellers": {
            "Naivas": "https://www.naivas.online/dove-cotton-wool-400g",
            "Foodplus": "https://foodplus.co.ke/dove-400g-cotton-wool.html",
        },
    },
    "mika-dry-iron-mdir562": {
        "name": "Mika Dry Iron 1200W MDIR562", "size": 1, "unit": "pc",
        "sellers": {
            "Naivas": "https://www.naivas.online/mika-dry-iron-crmc-1200w-mdir562",
        },
    },
    "mikachi-dry-iron-mdir318": {
        "name": "Mikachi Dry Iron MDIR318", "size": 1, "unit": "pc",
        "sellers": {
            "Naivas": "https://www.naivas.online/mikachi-dry-iron-mdir318",
        },
    },
    "philips-acp620-pedestal-fan": {
        "name": "Philips ACP620 Pedestal Fan (Black)", "size": 1, "unit": "pc",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/philips-acp620-01-pedestal-fan-black.html",
        },
    },
    "brookside-natural-lala-1l": {
        "name": "Brookside Natural Lala", "size": 1, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/brookside-natural-lala-1l",
            "Foodplus": "https://foodplus.co.ke/brookside-1l-natural-lala-bottle-6161107151775.html",
        },
    },
    "dove-invigorating-cream-75ml": {
        "name": "Dove Invigorating Cream 75ml", "size": 1, "unit": "pc",
        "sellers": {
            "Naivas": "https://www.naivas.online/dove-invigorating-cream-75ml",
            "Foodplus": "https://foodplus.co.ke/dove-75ml-bc-invigorating.html",
        },
    },
    "monster-energy-500ml": {
        "name": "Monster Energy Original 500ml", "size": 0.5, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/monster-energy-original-500ml",
            "Foodplus": "https://foodplus.co.ke/monster-500ml-energy-drink-5060896626567.html",
        },
    },
    "monster-ultra-white-500ml-naivas": {
        "name": "Monster Ultra White 500ml", "size": 0.5, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/monster-ultra-white-500ml",
        },
    },
    "monster-ultra-500ml-foodplus": {
        "name": "Monster Energy Ultra 500ml", "size": 0.5, "unit": "L",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/monster-500ml-energy-ultra-5060896626703.html",
        },
    },
    "brookside-sweet-lala-1l": {
        "name": "Brookside Sweet Lala", "size": 1, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/brookside-sweet-lala-1ltr-btl",
        },
    },
    "brookside-natural-lala-500ml": {
        "name": "Brookside Natural Lala", "size": 0.5, "unit": "L",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/brookside-500ml-natural-lala-bottle.html",
        },
    },
    "brookside-bubblebum-250ml-6pk": {
        "name": "Brookside Bubblebum Flavoured Milk 250ml x6", "size": 1, "unit": "pack",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/brookside-250ml-bubblebum-6pk-flavoured-milk.html",
        },
    },
    "vaseline-petroleum-jelly-240ml": {
        "name": "Vaseline Pure Petroleum Jelly 240ml", "size": 1, "unit": "pc",
        "sellers": {
            "Naivas": "https://www.naivas.online/vaseline-original-pure-petroleum-jelly-240ml-",
        },
    },
    "vaseline-petroleum-jelly-250ml": {
        "name": "Vaseline Original Petroleum Jelly 250ml", "size": 1, "unit": "pc",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/vaseline-250ml-blueseal-original-pjelly.html",
        },
    },
    "vaseline-aloe-soothe-400ml": {
        "name": "Vaseline Aloe Soothe Lotion 400ml", "size": 1, "unit": "pc",
        "sellers": {
            "Naivas": "https://www.naivas.online/vaseline-aloe-soothe-400-ml",
        },
    },
    "vaseline-aloe-soothe-200ml": {
        "name": "Vaseline Aloe Soothe Lotion 200ml", "size": 1, "unit": "pc",
        "sellers": {
            "Foodplus": "https://foodplus.co.ke/vaseline-200ml-aloe-soothe-intensive-care-lotion.html",
        },
    },
    # Add more products here, same shape as above.
}

HEADERS = {"User-Agent": "SwipePricesBot/0.2 (contact: you@example.com)"}
DB_FILE = "swipe.db"
DELAY_SECONDS = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS product (
  key TEXT PRIMARY KEY, name TEXT, size REAL, unit TEXT
);
CREATE TABLE IF NOT EXISTS offer (          -- latest price per product+seller
  product_key TEXT, seller TEXT, url TEXT, price REAL, updated_at TEXT,
  PRIMARY KEY (product_key, seller)
);
CREATE TABLE IF NOT EXISTS price_history (  -- every scrape, for trends/alerts
  product_key TEXT, seller TEXT, price REAL, seen_at TEXT
);
CREATE TABLE IF NOT EXISTS product_image (  -- product picture per store
  product_key TEXT, seller TEXT, image_url TEXT, PRIMARY KEY (product_key, seller)
);
CREATE TABLE IF NOT EXISTS swipe (          -- user choices (used by the app later)
  user_id TEXT, product_key TEXT, chosen_seller TEXT, swiped_at TEXT
);
"""


# ---- 2. PRICE READERS (tried in order until one works) ---------------------
def price_from_jsonld(soup, html):
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except json.JSONDecodeError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if not isinstance(item, dict):
                continue
            offers = item.get("offers")
            if isinstance(offers, list):
                offers = offers[0] if offers else None
            if isinstance(offers, dict) and "price" in offers:
                return float(str(offers["price"]).replace(",", ""))
    return None


def price_from_meta(soup, html):
    for prop in ("product:price:amount", "og:price:amount"):
        tag = (soup.find("meta", attrs={"property": prop})
               or soup.find("meta", attrs={"name": prop}))
        if tag and tag.get("content"):
            return float(tag["content"].replace(",", ""))
    return None


def price_from_text(soup, html):
    """Last resort: first 'KES 1,234' in the visible page text."""
    text = soup.get_text(" ", strip=True)
    m = re.search(r"KES\s*([\d,]+(?:\.\d+)?)", text)
    return float(m.group(1).replace(",", "")) if m else None


# Per-store order; edit if one method keeps failing for a store.
READERS = {
    "Carrefour": [price_from_jsonld, price_from_meta, price_from_text],
    "Naivas": [price_from_jsonld, price_from_meta, price_from_text],
}
DEFAULT_READERS = [price_from_jsonld, price_from_meta, price_from_text]


def read_image(html, base_url):
    """Product picture: og:image, twitter:image, or schema.org image."""
    soup = BeautifulSoup(html, "html.parser")
    for attrs in ({"property": "og:image"}, {"name": "twitter:image"}):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            return urljoin(base_url, tag["content"])
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except json.JSONDecodeError:
            continue
        for item in data if isinstance(data, list) else [data]:
            img = item.get("image") if isinstance(item, dict) else None
            if isinstance(img, list):
                img = img[0] if img else None
            if isinstance(img, dict):
                img = img.get("url")
            if isinstance(img, str) and img:
                return urljoin(base_url, img)
    return None


def read_price(seller, html):
    soup = BeautifulSoup(html, "html.parser")
    for reader in READERS.get(seller, DEFAULT_READERS):
        try:
            price = reader(soup, html)
        except (ValueError, TypeError):
            price = None
        if price and price > 0:
            return price, reader.__name__
    return None, None


# ---- 3. SAVE + RUN ----------------------------------------------------------
def save(db, key, p, seller, url, price):
    now = datetime.now(timezone.utc).isoformat()
    prev = db.execute(
        "SELECT price FROM offer WHERE product_key=? AND seller=?", (key, seller)
    ).fetchone()
    if prev and abs(price - prev[0]) / prev[0] > 0.5:
        print(f"     CHECK: price jumped {prev[0]} -> {price}")
    db.execute(
        "INSERT OR REPLACE INTO product VALUES (?,?,?,?)",
        (key, p["name"], p["size"], p["unit"]),
    )
    db.execute(
        "INSERT OR REPLACE INTO offer VALUES (?,?,?,?,?)", (key, seller, url, price, now)
    )
    db.execute("INSERT INTO price_history VALUES (?,?,?,?)", (key, seller, price, now))


NOISE_LINK = re.compile(r"(add|buy|view|shop|login|compare|wishlist|quick)\b", re.I)
NOISE_TEXT = re.compile(
    r"((add|buy|view|shop|login|compare|wishlist|quick|select|special|regular|price|"
    r"out of stock|kes|ksh)\b|\d+\s*days?\b|(new|sale|off|hot|promo|\d+%\s*off)\s*$)", re.I)


def good_name(t):
    """A link text that looks like a product name (not a path, price or button)."""
    return (len(t) >= 6 and not NOISE_LINK.match(t) and not PRICE_RE.search(t)
            and not t.startswith(("/", "http")))


def card_name(node, link_text):
    """Best guess at the product name inside a card."""
    if good_name(link_text):
        return link_text
    for a in node.find_all("a", href=True):          # a link that carries the name
        t = a.get_text(" ", strip=True)
        if good_name(t):
            return t
    best = ""
    for t in node.stripped_strings:                   # else the longest plain line
        if (len(t) < 6 or re.fullmatch(r"[\d,.\s%]+", t) or NOISE_TEXT.match(t)
                or PRICE_RE.search(t)):
            continue
        if len(t) > len(best):
            best = t
    return best


def original_image(url):
    """Next.js wraps pictures as /_next/image?url=<real image>&w=3840; use the real one."""
    if "/_next/image" in url:
        real = parse_qs(urlparse(url).query).get("url")
        if real:
            return unquote(real[0])
    return url


def card_image(node, base_url):
    """First real picture inside a product card (skips lazy-load placeholders)."""
    for img in node.find_all("img"):
        for attr in ("src", "data-src", "data-lazy-src", "data-original"):
            v = img.get(attr)
            if v and not v.startswith("data:"):
                return original_image(urljoin(base_url, v))
        v = (img.get("srcset") or "").split(" ")[0]
        if v and not v.startswith("data:"):
            return original_image(urljoin(base_url, v))
    return None


PRICE_RE = re.compile(
    r"(?:(?:KES|KSh)\s*([\d,]+(?:\.\d+)?))|(?:([\d,]+(?:\.\d+)?)\s*KSh)", re.I)
OUT_RE = re.compile(r"out of stock|sold out", re.I)
BAD_LINKS = ("wishlist", "compare", "cart", "checkout", "login", "account")


def read_listing(html, base_url):
    """Find product cards on a search/category page: [(name, url, price), ...].
    A card is the smallest block around a link that also holds a price.
    Handles 'KES 350' (Naivas) and '450.00 KSh' (Foodplus). Stores list the old and
    the sale price in different orders, so with two prices we take the lower one.
    Cards marked out of stock are skipped."""
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for a in soup.find_all("a", href=True):
        href = a["href"]
        link_text = a.get_text(" ", strip=True)
        if href.startswith(("#", "javascript", "mailto", "tel")):
            continue
        if any(w in href.lower() for w in BAD_LINKS):
            continue
        if link_text and NOISE_LINK.match(link_text):
            continue
        url = urljoin(base_url, href).split("#")[0]
        node = a
        for _ in range(6):
            node = node.parent
            if node is None:
                break
            text = node.get_text(" ", strip=True)
            m = PRICE_RE.search(text)
            if m:
                links = {urljoin(base_url, x["href"]).split("#")[0]
                         for x in node.find_all("a", href=True)
                         if not x["href"].startswith(("#", "javascript", "mailto", "tel"))
                         and not any(w in x["href"].lower() for w in BAD_LINKS)}
                if (len(text) < 600 and len(links) <= 2
                        and len(PRICE_RE.findall(text)) <= 4):
                    if OUT_RE.search(text):
                        break
                    name = card_name(node, link_text)
                    if name:
                        prices = [float((x.group(1) or x.group(2)).replace(",", ""))
                                  for x in PRICE_RE.finditer(text)]
                        price = min(prices[:2])
                        found.setdefault(url, (" ".join(name.split()), url, price,
                                               card_image(node, base_url)))
                break
    return list(found.values())


UA_TOKEN = "SwipePricesBot"
_robots = {}


def allowed(url):
    """True if the site's robots.txt lets our bot fetch this page. A missing
    robots.txt means allowed; a refused or unreachable one means we stay away."""
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = robotparser.RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", headers=HEADERS, timeout=20)
            if r.status_code == 200:
                rp.parse(r.text.splitlines())
            elif r.status_code in (401, 403) or r.status_code >= 500:
                rp.parse(["User-agent: *", "Disallow: /"])
            else:
                rp.parse([])
        except requests.RequestException:
            rp.parse(["User-agent: *", "Disallow: /"])
        _robots[base] = rp
    return _robots[base].can_fetch(UA_TOKEN, url)


def probe(url):
    """Test a listing page: python swipe_prices.py probe <url>"""
    print(f"robots.txt allows this page: {allowed(url)}")
    r = requests.get(url, headers=HEADERS, timeout=60)
    os.makedirs("debug", exist_ok=True)
    with open("debug/probe.html", "w", encoding="utf-8") as f:
        f.write(r.text)
    items = read_listing(r.text, url)
    print(f"status {r.status_code}, {len(r.text):,} bytes, KES mentions: {len(re.findall('KES', r.text))}")
    print(f"products found: {len(items)}")
    for name, link, price, image in items[:10]:
        print(f"  {price:>8,.0f}  {name[:45]}  {'[img]' if image else ''}")


def export_json(db, path="prices.json"):
    """Save the latest prices to a file the swipe page can read."""
    products = []
    for key, name, size, unit in db.execute("SELECT key,name,size,unit FROM product"):
        offers = [
            {"seller": sel, "price": price, "url": url, "updated_at": upd}
            for sel, price, url, upd in db.execute(
                "SELECT seller,price,url,updated_at FROM offer WHERE product_key=? ORDER BY price",
                (key,))
        ]
        row = db.execute(
            "SELECT image_url FROM product_image WHERE product_key=? ORDER BY seller LIMIT 1",
            (key,)).fetchone()
        if offers:
            products.append({"key": key, "name": name, "size": size, "unit": unit,
                             "image": row[0] if row else None, "offers": offers})
    data = {"updated_at": datetime.now(timezone.utc).isoformat(), "products": products}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"\nSaved {len(products)} products to {path}")


# ---- 4. CATALOG: collect many products from search pages ------------------
SEARCH_TERMS = ["cooking oil", "milk", "sugar", "maize flour", "wheat flour", "rice",
                "tea", "bread", "butter", "juice", "soda", "water", "soap",
                "toothpaste", "detergent", "vaseline"]
SEARCH_URLS = {
    "Naivas": "https://www.naivas.online/search?q={q}",
    "Foodplus": "https://foodplus.co.ke/catalogsearch/result/?q={q}",
}
CS = "https://cleanshelf.online/shop?category_slug="
WM = "https://www.woolmattfurniture.co.ke/category/"
# (store, page address, how many result pages to read; pages need a store that supports &page=N)
EXTRA_LISTINGS = [
    ("Foodplus", "https://foodplus.co.ke/vaseline", 1),
    ("Cleanshelf", CS + "dairy-products", 3), ("Cleanshelf", CS + "oils-salt", 2),
    ("Cleanshelf", CS + "flour-sugar", 3), ("Cleanshelf", CS + "dry-foods", 3),
    ("Cleanshelf", CS + "beverages", 2), ("Cleanshelf", CS + "soft-drinks", 3),
    ("Cleanshelf", CS + "breads-spreads", 2), ("Cleanshelf", CS + "butter-2", 1),
    ("Cleanshelf", CS + "pastry-fresh-foods", 2), ("Cleanshelf", CS + "snacks-confectionery", 2),
    ("Cleanshelf", CS + "soaps-detergents", 2), ("Cleanshelf", CS + "household-hygiene-products", 2),
    ("Cleanshelf", CS + "personal-care", 2), ("Cleanshelf", CS + "cosmetics", 2),
    ("Cleanshelf", CS + "small-domestic-appliances", 1),
    # Woolmatt Furniture (Nakuru): furniture and home decor
    ("Woolmatt", WM + "sofa-sets", 1), ("Woolmatt", WM + "recliners", 1),
    ("Woolmatt", WM + "office-chairs", 1), ("Woolmatt", WM + "office-desks", 1),
    ("Woolmatt", WM + "dining-sets", 1), ("Woolmatt", WM + "beds", 1),
    ("Woolmatt", WM + "wardrobes", 1), ("Woolmatt", WM + "coffee-tables", 1),
    ("Woolmatt", WM + "tv-stands-wall-units", 1), ("Woolmatt", WM + "home-decor", 1),
]
# Not listed on the site: alcohol, tobacco and similar age-restricted goods.
RESTRICTED = re.compile(
    r"\b(beer|lager|stout|ale|whisk(e)?y|vodka|gin|rum|brandy|cognac|tequila|wine|champagne|"
    r"liqueur|spirits?|cider|cigarettes?|tobacco|condoms?|tusker|guinness|heineken|smirnoff|"
    r"johnnie walker|jameson|hennessy|bond 7|chrome)\b", re.I)

STOP = {"the", "and", "of", "with", "pack", "pk", "btl", "bottle", "pouch", "pet",
        "tin", "lotion", "milk", "drink", "icon"}
SYN = {"orig": "original", "decaffenated": "decaffeinated", "ltr": "l", "ltrs": "l"}
SIZE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(ml|ltrs?|litres?|liters?|l|kgs?|kilograms?|gms?|grams?|g)\b", re.I)


def parse_name(name):
    """-> (size, unit, words). Sizes become litres or kg when possible."""
    m = SIZE_RE.search(name)
    size, unit = 1.0, "pc"
    if m:
        v, u = float(m.group(1)), m.group(2).lower()
        if u == "ml":
            size, unit = v / 1000, "L"
        elif u.startswith(("l", "li")):
            size, unit = v, "L"
        elif u.startswith("k"):
            size, unit = v, "kg"
        else:
            size, unit = v / 1000, "kg"
    rest = SIZE_RE.sub(" ", name).lower()
    words = {SYN.get(w, w) for w in re.findall(r"[a-z0-9]+", rest)}
    words = {w for w in words if len(w) > 1 and w not in STOP}
    return round(size, 4), unit, words


def similarity(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def pair_up(per_store):
    """per_store: {store: [(name,url,price,image), ...]} -> list of clusters
    {store: item}. Items join a cluster only on the same size and a very close
    name (80%+ of words shared); we prefer missing a pair over a wrong pair."""
    clusters = []
    for store, items in per_store.items():
        for item in items:
            size, unit, words = parse_name(item[0])
            best, best_score = None, 0.0
            for c in clusters:
                if store in c["items"]:
                    continue
                if (c["size"], c["unit"]) != (size, unit):
                    continue
                sc = similarity(words, c["words"])
                if sc >= 0.8 and len(words & c["words"]) >= 2 and sc > best_score:
                    best, best_score = c, sc
            if best:
                best["items"][store] = item
            else:
                clusters.append({"size": size, "unit": unit, "words": words,
                                 "items": {store: item}})
    return clusters


def nice_name(name):
    name = " ".join(name.split())
    return name.title() if name.isupper() else name


def collect_catalog(db):
    manual = {u.split("?")[0].rstrip("/") for p in PRODUCTS.values()
              for u in p["sellers"].values()}
    listings = [(st, tpl.format(q=requests.utils.quote(t)), 1)
                for t in SEARCH_TERMS for st, tpl in SEARCH_URLS.items()]
    for st, url, pages in EXTRA_LISTINGS:
        for n in range(1, pages + 1):
            listings.append((st, url if n == 1 else url + ("&" if "?" in url else "?") + f"page={n}", 1))
    per_store = {}
    for store, url, _ in listings:
        if not allowed(url):
            print(f"SKIP {store}: robots.txt does not allow {url}")
            continue
        try:
            html = requests.get(url, headers=HEADERS, timeout=30).text
        except requests.RequestException as e:
            print(f"FAIL list {store}: {url} ({e})")
            continue
        items = read_listing(html, url)
        print(f"LIST {store}: {len(items):>3} products  {url}")
        bucket = per_store.setdefault(store, {})
        for it in items:
            if (it[1].split("?")[0].rstrip("/") not in manual and it[2] > 0
                    and not RESTRICTED.search(it[0])):
                bucket.setdefault(it[1], it)
        time.sleep(DELAY_SECONDS)
    clusters = pair_up({st: list(b.values()) for st, b in per_store.items()})
    pairs = 0
    for c in clusters:
        first = next(iter(c["items"].values()))
        slug = "-".join(sorted(c["words"]))[:50] + f"-{c['size']:g}{c['unit']}"
        urls = "|".join(sorted(it[1] for it in c["items"].values()))
        key = f"auto-{slug}-{hashlib.sha1(urls.encode()).hexdigest()[:6]}"  # unique per product
        p = {"name": nice_name(first[0]), "size": c["size"], "unit": c["unit"]}
        for store, (name, url, price, image) in c["items"].items():
            save(db, key, p, store, url, price)
            if image:
                db.execute("INSERT OR REPLACE INTO product_image VALUES (?,?,?)",
                           (key, store, image))
        pairs += len(c["items"]) > 1
    print(f"Catalog: {len(clusters)} products, {pairs} found at 2+ stores")


def update_history(db, path="history.json", today=None, keep_days=120):
    """Remember each store's price over time. A new point is saved only when a price
    changes, keyed by the product page link so it survives re-pairing of products."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    try:
        with open(path, encoding="utf-8") as f:
            hist = json.load(f)
    except (OSError, ValueError):
        hist = {}
    hist.setdefault("started", today)
    items = hist.setdefault("items", {})
    for url, price in db.execute("SELECT url, price FROM offer"):
        pts = items.setdefault(url, [])
        if pts and pts[-1][0] == today:
            pts[-1][1] = price                     # second run on the same day
        elif not pts or pts[-1][1] != price:
            pts.append([today, price])
    cutoff = (datetime.fromisoformat(today) - timedelta(days=keep_days)).date().isoformat()
    for url, pts in list(items.items()):
        keep = [p for p in pts if p[0] >= cutoff]
        older = [p for p in pts if p[0] < cutoff]
        if older:
            keep.insert(0, older[-1])              # price in force at the start of the window
        items[url] = keep
    hist["updated"] = today
    with open(path, "w", encoding="utf-8") as f:
        json.dump(hist, f, separators=(",", ":"))
    print(f"History: {len(items)} product pages tracked since {hist['started']}")


def run():
    db = sqlite3.connect(DB_FILE)
    db.executescript(SCHEMA)
    os.makedirs("debug", exist_ok=True)

    for key, p in PRODUCTS.items():
        for seller, url in p["sellers"].items():
            if not allowed(url):
                print(f"SKIP {seller} / {key}: robots.txt does not allow {url}")
                continue
            try:
                html = requests.get(url, headers=HEADERS, timeout=20).text
            except requests.RequestException as e:
                print(f"FAIL {seller} / {key}: {e}")
                continue
            price, method = read_price(seller, html)
            if price:
                save(db, key, p, seller, url, price)
                image = read_image(html, url)
                if image:
                    db.execute("INSERT OR REPLACE INTO product_image VALUES (?,?,?)",
                               (key, seller, image))
                print(f"OK   {seller} / {key}: KES {price:,.0f} (via {method})")
            else:
                path = f"debug/{seller}_{key}.html"
                with open(path, "w", encoding="utf-8") as f:
                    f.write(html)
                print(f"WARN {seller} / {key}: no price found, page saved to {path}")
            time.sleep(DELAY_SECONDS)
    collect_catalog(db)
    db.commit()
    export_json(db)
    update_history(db)

    print("\n--- Swipe cards (products with 2+ sellers, cheapest first) ---")
    keys = [r[0] for r in db.execute(
        "SELECT product_key FROM offer GROUP BY product_key HAVING COUNT(*)>=2")]
    for key in keys:
        name, size, unit = db.execute(
            "SELECT name,size,unit FROM product WHERE key=?", (key,)).fetchone()
        print(f"{name} {size:g}{unit}")
        for seller, price in db.execute(
            "SELECT seller,price FROM offer WHERE product_key=? ORDER BY price", (key,)):
            print(f"  {seller:<10} KES {price:>8,.0f}   ({price / size:,.0f} per {unit})")
    db.close()


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "probe":
        probe(sys.argv[2])
    else:
        run()
