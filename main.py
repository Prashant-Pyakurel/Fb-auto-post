import os
import io
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
import requests
from PIL import Image, ImageDraw, ImageFont

PAGE_ID = os.environ["FB_PAGE_ID"]
TOKEN = os.environ["FB_PAGE_ACCESS_TOKEN"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]
FOOTBALL_API_KEY = os.environ["FOOTBALL_DATA_API_KEY"]

LEAGUE_CODES = ["PL", "PD", "BL1", "SA", "FL1"]
HISTORY_FILE = "history.json"

RSS_FEEDS = [
    ("BBC Football", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports Football", "https://www.skysports.com/rss/11095"),
    ("ESPN Soccer", "https://www.espn.com/espn/rss/soccer/news"),
]

# Load history
if os.path.exists(HISTORY_FILE):
    with open(HISTORY_FILE, "r") as f:
        posted = json.load(f)
else:
    posted = []

import time
def ask_gemini(prompt):
    models = ["gemini-3.6-flash", "gemini-3.8-flash"]
    last_error = None

    for model in models:
        for attempt in range(4):
            try:
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{model}:generateContent?key={GEMINI_KEY}"
                )
                r = requests.post(
                    url,
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                    timeout=30,
                )
                print(f"[{model}] attempt {attempt + 1} status: {r.status_code}")

                if r.status_code == 200:
                    data = r.json()
                    if "candidates" in data:
                        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    last_error = f"{model}: no candidates in response"
                    break

                if r.status_code in (429, 500, 503):
                    wait = 2 ** attempt
                    print(f"[{model}] {r.status_code} — retrying in {wait}s...")
                    time.sleep(wait)
                    last_error = f"{model}: {r.status_code} {r.text[:200]}"
                    continue

                print(f"[{model}] error: {r.text[:200]}")
                last_error = f"{model}: {r.status_code} {r.text[:200]}"
                break

            except Exception as e:
                print(f"[{model}] exception: {e}")
                last_error = str(e)
                time.sleep(2 ** attempt)

    raise RuntimeError(f"Gemini failed on all models. Last error: {last_error}")

def upload_photo_bytes(img_bytes, filename="match_post.png"):
    with io.BytesIO(img_bytes) as f:
        res = requests.post(
            f"https://graph.facebook.com/v21.0/{PAGE_ID}/photos",
            data={"published": "false", "access_token": TOKEN},
            files={"source": (filename, f, "image/png")},
            timeout=60,
        )
    print("Photo upload:", res.status_code, res.text)
    if res.status_code == 200:
        return res.json().get("id")
    return None


def upload_photo_url(image_url):
    res = requests.post(
        f"https://graph.facebook.com/v21.0/{PAGE_ID}/photos",
        data={
            "url": image_url,
            "published": "false",
            "access_token": TOKEN,
        },
        timeout=60,
    )
    print("Photo URL upload:", res.status_code, res.text)
    if res.status_code == 200:
        return res.json().get("id")
    return None


def publish_post(message, photo_id=None):
    payload = {"message": message, "access_token": TOKEN}
    if photo_id:
        payload["attached_media[0]"] = json.dumps({"media_fbid": photo_id})

    fb_res = requests.post(
        f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed",
        data=payload,
        timeout=30,
    )
    print("Status:", fb_res.status_code)
    print("Response:", fb_res.text)
    return fb_res.status_code == 200


def load_fonts():
    try:
        big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 64)
        med = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 32)
        return big, med, small
    except Exception:
        f = ImageFont.load_default()
        return f, f, f


def make_match_graphic(competition, home, away, score_line, status_label, home_crest, away_crest):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (15, 32, 39))
    draw = ImageDraw.Draw(img)
    font_big, font_med, font_small = load_fonts()

    draw.text((W / 2, 70), competition.upper(), fill=(180, 220, 200), font=font_small, anchor="mm")
    draw.text((W / 2, 315), score_line, fill=(255, 255, 255), font=font_big, anchor="mm")
    draw.text((300, 430), home[:18], fill=(255, 255, 255), font=font_med, anchor="mm")
    draw.text((900, 430), away[:18], fill=(255, 255, 255), font=font_med, anchor="mm")
    draw.text((W / 2, 540), status_label, fill=(150, 200, 180), font=font_small, anchor="mm")

    def paste_crest(url, pos, size=170):
        if not url:
            return
        try:
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            crest = Image.open(io.BytesIO(r.content)).convert("RGBA")
            crest.thumbnail((size, size))
            img.paste(crest, pos, crest)
        except Exception as e:
            print("Crest load failed:", e)

    paste_crest(home_crest, (150, 160))
    paste_crest(away_crest, (W - 150 - 170, 160))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_news_graphic(title, source_name):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (20, 24, 35))
    draw = ImageDraw.Draw(img)
    font_big, font_med, font_small = load_fonts()

    draw.text((W / 2, 90), f"{source_name.upper()} • FOOTBALL UPDATE", fill=(120, 220, 180), font=font_small, anchor="mm")
    # wrap title
    words = title.split()
    lines, line = [], ""
    for w in words:
        test = (line + " " + w).strip()
        if len(test) <= 32:
            line = test
        else:
            lines.append(line)
            line = w
    if line:
        lines.append(line)

    y = 240
    for ln in lines[:4]:
        draw.text((W / 2, y), ln, fill=(255, 255, 255), font=font_med, anchor="mm")
        y += 70

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ============================================================
# 1. Try Top 5 League Matches
# ============================================================
def try_post_match():
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    all_matches = []

    # Fetch each league's matches (free tier safe, no date params)
    for code in LEAGUE_CODES:
        try:
            res = requests.get(
                f"https://api.football-data.org/v4/competitions/{code}/matches",
                headers=headers,
                timeout=20,
            )
            print(f"League {code} API status:", res.status_code)
            if res.status_code == 200:
                all_matches.extend(res.json().get("matches", []))
        except Exception as e:
            print(f"League {code} failed:", e)

    if not all_matches:
        print("No matches returned from API.")
        return False

    # Filter matches within -2 days to +5 days locally
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(days=2)
    window_end = now + timedelta(days=5)

    def in_window(m):
        d = m.get("utcDate")
        if not d:
            return False
        dt = datetime.fromisoformat(d.replace("Z", "+00:00"))
        return window_start <= dt <= window_end

    window_matches = [m for m in all_matches if in_window(m)]
    if not window_matches:
        print("No matches in current date window.")
        return False

    def priority(m):
        s = m.get("status", "")
        if s in ("LIVE", "IN_PLAY", "PAUSED"):
            return 4
        if s == "FINISHED":
            return 3
        if s in ("SCHEDULED", "TIMED"):
            return 2
        return 1

    window_matches.sort(key=priority, reverse=True)

    chosen = None
    key = None
    for m in window_matches:
        ft = m.get("score", {}).get("fullTime", {})
        state_key = f"match_{m['id']}_{m['status']}_{ft.get('home')}_{ft.get('away')}"
        if state_key not in posted:
            chosen = m
            key = state_key
            break

    if not chosen:
        print("No new match updates to post.")
        return False

    home = chosen["homeTeam"]["name"]
    away = chosen["awayTeam"]["name"]
    home_crest = chosen["homeTeam"].get("crest")
    away_crest = chosen["awayTeam"].get("crest")
    competition = chosen["competition"]["name"]
    status = chosen.get("status", "")
    utc_date = chosen.get("utcDate", "")
    ft = chosen.get("score", {}).get("fullTime", {})
    hs, as_ = ft.get("home"), ft.get("away")

    score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "VS"
    status_label = {
        "FINISHED": "FULL TIME",
        "IN_PLAY": "LIVE",
        "PAUSED": "HALF TIME",
        "SCHEDULED": "UPCOMING",
        "TIMED": "UPCOMING",
    }.get(status, status)

    print(f"Selected Match: {home} {score_line} {away} ({competition}) [{status_label}]")

    prompt = f"""
Write a short, exciting Facebook post for football fans.
League: {competition}
Match: {home} vs {away}
Status: {status_label}
Score: {score_line}
Kickoff (UTC): {utc_date}
Include 2-3 emojis and 2 hashtags. Keep under 220 characters.
Return ONLY the post text.
"""
    message = ask_gemini(prompt)
    print("AI message:", message)

    img_bytes = make_match_graphic(
        competition, home, away, score_line, status_label, home_crest, away_crest
    )
    photo_id = upload_photo_bytes(img_bytes, "match_post.png")

    if publish_post(message, photo_id):
        posted.append(key)
        return True
    return False


# ============================================================
# 2. Fallback: Football News / Transfers / Rumours via RSS
# ============================================================
def try_post_news():
    candidates = []
    for source_name, feed_url in RSS_FEEDS:
        try:
            r = requests.get(feed_url, timeout=20)
            r.raise_for_status()
            root = ET.fromstring(r.content)
            for item in root.findall("./channel/item"):
                title = (item.findtext("title") or "").strip()
                desc = (item.findtext("description") or "").strip()
                link = (item.findtext("link") or "").strip()
                if not title or not link:
                    continue
                image = None
                for child in item:
                    tag = child.tag.lower()
                    if "thumbnail" in tag and child.attrib.get("url"):
                        image = child.attrib["url"]
                        break
                    if tag.endswith("enclosure") and "image" in child.attrib.get("type", ""):
                        image = child.attrib.get("url")
                        break
                # Also look for image inside description HTML
                if not image and desc:
                    m = re.search(r'<img[^>]+src="([^"]+)"', desc)
                    if m:
                        image = m.group(1)
                candidates.append({
                    "source": source_name,
                    "title": title,
                    "desc": re.sub(r"<[^>]+>", "", desc)[:500],
                    "link": link,
                    "image": image,
                })
        except Exception as e:
            print(f"RSS failed ({source_name}): {e}")

    chosen = None
    key = None
    for c in candidates:
        k = f"news_{c['link']}"
        if k not in posted:
            chosen = c
            key = k
            break

    if not chosen:
        print("No new news found.")
        return False

    print("Selected News:", chosen["title"])

    prompt = f"""
Write a short, engaging Facebook post for football fans based on this news.
Source: {chosen['source']}
Headline: {chosen['title']}
Details: {chosen['desc']}
Rewrite it in your own words as a social-media update.
Include 2-3 emojis and 2 football hashtags. Keep under 220 characters.
Return ONLY the post text.
"""
    message = ask_gemini(prompt)
    print("AI message:", message)

    photo_id = None
    if chosen["image"]:
        photo_id = upload_photo_url(chosen["image"])

    if not photo_id:
        img_bytes = make_news_graphic(chosen["title"], chosen["source"])
        photo_id = upload_photo_bytes(img_bytes, "news_post.png")

    if publish_post(message, photo_id):
        posted.append(key)
        return True
    return False


# ============================================================
# Run Pipeline
# ============================================================
success = try_post_match()
if not success:
    print("No new match post — falling back to football news/transfers.")
    success = try_post_news()

if success:
    posted = posted[-150:]
    with open(HISTORY_FILE, "w") as f:
        json.dump(posted, f, indent=2)
    print("Saved history.json")
else:
    print("Nothing new to post this run.")
