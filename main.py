import os
import io
import json
import re
import time
import traceback
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
import requests
from PIL import Image, ImageDraw, ImageFont

PAGE_ID = os.environ["FB_PAGE_ID"]
TOKEN = os.environ["FB_PAGE_ACCESS_TOKEN"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]
FOOTBALL_API_KEY = os.environ["FOOTBALL_DATA_API_KEY"]

# Top 5 leagues + European competitions + extra European leagues
LEAGUE_CODES = ["CL", "EL", "PL", "PD", "BL1", "SA", "FL1", "DED", "PPL"]

LEAGUE_NAMES = {
    "CL": "UEFA Champions League",
    "EL": "UEFA Europa League",
    "PL": "Premier League",
    "PD": "La Liga",
    "BL1": "Bundesliga",
    "SA": "Serie A",
    "FL1": "Ligue 1",
    "DED": "Eredivisie",
    "PPL": "Primeira Liga",
}

EUROPEAN_CODES = {"CL", "EL"}

RSS_FEEDS = [
    ("BBC Football", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports Football", "https://www.skysports.com/rss/11095"),
    ("ESPN Soccer", "https://www.espn.com/espn/rss/soccer/news"),
]

HISTORY_FILE = "history.json"

# ---------- State ----------
if os.path.exists(HISTORY_FILE):
    try:
        with open(HISTORY_FILE, "r") as f:
            state = json.load(f)
    except Exception:
        state = {}
else:
    state = {}

posted = state.get("posted", [])
last_index = state.get("last_index", 0)


def save_history():
    global posted, last_index
    posted = posted[-200:]
    with open(HISTORY_FILE, "w") as f:
        json.dump({"posted": posted, "last_index": last_index}, f, indent=2)
    print("Saved history.json")


# ---------- Fonts ----------
def load_fonts():
    try:
        big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 64)
        med = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 42)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 30)
        tiny = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 24)
        return big, med, small, tiny
    except Exception:
        f = ImageFont.load_default()
        return f, f, f, f


# ---------- Gemini with auto-model discovery + retries ----------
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
                    timeout=30,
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
def upload_photo_bytes(img_bytes, filename="post.png"):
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


def upload_photo_url(image_url):
    try:
        res = requests.post(
            f"https://graph.facebook.com/v21.0/{PAGE_ID}/photos",
            data={"url": image_url, "published": "false", "access_token": TOKEN},
            timeout=60,
        )
        print("Photo URL upload:", res.status_code)
        if res.status_code == 200:
            return res.json().get("id")
        print(res.text[:300])
    except Exception as e:
        print("Photo URL failed:", e)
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


def make_match_graphic(league_name, home, away, score_line, status_label, home_crest, away_crest, subtitle=""):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (15, 32, 39))
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()

    draw.text((W / 2, 60), league_name.upper()[:42], fill=(120, 220, 180), font=small, anchor="mm")
    draw.text((W / 2, 300), score_line, fill=(255, 255, 255), font=big, anchor="mm")
    draw.text((290, 420), home[:18], fill=(255, 255, 255), font=med, anchor="mm")
    draw.text((910, 420), away[:18], fill=(255, 255, 255), font=med, anchor="mm")
    draw.text((W / 2, 520), status_label, fill=(150, 200, 180), font=small, anchor="mm")
    if subtitle:
        draw.text((W / 2, 580), subtitle[:70], fill=(200, 210, 220), font=tiny, anchor="mm")

    def paste_crest(url, pos, size=160):
        if not url:
            return
        try:
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            crest = Image.open(io.BytesIO(r.content)).convert("RGBA")
            crest.thumbnail((size, size))
            img.paste(crest, pos, crest)
        except Exception as e:
            print("Crest failed:", e)

    paste_crest(home_crest, (130, 150))
    paste_crest(away_crest, (W - 130 - 160, 150))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_text_card(top_label, title, body_lines):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (18, 24, 38))
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()

    draw.text((W / 2, 70), top_label.upper()[:48], fill=(120, 220, 180), font=small, anchor="mm")
    y = 180
    for ln in wrap_text(title, 30, 3):
        draw.text((W / 2, y), ln, fill=(255, 255, 255), font=med, anchor="mm")
        y += 58

    y += 30
    for ln in body_lines:
        draw.text((W / 2, y), ln, fill=(210, 220, 230), font=small, anchor="mm")
        y += 48

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_table_graphic(league_name, rows):
    W, H = 1200, 680
    img = Image.new("RGB", (W, H), (16, 26, 38))
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()

    draw.text((W / 2, 55), f"{league_name.upper()} STANDINGS"[:45], fill=(120, 220, 180), font=small, anchor="mm")
    headers = ["#", "Team", "P", "W", "D", "L", "GD", "Pts"]
    xs = [90, 230, 760, 830, 900, 970, 1050, 1130]
    for h, x in zip(headers, xs):
        draw.text((x, 120), h, fill=(160, 190, 200), font=tiny, anchor="mm")

    y = 170
    for idx, r in enumerate(rows[:6], start=1):
        draw.text((xs[0], y), str(idx), fill=(255, 255, 255), font=tiny, anchor="mm")
        draw.text((150, y), r["team"][:24], fill=(255, 255, 255), font=tiny, anchor="lm")
        for val, x in zip(
            [r["played"], r["won"], r["draw"], r["lost"], r["gd"], r["pts"]],
            xs[2:],
        ):
            draw.text((x, y), str(val), fill=(255, 255, 255), font=tiny, anchor="mm")
        y += 68

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------- Football Data ----------
def fetch_all_matches():
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    matches = []
    for code in LEAGUE_CODES:
        try:
            r = requests.get(
                f"https://api.football-data.org/v4/competitions/{code}/matches",
                headers=headers,
                timeout=20,
            )
            print(f"{code} matches API:", r.status_code)
            if r.status_code == 200:
                data = r.json()
                comp_name = data.get("competition", {}).get("name", LEAGUE_NAMES.get(code, code))
                for m in data.get("matches", []):
                    m["_league_code"] = code
                    m["_league_name"] = comp_name
                    matches.append(m)
            time.sleep(1.2)  # stay under 10 requests/minute free limit
        except Exception as e:
            print(f"{code} match fetch failed:", e)
    return matches


def match_status_label(status):
    return {
        "FINISHED": "FULL TIME",
        "IN_PLAY": "LIVE",
        "PAUSED": "HALF TIME",
        "SCHEDULED": "UPCOMING",
        "TIMED": "UPCOMING",
    }.get(status, status)


def match_key(m):
    ft = m.get("score", {}).get("fullTime", {})
    return f"match_{m['id']}_{m['status']}_{ft.get('home')}_{ft.get('away')}"


# ---------- Content Pillars ----------
def try_live_match(matches):
    live = [
        m for m in matches
        if m.get("status") in ("LIVE", "IN_PLAY", "PAUSED") and match_key(m) not in posted
    ]
    if not live:
        return False

    live.sort(
        key=lambda m: (m.get("_league_code") in EUROPEAN_CODES, m.get("utcDate", "")),
        reverse=True,
    )
    m = live[0]

    home = m["homeTeam"]["name"]
    away = m["awayTeam"]["name"]
    ft = m.get("score", {}).get("fullTime", {})
    hs, as_ = ft.get("home"), ft.get("away")
    score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "LIVE"
    status_label = match_status_label(m["status"])
    comp = m.get("_league_name", "Football")

    msg = ask_gemini(
        f"Write a short live match update for Facebook.\n"
        f"League: {comp}\nMatch: {home} vs {away}\nStatus: {status_label}\nScore: {score_line}\n"
        f"Include 2-3 emojis and 2 hashtags. Under 220 characters. Return ONLY post text."
    )
    img = make_match_graphic(
        comp, home, away, score_line, status_label,
        m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
        subtitle="LIVE MATCH UPDATE",
    )
    pid = upload_photo_bytes(img)
    if publish_post(msg, pid):
        posted.append(match_key(m))
        return True
    return False


def try_post_match(matches):
    now = datetime.now(timezone.utc)
    finished = []
    for m in matches:
        if m.get("status") != "FINISHED":
            continue
        d = m.get("utcDate")
        if not d:
            continue
        dt = datetime.fromisoformat(d.replace("Z", "+00:00"))
        if now - timedelta(days=2) <= dt <= now and f"post_{m['id']}" not in posted:
            finished.append((dt, m))

    if not finished:
        return False

    finished.sort(
        key=lambda x: (x[1].get("_league_code") in EUROPEAN_CODES, x[0].timestamp()),
        reverse=True,
    )
    _, m = finished[0]

    home = m["homeTeam"]["name"]
    away = m["awayTeam"]["name"]
    ft = m.get("score", {}).get("fullTime", {})
    hs, as_ = ft.get("home"), ft.get("away")
    comp = m.get("_league_name", "League")
    score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "FT"

    msg = ask_gemini(
        f"Write a Facebook POST-MATCH SUMMARY post.\n"
        f"League: {comp}\nResult: {home} {score_line} {away}\n"
        f"Give a short tactical takeaway (game attitude: who controlled tempo, pressing, key turning point).\n"
        f"Use 2-3 emojis and 2 hashtags. Under 240 characters. Return ONLY post text."
    )
    img = make_match_graphic(
        comp, home, away, score_line, "FULL TIME",
        m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
        subtitle="Post-Match Summary & Analysis",
    )
    pid = upload_photo_bytes(img)
    if publish_post(msg, pid):
        posted.append(f"post_{m['id']}")
        return True
    return False


def try_pre_match_prediction(matches):
    now = datetime.now(timezone.utc)
    upcoming = []
    for m in matches:
        if m.get("status") not in ("SCHEDULED", "TIMED"):
            continue
        d = m.get("utcDate")
        if not d:
            continue
        dt = datetime.fromisoformat(d.replace("Z", "+00:00"))
        if now <= dt <= now + timedelta(days=5) and match_key(m) not in posted:
            upcoming.append((dt, m))

    if not upcoming:
        return False

    upcoming.sort(
        key=lambda x: (x[1].get("_league_code") in EUROPEAN_CODES, -x[0].timestamp()),
        reverse=True,
    )
    _, m = upcoming[0]

    home = m["homeTeam"]["name"]
    away = m["awayTeam"]["name"]
    comp = m.get("_league_name", "League")
    kickoff = m.get("utcDate", "")

    msg = ask_gemini(
        f"Create a Facebook PRE-MATCH PREVIEW & PREDICTION post.\n"
        f"League: {comp}\nMatch: {home} vs {away}\nKickoff UTC: {kickoff}\n"
        f"Include: a bold score prediction (e.g. 2-1), who is favourite, and a short line about tactical game attitude/pressing style.\n"
        f"Use 2-3 emojis and 2 hashtags. Under 240 characters. Return ONLY post text."
    )
    img = make_match_graphic(
        comp, home, away, "VS", "PRE-MATCH PREVIEW",
        m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
        subtitle="Prediction + Tactical Preview",
    )
    pid = upload_photo_bytes(img)
    if publish_post(msg, pid):
        posted.append(f"pre_{m['id']}")
        return True
    return False


def try_news_quotes_transfers():
    candidates = []
    keyword_re = re.compile(
        r"(interview|says|said|admits|reveals|boss|coach|manager|transfer|sign|loan|injur|return|rumou?r|target|confirms)",
        re.I,
    )
    for source_name, feed_url in RSS_FEEDS:
        try:
            r = requests.get(feed_url, timeout=20)
            r.raise_for_status()
            root = ET.fromstring(r.content)
            for item in root.findall("./channel/item"):
                title = (item.findtext("title") or "").strip()
                desc_raw = (item.findtext("description") or "").strip()
                desc = re.sub(r"<[^>]+>", "", desc_raw)[:500]
                link = (item.findtext("link") or "").strip()
                if not title or not link:
                    continue
                if not keyword_re.search(title + " " + desc):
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
                if not image and desc_raw:
                    mm = re.search(r'<img[^>]+src="([^"]+)"', desc_raw)
                    if mm:
                        image = mm.group(1)

                candidates.append({
                    "source": source_name,
                    "title": title,
                    "desc": desc,
                    "link": link,
                    "image": image,
                })
        except Exception as e:
            print(f"RSS failed ({source_name}):", e)

    chosen = None
    for c in candidates:
        if f"news_{c['link']}" not in posted:
            chosen = c
            break

    if not chosen:
        return False

    print("Selected News/Quote:", chosen["title"])
    msg = ask_gemini(
        f"Write an engaging Facebook post based on this football news / interview / transfer update.\n"
        f"Source: {chosen['source']}\nHeadline: {chosen['title']}\nDetails: {chosen['desc']}\n"
        f"Rewrite in your own words, focus on quotes/transfer/tactical attitude.\n"
        f"Use 2-3 emojis and 2 hashtags. Under 230 characters. Return ONLY post text."
    )
    pid = None
    if chosen["image"]:
        pid = upload_photo_url(chosen["image"])
    if not pid:
        img = make_text_card(
            f"{chosen['source']} • NEWS / QUOTE",
            chosen["title"],
            wrap_text(chosen["desc"], 58, 3),
        )
        pid = upload_photo_bytes(img)
    if publish_post(msg, pid):
        posted.append(f"news_{chosen['link']}")
        return True
    return False


def try_standings():
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    standings_codes = ["CL", "PL", "PD", "BL1", "SA", "FL1", "DED", "PPL"]
    code = standings_codes[datetime.now(timezone.utc).timetuple().tm_yday % len(standings_codes)]
    table_key = f"table_{code}_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if table_key in posted:
        return False
    try:
        r = requests.get(
            f"https://api.football-data.org/v4/competitions/{code}/standings",
            headers=headers,
            timeout=20,
        )
        print(f"Standings {code} API:", r.status_code)
        if r.status_code != 200:
            return False
        data = r.json()
        total = None
        for st in data.get("standings", []):
            if st.get("type") == "TOTAL":
                total = st.get("table", [])
                break
        if not total:
            return False
        rows = []
        for row in total[:6]:
            rows.append({
                "team": row["team"]["name"],
                "played": row["playedGames"],
                "won": row["won"],
                "draw": row["draw"],
                "lost": row["lost"],
                "gd": row["goalDifference"],
                "pts": row["points"],
            })
        league_name = LEAGUE_NAMES.get(code, code)
        top_team = rows[0]["team"]
        second = rows[1]["team"] if len(rows) > 1 else ""

        msg = ask_gemini(
            f"Write a short Facebook post about the {league_name} table.\n"
            f"Leader: {top_team} ({rows[0]['pts']} pts). Second: {second}.\n"
            f"Mention the title race / European qualification attitude briefly.\n"
            f"Use 2-3 emojis and 2 hashtags. Under 220 characters. Return ONLY post text."
        )
        img = make_table_graphic(league_name, rows)
        pid = upload_photo_bytes(img)
        if publish_post(msg, pid):
            posted.append(table_key)
            return True
    except Exception as e:
        print("Standings failed:", e)
    return False


def try_fact_or_attitude():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"fact_{today}"
    if key in posted:
        return False

    msg = ask_gemini(
        "Write an interesting Facebook post for football fans about tactical 'game attitude' or a fascinating football fact.\n"
        "Themes: gegenpressing, false 9, tiki-taka, high line, set-piece psychology, iconic comeback mentality.\n"
        "Include a short title + 2 sentences + 2-3 emojis + 2 hashtags. Under 230 characters. Return ONLY post text."
    )
    lines = wrap_text(msg, 55, 4)
    img = make_text_card("FOOTBALL INSIGHT • GAME ATTITUDE", "Tactical / Fact of the Day", lines)
    pid = upload_photo_bytes(img)
    if publish_post(msg, pid):
        posted.append(key)
        return True
    return False


# ---------- Main rotation ----------
def main():
    global last_index
    matches = fetch_all_matches()

    generators = [
        ("live", lambda: try_live_match(matches)),
        ("post_match", lambda: try_post_match(matches)),
        ("pre_match", lambda: try_pre_match_prediction(matches)),
        ("news_quote", try_news_quotes_transfers),
        ("standings", try_standings),
        ("fact_attitude", try_fact_or_attitude),
    ]

    n = len(generators)
    for offset in range(n):
        idx = (last_index + offset) % n
        name, fn = generators[idx]
        print(f"Trying pillar: {name}")
        try:
            if fn():
                last_index = (idx + 1) % n
                save_history()
                print(f"Posted using pillar: {name}")
                return
        except Exception as e:
            print(f"Pillar {name} failed:", e)
            traceback.print_exc()

    print("No pillar produced a post this run.")


if __name__ == "__main__":
    main()
