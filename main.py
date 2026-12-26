import os
import io
import json
import re
import time
import traceback
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

PAGE_ID = os.environ["FB_PAGE_ID"]
TOKEN = os.environ["FB_PAGE_ACCESS_TOKEN"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]
FOOTBALL_API_KEY = os.environ["FOOTBALL_DATA_API_KEY"]

RSS_FEEDS = [
    ("BBC Football", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports Football", "https://www.skysports.com/rss/12040"),
    ("The Guardian Football", "https://www.theguardian.com/football/rss"),
    ("ESPN Soccer", "https://www.espn.com/espn/rss/soccer/news"),
    ("Football Italia", "https://www.football-italia.net/feed"),
    ("Football España", "https://www.football-espana.net/feed"),
    ("Get French Football News", "https://www.getfootballnewsfrance.com/feed"),
]

HISTORY_FILE = "history.json"

# ---------- State (safe migration from old list format) ----------
if os.path.exists(HISTORY_FILE):
    try:
        with open(HISTORY_FILE, "r") as f:
            raw_state = json.load(f)
    except Exception:
        raw_state = {}
else:
    raw_state = {}

if isinstance(raw_state, list):
    state = {"posted": raw_state, "last_index": 0}
    print("Migrated old list history.json to dict format.")
elif isinstance(raw_state, dict):
    state = raw_state
else:
    state = {}

posted = state.get("posted", [])
last_index = state.get("last_index", 0)


def save_history():
    global posted, last_index
    posted = posted[-300:]
    with open(HISTORY_FILE, "w") as f:
        json.dump({"posted": posted, "last_index": last_index}, f, indent=2)
    print("Saved history.json")


# ---------- Fonts ----------
def load_fonts():
    try:
        big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 62)
        med = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 42)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 30)
        tiny = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
        return big, med, small, tiny
    except Exception:
        f = ImageFont.load_default()
        return f, f, f, f


# ---------- Gemini with auto model + retries ----------
_models_cache = None


def get_gemini_models():
    global _models_cache
    if _models_cache:
        return _models_cache

    fallback = [
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
        "gemini-1.5-flash",
    ]
    try:
        r = requests.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_KEY}",
            timeout=20,
        )
        if r.status_code == 200:
            names = [
                m["name"].split("/")[-1]
                for m in r.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])
                and "gemini" in m["name"]
                and ("flash" in m["name"] or "pro" in m["name"])
            ]
            flash = [n for n in names if "flash" in n]
            ordered = flash + [n for n in names if n not in flash]
            if ordered:
                _models_cache = ordered[:5]
                print("Available Gemini models:", _models_cache)
                return _models_cache
    except Exception as e:
        print("Model list fetch failed:", e)

    _models_cache = fallback
    return _models_cache


def ask_gemini(prompt):
    last_error = None
    for model in get_gemini_models():
        for attempt in range(3):
            try:
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{model}:generateContent?key={GEMINI_KEY}"
                )
                r = requests.post(
                    url,
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                    timeout=35,
                )
                print(f"[{model}] attempt {attempt + 1}: {r.status_code}")

                if r.status_code == 200:
                    data = r.json()
                    if "candidates" in data:
                        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    last_error = f"{model}: no candidates"
                    break

                if r.status_code in (429, 500, 503):
                    time.sleep(2 ** attempt)
                    last_error = f"{model}: {r.status_code}"
                    continue

                last_error = f"{model}: {r.status_code} {r.text[:150]}"
                break
            except Exception as e:
                last_error = str(e)
                time.sleep(2)

    raise RuntimeError(f"Gemini failed: {last_error}")


# ---------- Facebook helpers ----------
def upload_photo_bytes(img_bytes, filename="news.png"):
    with io.BytesIO(img_bytes) as f:
        res = requests.post(
            f"https://graph.facebook.com/v21.0/{PAGE_ID}/photos",
            data={"published": "false", "access_token": TOKEN},
            files={"source": (filename, f, "image/png")},
            timeout=60,
        )
    print("Photo upload:", res.status_code)
    if res.status_code == 200:
        return res.json().get("id")
    print(res.text[:300])
    return None


def download_image_bytes(url):
    if not url:
        return None
    try:
        headers = {"User-Agent": "Mozilla/5.0 (compatible; GoalPostBot/1.0)"}
        r = requests.get(url, headers=headers, timeout=25)
        if r.status_code == 200 and len(r.content) > 3000:
            return r.content
        print("Image download status:", r.status_code, "size:", len(r.content))
    except Exception as e:
        print("Image download failed:", e)
    return None


def publish_post(message, photo_id=None):
    payload = {"message": message, "access_token": TOKEN}
    if photo_id:
        payload["attached_media[0]"] = json.dumps({"media_fbid": photo_id})
    res = requests.post(
        f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed",
        data=payload,
        timeout=30,
    )
    print("Publish status:", res.status_code)
    print("Publish response:", res.text[:300])
    return res.status_code == 200


# ---------- Graphics ----------
def wrap_text(text, max_chars=34, max_lines=4):
    words = text.split()
    lines, line = [], ""
    for w in words:
        t = (line + " " + w).strip()
        if len(t) <= max_chars:
            line = t
        else:
            if line:
                lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines[:max_lines]


def to_png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_news_card(source_name, title, body_lines, bg_bytes=None):
    W, H = 1200, 630
    if bg_bytes:
        try:
            bg = Image.open(io.BytesIO(bg_bytes)).convert("RGB")
            img = ImageOps.fit(bg, (W, H), method=Image.Resampling.LANCZOS)
            overlay = Image.new("RGBA", (W, H), (0, 0, 0, 160))
            img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        except Exception:
            img = Image.new("RGB", (W, H), (16, 24, 36))
    else:
        img = Image.new("RGB", (W, H), (16, 24, 36))

    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()

    draw.rectangle([0, 0, 24, H], fill=(0, 210, 120))
    draw.text((70, 65), f"{source_name.upper()} • BREAKING FOOTBALL NEWS"[:52], fill=(120, 230, 180), font=small, anchor="lm")

    y = 165
    for ln in wrap_text(title, 30, 3):
        draw.text((W / 2, y), ln, fill=(255, 255, 255), font=med, anchor="mm")
        y += 58

    y += 25
    for ln in body_lines:
        draw.text((W / 2, y), ln, fill=(225, 232, 240), font=small, anchor="mm")
        y += 46

    draw.text((70, H - 45), "The Goal Post • Automated Football News", fill=(140, 160, 180), font=tiny, anchor="lm")
    return to_png_bytes(img)


# ---------- RSS News Fetcher ----------
def extract_image_from_item(item, desc_raw):
    image = None
    for child in item:
        tag = child.tag.lower()
        if "thumbnail" in tag and child.attrib.get("url"):
            image = child.attrib["url"]
            break
        if "content" in tag and child.attrib.get("url"):
            url = child.attrib["url"]
            if any(url.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp")) or "image" in child.attrib.get("type", ""):
                image = url
                break
        if tag.endswith("enclosure") and "image" in child.attrib.get("type", ""):
            image = child.attrib.get("url")
            break
    if not image and desc_raw:
        mm = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', desc_raw)
        if mm:
            image = mm.group(1)
    return image


def fetch_latest_news():
    candidates = []
    for source_name, feed_url in RSS_FEEDS:
        try:
            r = requests.get(feed_url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            root = ET.fromstring(r.content)
            for item in root.findall("./channel/item"):
                title = (item.findtext("title") or "").strip()
                desc_raw = (item.findtext("description") or "").strip()
                desc = re.sub(r"<[^>]+>", "", desc_raw)
                desc = re.sub(r"\s+", " ", desc).strip()[:600]
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                if not title or not link:
                    continue
                image = extract_image_from_item(item, desc_raw)
                candidates.append({
                    "source": source_name,
                    "title": title,
                    "desc": desc,
                    "link": link,
                    "image": image,
                    "pub": pub,
                })
        except Exception as e:
            print(f"RSS failed ({source_name}):", e)

    if not candidates:
        return []

    # Keep unposted only
    fresh = [c for c in candidates if f"news_{c['link']}" not in posted]
    return fresh


def try_publish_news():
    fresh = fetch_latest_news()
    if not fresh:
        print("No fresh news articles found.")
        return False

    # Prefer items with images and transfer/interview/keyword relevance
    keyword_re = re.compile(
        r"(transfer|sign|loan|deal|here we go|official|injur|return|boss|coach|manager|interview|says|admits|confirm|target|bid|contract|unveil|sack|appoint|derby|champions league|premier league|la liga|serie a|bundesliga|ligue 1)",
        re.I,
    )

    def score_item(c):
        s = 0
        if c.get("image"):
            s += 3
        if keyword_re.search(c["title"] + " " + c["desc"]):
            s += 4
        if len(c["desc"]) > 80:
            s += 1
        return s

    fresh.sort(key=score_item, reverse=True)
    chosen = fresh[0]
    print("Selected News:", chosen["source"], "|", chosen["title"])

    msg = ask_gemini(
        f"""Write an engaging Facebook football news post based on this article.
Source: {chosen['source']}
Headline: {chosen['title']}
Summary: {chosen['desc']}

Rules:
- Rewrite in your own words (do not copy sentences directly).
- Make it exciting, clear, and fan-friendly.
- Include 2-3 emojis and 2 relevant hashtags.
- Keep under 240 characters.
- Return ONLY the post text."""
    )
    print("AI message:", msg)

    # Build visual: use article image, or generate a clean news card
    img_bytes = download_image_bytes(chosen.get("image"))
    if img_bytes:
        pid = upload_photo_bytes(img_bytes, "news_photo.png")
    else:
        card = make_news_card(
            chosen["source"],
            chosen["title"],
            wrap_text(chosen["desc"], 56, 3),
            bg_bytes=None,
        )
        pid = upload_photo_bytes(card, "news_card.png")

    if publish_post(msg, pid):
        posted.append(f"news_{chosen['link']}")
        return True
    return False


# ---------- Fallback (when no fresh news) ----------
def try_generic_football_update():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H")
    key = f"update_{today}"
    if key in posted:
        return False

    msg = ask_gemini(
        """Write a short, exciting Facebook football update or tactical insight for fans today.
Include 2-3 emojis and 2 hashtags. Under 220 characters. Return ONLY post text."""
    )
    card = make_news_card(
        "The Goal Post",
        "Daily Football Update",
        wrap_text(msg, 56, 3),
    )
    pid = upload_photo_bytes(card, "daily_update.png")
    if publish_post(msg, pid):
        posted.append(key)
        return True
    return False


# ---------- Main ----------
def main():
    # 1. ALWAYS prioritize automatic news publishing
    print("=== Trying automatic football news ===")
    try:
        if try_publish_news():
            save_history()
            print("Posted: News")
            return
    except Exception as e:
        print("News publish failed:", e)
        traceback.print_exc()

    # 2. Fallback if all RSS feeds fail or have no new items
    print("=== No fresh news — posting fallback update ===")
    try:
        if try_generic_football_update():
            save_history()
            print("Posted: Fallback update")
            return
    except Exception as e:
        print("Fallback failed:", e)
        traceback.print_exc()

    print("Nothing posted this run.")


if __name__ == "__main__":
    main()
