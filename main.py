import os
import io
import json
import re
import random
import time
import hashlib
import traceback
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

PAGE_ID = os.environ["FB_PAGE_ID"]
TOKEN = os.environ["FB_PAGE_ACCESS_TOKEN"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]
FOOTBALL_API_KEY = os.environ["FOOTBALL_DATA_API_KEY"]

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
    # keep unique and bounded
    seen = set()
    clean = []
    for item in posted:
        if item not in seen:
            seen.add(item)
            clean.append(item)
    posted = clean[-400:]
    with open(HISTORY_FILE, "w") as f:
        json.dump({"posted": posted, "last_index": last_index}, f, indent=2)
    print(f"Saved history.json ({len(posted)} entries)")


def normalize_link(url):
    if not url:
        return ""
    try:
        p = urllib.parse.urlsplit(url.strip())
        path = p.path.rstrip("/")
        return f"{p.scheme.lower()}://{p.netloc.lower()}{path}"
    except Exception:
        return url.strip().lower()


def normalize_text(text):
    if not text:
        return ""
    t = re.sub(r"[^a-z0-9 ]+", " ", text.lower())
    return re.sub(r"\s+", " ", t).strip()


def title_hash(title):
    return hashlib.md5(normalize_text(title).encode("utf-8")).hexdigest()[:12]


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


# ---------- Gemini with auto model discovery + retries ----------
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
def get_recent_fb_messages(limit=10):
    try:
        r = requests.get(
            f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed",
            params={
                "fields": "id,message,created_time",
                "limit": limit,
                "access_token": TOKEN,
            },
            timeout=20,
        )
        if r.status_code == 200:
            return [p.get("message", "") for p in r.json().get("data", []) if p.get("message")]
        print("Recent FB fetch status:", r.status_code, r.text[:200])
    except Exception as e:
        print("Recent FB fetch failed:", e)
    return []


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
    # Extra last-line duplicate guard directly against recent FB posts
    recent = get_recent_fb_messages(10)
    norm_new = normalize_text(message)
    for old in recent:
        if norm_new and norm_new == normalize_text(old):
            print("Duplicate message already on Facebook — skipping publish.")
            return False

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


# ---------- External Free Visual Helpers ----------
def get_real_player_photo(player_name):
    try:
        url = f"https://www.thesportsdb.com/api/v1/json/3/searchplayers.php?p={urllib.parse.quote(player_name)}"
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            players = r.json().get("player") or []
            for p in players:
                for field in ("strCutout", "strRender", "strThumb"):
                    img_url = p.get(field)
                    if img_url:
                        ir = requests.get(img_url, timeout=20)
                        if ir.status_code == 200:
                            return Image.open(io.BytesIO(ir.content)).convert("RGBA"), p
    except Exception as e:
        print("TheSportsDB player photo failed:", e)
    return None, None


def get_real_team_banner(team_name):
    try:
        url = f"https://www.thesportsdb.com/api/v1/json/3/searchteams.php?t={urllib.parse.quote(team_name)}"
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            teams = r.json().get("teams") or []
            if teams:
                t = teams[0]
                for field in ("strStadiumThumb", "strFanart1", "strTeamFanart1", "strTeamBadge"):
                    img_url = t.get(field)
                    if img_url:
                        ir = requests.get(img_url, timeout=20)
                        if ir.status_code == 200:
                            return Image.open(io.BytesIO(ir.content)).convert("RGB"), t
    except Exception as e:
        print("TheSportsDB team banner failed:", e)
    return None, None


def generate_crazy_ai_image(prompt):
    try:
        encoded = urllib.parse.quote(prompt)
        seed = random.randint(1, 999999)
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=1200&height=630&nologo=true&seed={seed}"
        r = requests.get(url, timeout=60)
        if r.status_code == 200 and len(r.content) > 5000:
            return Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception as e:
        print("Pollinations image failed:", e)
    return None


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
    return to_png_bytes(img)


def make_text_card(top_label, title, body_lines, bg_img=None):
    W, H = 1200, 630
    if bg_img:
        img = ImageOps.fit(bg_img, (W, H), method=Image.Resampling.LANCZOS)
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 160))
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    else:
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
        draw.text((W / 2, y), ln, fill=(220, 230, 240), font=small, anchor="mm")
        y += 48
    return to_png_bytes(img)


def make_news_card(source_name, title, body_lines, bg_bytes=None):
    W, H = 1200, 630
    if bg_bytes:
        try:
            bg = Image.open(io.BytesIO(bg_bytes)).convert("RGB")
            img = ImageOps.fit(bg, (W, H), method=Image.Resampling.LANCZOS)
            overlay = Image.new("RGBA", (W, H), (0, 0, 0, 165))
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
    return to_png_bytes(img)


def make_player_graphic(player_name, team_name, league_name, goals, assists, photo_img=None):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (18, 22, 34))
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()

    draw.rectangle([0, 0, 20, H], fill=(0, 200, 120))
    draw.text((60, 70), f"{league_name.upper()} • PLAYER SPOTLIGHT"[:46], fill=(120, 220, 180), font=small, anchor="lm")
    draw.text((60, 190), player_name[:24], fill=(255, 255, 255), font=big, anchor="lm")
    draw.text((60, 280), f"Club: {team_name}"[:36], fill=(200, 220, 230), font=med, anchor="lm")
    draw.text((60, 390), f"⚽ Goals: {goals}   🎯 Assists: {assists}", fill=(255, 220, 100), font=med, anchor="lm")
    draw.text((60, 510), "The Goal Post • Automated Football Update", fill=(140, 160, 180), font=tiny, anchor="lm")

    if photo_img:
        try:
            p = photo_img.copy()
            p.thumbnail((460, 560))
            x = W - p.width - 50
            y = (H - p.height) // 2
            img.paste(p, (x, y), p)
        except Exception as e:
            print("Player paste failed:", e)
    return to_png_bytes(img)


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
            time.sleep(1.1)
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
        if m.get("status") in ("LIVE", "IN_PLAY", "PAUSED")
    ]
    if not live:
        return False

    live.sort(
        key=lambda m: (m.get("_league_code") in EUROPEAN_CODES, m.get("utcDate", "")),
        reverse=True,
    )

    for m in live:
        ft = m.get("score", {}).get("fullTime", {})
        hs, as_ = ft.get("home"), ft.get("away")
        state_key = f"live_{m['id']}_{m['status']}_{hs}_{as_}"

        if state_key in posted:
            continue

        home = m["homeTeam"]["name"]
        away = m["awayTeam"]["name"]
        score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "LIVE"
        status_label = match_status_label(m["status"])
        comp = m.get("_league_name", "Football")

        print(f"Live change detected: {home} {score_line} {away} [{status_label}]")

        msg = ask_gemini(
            f"Write a short live match update for Facebook.\n"
            f"League: {comp}\nMatch: {home} vs {away}\n"
            f"Status: {status_label}\nScore: {score_line}\n"
            f"Include 2-3 emojis and 2 hashtags. Under 220 characters. "
            f"Return ONLY post text."
        )
        img = make_match_graphic(
            comp, home, away, score_line, status_label,
            m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
            subtitle="LIVE MATCH UPDATE",
        )
        pid = upload_photo_bytes(img)
        if publish_post(msg, pid):
            posted.append(state_key)
            return True
        return False

    print("Live matches found, but no new score/status changes.")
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
        key = f"post_{m['id']}"
        if now - timedelta(days=2) <= dt <= now and key not in posted:
            finished.append((dt, m, key))

    if not finished:
        return False

    finished.sort(
        key=lambda x: (x[1].get("_league_code") in EUROPEAN_CODES, x[0].timestamp()),
        reverse=True,
    )
    _, m, key = finished[0]

    home = m["homeTeam"]["name"]
    away = m["awayTeam"]["name"]
    ft = m.get("score", {}).get("fullTime", {})
    hs, as_ = ft.get("home"), ft.get("away")
    comp = m.get("_league_name", "League")
    score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "FT"

    msg = ask_gemini(
        f"Write a Facebook POST-MATCH SUMMARY post.\n"
        f"League: {comp}\nResult: {home} {score_line} {away}\n"
        f"Give a short tactical takeaway (game attitude: tempo, pressing, key turning point).\n"
        f"Use 2-3 emojis and 2 hashtags. Under 240 characters. Return ONLY post text."
    )
    img = make_match_graphic(
        comp, home, away, score_line, "FULL TIME",
        m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
        subtitle="Post-Match Summary & Analysis",
    )
    pid = upload_photo_bytes(img)
    if publish_post(msg, pid):
        posted.append(key)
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
        key = f"pre_{m['id']}"
        if now <= dt <= now + timedelta(days=5) and key not in posted:
            upcoming.append((dt, m, key))

    if not upcoming:
        return False

    upcoming.sort(
        key=lambda x: (x[1].get("_league_code") in EUROPEAN_CODES, -x[0].timestamp()),
        reverse=True,
    )
    _, m, key = upcoming[0]

    home = m["homeTeam"]["name"]
    away = m["awayTeam"]["name"]
    comp = m.get("_league_name", "League")
    kickoff = m.get("utcDate", "")

    msg = ask_gemini(
        f"Create a Facebook PRE-MATCH PREVIEW & PREDICTION post.\n"
        f"League: {comp}\nMatch: {home} vs {away}\nKickoff UTC: {kickoff}\n"
        f"Include a bold score prediction (e.g. 2-1), favourite, and tactical game attitude/pressing style.\n"
        f"Use 2-3 emojis and 2 hashtags. Under 240 characters. Return ONLY post text."
    )
    img = make_match_graphic(
        comp, home, away, "VS", "PRE-MATCH PREVIEW",
        m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
        subtitle="Prediction + Tactical Preview",
    )
    pid = upload_photo_bytes(img)
    if publish_post(msg, pid):
        posted.append(key)
        return True
    return False


def try_player_spotlight():
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1", "CL"])
    try:
        r = requests.get(
            f"https://api.football-data.org/v4/competitions/{code}/scorers?limit=10",
            headers=headers,
            timeout=20,
        )
        print(f"Scorers {code} API:", r.status_code)
        if r.status_code != 200:
            return False
        scorers = r.json().get("scorers", [])
        if not scorers:
            return False

        chosen = None
        for s in scorers:
            p_name = s["player"]["name"]
            key = f"player_{code}_{normalize_text(p_name)}_{s.get('goals')}_{s.get('assists')}"
            if key not in posted:
                chosen = (key, s)
                break

        if not chosen:
            return False

        key, s = chosen
        p_name = s["player"]["name"]
        team_name = s["team"]["name"]
        goals = s.get("goals", 0)
        assists = s.get("assists", 0)
        league_name = LEAGUE_NAMES.get(code, code)

        print(f"Player Spotlight: {p_name} ({team_name})")
        photo_img, _ = get_real_player_photo(p_name)

        if not photo_img:
            photo_img = generate_crazy_ai_image(
                f"dramatic action photo of a football striker resembling {p_name}, stadium lights, cinematic"
            )
            if photo_img:
                photo_img = photo_img.convert("RGBA")

        msg = ask_gemini(
            f"Write a hype Facebook post for this top scorer.\n"
            f"Player: {p_name}\nClub: {team_name}\nLeague: {league_name}\n"
            f"Goals: {goals}, Assists: {assists}\n"
            f"Include 2-3 emojis and 2 hashtags. Under 230 characters. Return ONLY post text."
        )
        img = make_player_graphic(p_name, team_name, league_name, goals, assists, photo_img)
        pid = upload_photo_bytes(img)
        if publish_post(msg, pid):
            posted.append(key)
            return True
    except Exception as e:
        print("Player spotlight failed:", e)
    return False


def try_crazy_football():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"crazy_{today}"
    if key in posted:
        return False

    msg = ask_gemini(
        """Create a WILD, FUNNY or CRAZY football Facebook post that fans will want to share.
Pick one vibe: bizarre football history, hilarious meme-like scenario, crazy hot take, or surreal match moment.
Include a punchy hook + 2 funny sentences + 3 emojis + 2 hashtags. Under 240 characters.
Return ONLY the post text."""
    )

    img_prompt = ask_gemini(
        f"Based on this crazy football post, write a short surreal funny image generation prompt (max 18 words):\n{msg}\nReturn ONLY the image prompt."
    )
    ai_img = generate_crazy_ai_image(img_prompt or "surreal funny football meme, dramatic stadium, crazy celebration, vibrant")
    if ai_img:
        img_bytes = make_text_card("CRAZY FOOTBALL 🤯", "Viral Football Moment", wrap_text(msg, 55, 4), bg_img=ai_img)
    else:
        img_bytes = make_text_card("CRAZY FOOTBALL 🤯", "Viral Football Moment", wrap_text(msg, 55, 4))

    pid = upload_photo_bytes(img_bytes, "crazy_post.png")
    if publish_post(msg, pid):
        posted.append(key)
        return True
    return False


def try_team_stadium_vibe():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"vibe_{today}"
    if key in posted:
        return False

    teams = ["Real Madrid", "Barcelona", "Manchester City", "Arsenal", "Bayern Munich", "Liverpool", "Inter Milan", "Paris Saint-Germain"]
    team_name = random.choice(teams)

    team_img, team_info = get_real_team_banner(team_name)
    stadium = (team_info or {}).get("strStadium") or "home stadium"
    if not team_img:
        team_img = generate_crazy_ai_image(f"epic night view of {team_name} football stadium packed with fans, flares, cinematic")

    msg = ask_gemini(
        f"Write a short Facebook post for football fans about the atmosphere and game attitude of {team_name} at {stadium}.\n"
        f"Include 2-3 emojis and 2 hashtags. Under 220 characters. Return ONLY post text."
    )
    img_bytes = make_text_card(f"{team_name.upper()} • STADIUM VIBE", f"{team_name} Atmosphere", wrap_text(msg, 55, 4), bg_img=team_img)
    pid = upload_photo_bytes(img_bytes, "team_vibe.png")
    if publish_post(msg, pid):
        posted.append(key)
        return True
    return False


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
                if not title or not link:
                    continue
                image = extract_image_from_item(item, desc_raw)
                norm_link = normalize_link(link)
                th = title_hash(title)
                candidates.append({
                    "source": source_name,
                    "title": title,
                    "desc": desc,
                    "link": link,
                    "norm_link": norm_link,
                    "title_hash": th,
                    "image": image,
                })
        except Exception as e:
            print(f"RSS failed ({source_name}):", e)

    if not candidates:
        return []

    fresh = [
        c for c in candidates
        if f"news_{c['norm_link']}" not in posted
        and f"title_{c['title_hash']}" not in posted
    ]
    return fresh


def try_publish_news():
    fresh = fetch_latest_news()
    if not fresh:
        print("No fresh news articles found.")
        return False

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

    img_bytes = download_image_bytes(chosen.get("image"))
    if img_bytes:
        card = make_news_card(
            chosen["source"],
            chosen["title"],
            wrap_text(chosen["desc"], 56, 3),
            bg_bytes=img_bytes,
        )
        pid = upload_photo_bytes(card, "news_photo.png")
    else:
        card = make_news_card(
            chosen["source"],
            chosen["title"],
            wrap_text(chosen["desc"], 56, 3),
            bg_bytes=None,
        )
        pid = upload_photo_bytes(card, "news_card.png")

    if publish_post(msg, pid):
        posted.append(f"news_{chosen['norm_link']}")
        posted.append(f"title_{chosen['title_hash']}")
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


def try_generic_football_update():
    now = datetime.now(timezone.utc)
    slot = now.hour // 6
    key = f"update_{now.strftime('%Y-%m-%d')}_{slot}"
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
    global last_index
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")

    # 1. External 2-minute live trigger
    if event_name == "repository_dispatch":
        print("Mode: live-check (repository_dispatch)")
        try:
            matches = fetch_all_matches()
            if try_live_match(matches):
                save_history()
                print("Posted: LIVE update")
            else:
                print("No live change — exiting silently.")
        except Exception as e:
            print("Live check failed:", e)
            traceback.print_exc()
        return

    # 2. Normal scheduled/manual full run
    print("Mode: scheduled/manual full run")
    matches = []
    try:
        matches = fetch_all_matches()
        if try_live_match(matches):
            save_history()
            print("Posted: LIVE update")
            return
    except Exception as e:
        print("Live pillar failed:", e)

    # 3. Prioritize automatic football news
    print("=== Trying automatic football news ===")
    try:
        if try_publish_news():
            save_history()
            print("Posted: News")
            return
    except Exception as e:
        print("News publish failed:", e)
        traceback.print_exc()

    # 4. Rotate through other rich content pillars
    generators = [
        ("post_match", lambda: try_post_match(matches)),
        ("pre_match", lambda: try_pre_match_prediction(matches)),
        ("player_spotlight", try_player_spotlight),
        ("crazy_football", try_crazy_football),
        ("team_vibe", try_team_stadium_vibe),
        ("standings", try_standings),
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

    # 5. Final fallback
    print("=== Fallback update ===")
    try:
        if try_generic_football_update():
            save_history()
            print("Posted: Fallback update")
            return
    except Exception as e:
        print("Fallback failed:", e)

    print("Nothing posted this run.")


if __name__ == "__main__":
    main()
