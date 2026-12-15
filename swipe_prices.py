"""Starter: database + price scraper for a swipe-to-decide app.

Run:  python swipe_prices.py
Needs: pip install requests beautifulsoup4
Edit STORES below with real product URLs. Check each site's terms and
robots.txt first, and keep the request rate low.
"""
import json
import sqlite3
import time
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

SCHEMA = """
CREATE TABLE IF NOT EXISTS product (
  id INTEGER PRIMARY KEY,
  barcode TEXT UNIQUE,          -- GTIN/EAN, the key for matching across stores
  name TEXT, brand TEXT, size TEXT, category TEXT, image_url TEXT
);
CREATE TABLE IF NOT EXISTS seller (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE, base_url TEXT
);
CREATE TABLE IF NOT EXISTS offer (        -- latest price per product+seller
  product_id INTEGER, seller_id INTEGER, url TEXT,
  price REAL, currency TEXT, in_stock INTEGER, updated_at TEXT,
  PRIMARY KEY (product_id, seller_id)
);
CREATE TABLE IF NOT EXISTS price_history ( -- every scrape, for trends/alerts
  product_id INTEGER, seller_id INTEGER, price REAL, seen_at TEXT
);
CREATE TABLE IF NOT EXISTS swipe (         -- the user's choices
  user_id TEXT, product_id INTEGER, chosen_seller_id INTEGER, swiped_at TEXT
);
"""

# seller name -> list of public product page URLs (fill these in)
STORES = {
    "ExampleStoreA": ["https://example.com/product/1"],
    "ExampleStoreB": ["https://example.org/product/1"],
}

HEADERS = {"User-Agent": "SwipePricesBot/0.1 (contact: you@example.com)"}


def parse_product(html):
    """Pull product data from schema.org JSON-LD, which many stores embed."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except json.JSONDecodeError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if item.get("@type") != "Product":
                continue
            offer = item.get("offers") or {}
            if isinstance(offer, list):
                offer = offer[0] if offer else {}
            if "price" not in offer:
                continue
            return {
                "barcode": item.get("gtin13") or item.get("gtin") or item.get("sku"),
                "name": item.get("name"),
                "brand": (item.get("brand") or {}).get("name")
                if isinstance(item.get("brand"), dict) else item.get("brand"),
                "image": item["image"][0] if isinstance(item.get("image"), list)
                else item.get("image"),
                "price": float(offer["price"]),
                "currency": offer.get("priceCurrency", "KES"),
                "in_stock": "InStock" in str(offer.get("availability", "")),
            }
    return None


def save(db, seller, url, p):
    now = datetime.now(timezone.utc).isoformat()
    db.execute("INSERT OR IGNORE INTO seller(name) VALUES (?)", (seller,))
    sid = db.execute("SELECT id FROM seller WHERE name=?", (seller,)).fetchone()[0]
    db.execute(
        "INSERT OR IGNORE INTO product(barcode,name,brand,image_url) VALUES (?,?,?,?)",
        (p["barcode"], p["name"], p["brand"], p["image"]),
    )
    pid = db.execute("SELECT id FROM product WHERE barcode=?", (p["barcode"],)).fetchone()[0]
    db.execute(
        "INSERT OR REPLACE INTO offer VALUES (?,?,?,?,?,?,?)",
        (pid, sid, url, p["price"], p["currency"], int(p["in_stock"]), now),
    )
    db.execute("INSERT INTO price_history VALUES (?,?,?,?)", (pid, sid, p["price"], now))


def run():
    db = sqlite3.connect("prices.db")
    db.executescript(SCHEMA)
    for seller, urls in STORES.items():
        for url in urls:
            try:
                html = requests.get(url, headers=HEADERS, timeout=15).text
                p = parse_product(html)
                if p and p["barcode"]:
                    save(db, seller, url, p)
                    print(f"OK   {seller}: {p['name']} {p['price']}")
                else:
                    print(f"WARN {seller}: no product data at {url}")  # layout change?
            except requests.RequestException as e:
                print(f"FAIL {seller}: {url} ({e})")
            time.sleep(5)  # be polite
    db.commit()

    # Cards for the app: products sold by 2+ sellers, cheapest first
    rows = db.execute("""
        SELECT p.name, s.name, o.price FROM offer o
        JOIN product p ON p.id=o.product_id JOIN seller s ON s.id=o.seller_id
        WHERE o.product_id IN (SELECT product_id FROM offer GROUP BY product_id HAVING COUNT(*)>=2)
        ORDER BY p.name, o.price""").fetchall()
    for r in rows:
        print(r)


if __name__ == "__main__":
    run()
