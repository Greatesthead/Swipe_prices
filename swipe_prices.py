"""Swipe-to-decide price collector (v2).

Run:  python swipe_prices.py
Needs: pip install requests beautifulsoup4

Add products to PRODUCTS: same product + same size, one link per store.
Check each site's terms and robots.txt, and keep the request rate low.
"""
import json
import os
import re
import sqlite3
import time
from urllib.parse import urljoin
from datetime import datetime, timezone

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
    "brookside-dairy-best-500ml": {
        "name": "Brookside Dairy Best Milk", "size": 0.5, "unit": "L",
        "sellers": {
            "Naivas": "https://www.naivas.online/brookside-dairy-best-milk-500ml",
            "Foodplus": "https://foodplus.co.ke/brookside-500ml-dairy-best-milk-pouch.html",
        },
    },
    "soko-maize-meal-10kg": {
        "name": "Soko Maize Meal", "size": 10, "unit": "kg",
        "sellers": {
            "Naivas": "https://www.naivas.online/soko-maize-meal-10kg",
            "Foodplus": "https://foodplus.co.ke/soko-10kg-maize-meal.html",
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
            "Foodplus": "https://foodplus.co.ke/mika-mdir562-dry-iron-ceramic-plate.html",
        },
    },
    # Single-store products so far (need a matching link from the other store):
    #  Naivas only:   Ndovu Maize Meal 2kg, Mt Kenya UHT Milk 500ml, Menengai
    #                 Cream Bar 800g, Coca-Cola 2L, Ajab Home Baking Flour 2kg,
    #                 Sunrice Basmati 5kg, Brookside Butter SALTED 500g,
    #                 Dormans DECAF Instant 100g, Fresh Fri 20L
    #  Foodplus only: Soko Maize Meal 2kg, Brookside Butter UNSALTED 500g,
    #                 Coca-Cola ZERO 2L, Dormans Instant Coffee 100g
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


def run():
    db = sqlite3.connect(DB_FILE)
    db.executescript(SCHEMA)
    os.makedirs("debug", exist_ok=True)

    for key, p in PRODUCTS.items():
        for seller, url in p["sellers"].items():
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
    db.commit()
    export_json(db)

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
    run()
