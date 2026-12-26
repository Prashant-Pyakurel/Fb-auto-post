import os
import io
import json
import re
import random
import time
import hashlib
import difflib
import traceback
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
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

LEAGUE_TAGS = {
    "CL": ["#UCL", "#ChampionsLeague"],
    "EL": ["#UEL", "#EuropaLeague"],
    "PL": ["#PremierLeague", "#EPL"],
    "PD": ["#LaLiga", "#LaLigaEA"],
    "BL1": ["#Bundesliga"],
    "SA": ["#SerieA"],
    "FL1": ["#Ligue1"],
    "DED": ["#Eredivisie"],
    "PPL": ["#PrimeiraLiga"],
}

UNDERSTAT_CODES = {
    "PL": "EPL",
    "PD": "La_liga",
    "BL1": "Bundesliga",
    "SA": "Serie_A",
    "FL1": "Ligue_1",
}

EUROPEAN_CODES = {"CL", "EL"}

NEWS_FEEDS = [
    ("BBC Football", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports Football", "https://www.skysports.com/rss/12040"),
    ("The Guardian Football", "https://www.theguardian.com/football/rss"),
    ("ESPN Soccer", "https://www.espn.com/espn/rss/soccer/news"),
    ("Football Italia", "https://www.football-italia.net/feed"),
    ("Football España", "https://www.football-espana.net/feed"),
    ("Get French Football News", "https://www.getfootballnewsfrance.com/feed"),
]

ANALYSIS_FEEDS = [
    ("Total Football Analysis", "https://totalfootballanalysis.com/feed"),
    ("Coaches' Voice", "https://www.coachesvoice.com/feed/"),
    ("These Football Times", "https://thesefootballtimes.co/feed/"),
]

HISTORY_FILE = "history.json"

GLOBAL_HASHTAGS = [
    "#Football", "#Soccer", "#TheGoalPost", "#TransferNews",
    "#ChampionsLeague", "#PremierLeague", "#LaLiga",
    "#SerieA", "#Bundesliga", "#Ligue1", "#UCL", "#FootballNews",
]

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "is", "are", "was", "were", "be", "been", "it", "this",
    "that", "as", "by", "from", "has", "have", "had", "will", "would",
    "can", "could", "after", "before", "about", "into", "over", "more",
    "most", "very", "just", "also", "new", "now", "today", "his", "her",
    "their", "they", "them", "he", "she", "we", "you", "your", "our",
    "said", "says", "one", "two", "three", "first", "last", "next",
}

GENERIC_ENTITIES = {
    "premier league", "la liga", "serie a", "bundesliga", "ligue 1",
    "champions league", "europa league", "world cup", "transfer news",
    "football news", "breaking news", "full time", "live update",
    "manchester", "united", "city", "real", "atletico", "inter",
    "milan", "paris", "bayern", "arsenal", "chelsea", "liverpool",
    "tottenham", "barcelona", "madrid", "juventus", "napoli", "roma",
}

DEFAULT_STATE = {
    "posted": [],
    "last_index": 0,
    "recent_captions": [],
    "recent_meta": [],
    "last_news_ts": 0,
    "last_post_ts": 0,
}

if os.path.exists(HISTORY_FILE):
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            raw_state = json.load(f)
    except Exception:
        raw_state = {}
else:
    raw_state = {}

if isinstance(raw_state, list):
    state = dict(DEFAULT_STATE)
    state["posted"] = raw_state
elif isinstance(raw_state, dict):
    state = dict(DEFAULT_STATE)
    state.update(raw_state)
else:
    state = dict(DEFAULT_STATE)

posted = state.get("posted", [])
last_index = state.get("last_index", 0)
recent_captions = state.get("recent_captions", [])
recent_meta = state.get("recent_meta", [])
last_news_ts = state.get("last_news_ts", 0)
last_post_ts = state.get("last_post_ts", 0)

_fb_recent_cache = None
_rss_cache = None
_standings_cache = {}


def save_history():
    global posted, last_index, recent_captions, recent_meta, last_news_ts, last_post_ts
    seen = set()
    clean = []
    for item in posted:
        if item not in seen:
            seen.add(item)
            clean.append(item)
    posted = clean[-700:]
    recent_captions = recent_captions[-100:]
    recent_meta = recent_meta[-150:]

    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {
                "posted": posted,
                "last_index": last_index,
                "recent_captions": recent_captions,
                "recent_meta": recent_meta,
                "last_news_ts": last_news_ts,
                "last_post_ts": last_post_ts,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    print(f"Saved history.json (posted={len(posted)}, meta={len(recent_meta)})")


def can_post(min_gap_seconds):
    if os.environ.get("GITHUB_EVENT_NAME", "") == "workflow_dispatch":
        return True
    if not last_post_ts:
        return True
    elapsed = time.time() - float(last_post_ts)
    if elapsed < min_gap_seconds:
        print(f"Throttled: last post {int(elapsed)}s ago (need {min_gap_seconds}s).")
        return False
    return True


def normalize_text(text):
    if not text:
        return ""
    t = text.lower()
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"#[a-z0-9_]+", " ", t)
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def normalize_link(url):
    if not url:
        return ""
    try:
        p = urllib.parse.urlsplit(url.strip())
        path = p.path.rstrip("/")
        return f"{p.scheme.lower()}://{p.netloc.lower()}{path}"
    except Exception:
        return url.strip().lower()


def token_set(text):
    words = re.findall(r"[a-z0-9]+", normalize_text(text))
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def extract_entities(text):
    if not text:
        return set()
    raw = re.findall(r"\b(?:[A-Z][a-zA-Z0-9'\-]+(?:\s+[A-Z][a-zA-Z0-9'\-]+)*)", text)
    ents = set()
    for r in raw:
        low = r.lower().strip()
        if low in GENERIC_ENTITIES or len(low) < 3:
            continue
        ents.add(low)
    return ents


def jaccard(a_set, b_set):
    if not a_set or not b_set:
        return 0.0
    inter = len(a_set & b_set)
    union = len(a_set | b_set)
    return inter / union if union else 0.0


def is_similar_text(a, b, seq_threshold=0.78, jaccard_threshold=0.60):
    na = normalize_text(a)
    nb = normalize_text(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if len(na) > 40 and (na in nb or nb in na):
        return True
    sa = token_set(na)
    sb = token_set(nb)
    if jaccard(sa, sb) >= jaccard_threshold:
        return True
    if sa and sb:
        containment = len(sa & sb) / min(len(sa), len(sb))
        if containment >= 0.78 and len(sa & sb) >= 5:
            return True
    ratio = difflib.SequenceMatcher(None, na[:600], nb[:600]).ratio()
    return ratio >= seq_threshold


def story_signature(title, desc=""):
    tokens = sorted(token_set(title + " " + desc[:160]))
    sig = " ".join(tokens[:14])
    return hashlib.md5(sig.encode("utf-8")).hexdigest()[:14]


def entity_pair_duplicate(entities_a, entities_b):
    common = entities_a & entities_b
    specific = {e for e in common if e not in GENERIC_ENTITIES}
    return len(specific) >= 2


def ensure_hashtags(message, extra_tags=None, min_tags=6, max_tags=10):
    extra_tags = extra_tags or []
    existing = re.findall(r"#[A-Za-z0-9_]+", message)
    seen = set()
    ordered = []
    for tag in existing + extra_tags + GLOBAL_HASHTAGS:
        if not tag.startswith("#"):
            tag = "#" + tag
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(tag)
        if len(ordered) >= max_tags:
            break
    fallbacks = ["#Football", "#Soccer", "#TheGoalPost", "#FootballNews", "#MatchDay", "#TransferNews"]
    for tag in fallbacks:
        if len(ordered) >= min_tags:
            break
        if tag.lower() not in seen:
            seen.add(tag.lower())
            ordered.append(tag)
    existing_lower = {x.lower() for x in existing}
    missing = [t for t in ordered if t.lower() not in existing_lower]
    if missing:
        message = message.rstrip() + "\n\n" + " ".join(missing)
    return message.strip()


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


_models_cache = None


def get_gemini_models():
    global _models_cache
    if _models_cache:
        return _models_cache
    fallback = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.0-flash-lite", "gemini-1.5-flash"]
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


def ask_gemini(prompt, temperature=0.75, max_tokens=1024):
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
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": temperature,
                            "maxOutputTokens": max_tokens,
                        },
                    },
                    timeout=45,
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


def get_recent_fb_posts(limit=40, force=False):
    global _fb_recent_cache
    if _fb_recent_cache is not None and not force:
        return _fb_recent_cache
    try:
        r = requests.get(
            f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed",
            params={"fields": "id,message,created_time", "limit": limit, "access_token": TOKEN},
            timeout=25,
        )
        if r.status_code == 200:
            data = r.json().get("data", [])
            _fb_recent_cache = [p for p in data if p.get("message")]
            return _fb_recent_cache
        print("Recent FB fetch status:", r.status_code, r.text[:200])
    except Exception as e:
        print("Recent FB fetch failed:", e)
    _fb_recent_cache = []
    return []


def is_duplicate_caption(message, strict=True):
    if not message or len(normalize_text(message)) < 20:
        return False
    for old in recent_captions[-100:]:
        if strict:
            if is_similar_text(message, old, seq_threshold=0.76, jaccard_threshold=0.55):
                print("Duplicate against stored caption.")
                return True
        else:
            if is_similar_text(message, old, seq_threshold=0.93, jaccard_threshold=0.85):
                print("Near-exact duplicate against stored caption.")
                return True
    for post in get_recent_fb_posts(40):
        old_msg = post.get("message", "")
        if strict:
            if is_similar_text(message, old_msg, seq_threshold=0.76, jaccard_threshold=0.55):
                print("Duplicate against recent FB post.")
                return True
        else:
            if is_similar_text(message, old_msg, seq_threshold=0.93, jaccard_threshold=0.85):
                print("Near-exact duplicate against recent FB post.")
                return True
    return False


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
    except Exception as e:
        print("Image download failed:", e)
    return None


def raw_to_png_bytes(raw):
    if not raw:
        return None
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()
    except Exception as e:
        print("Image convert failed:", e)
        return None


def publish_post(message, photo_ids=None):
    global _fb_recent_cache, last_post_ts
    payload = {"message": message, "access_token": TOKEN}
    if photo_ids:
        if isinstance(photo_ids, str):
            photo_ids = [photo_ids]
        for i, pid in enumerate(photo_ids[:10]):
            payload[f"attached_media[{i}]"] = json.dumps({"media_fbid": pid})
    res = requests.post(
        f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed",
        data=payload,
        timeout=30,
    )
    print("Publish status:", res.status_code)
    print("Publish response:", res.text[:300])
    if res.status_code == 200:
        recent_captions.append(message)
        last_post_ts = time.time()
        _fb_recent_cache = None
        return True
    return False


def publish_with_images(message, images):
    photo_ids = []
    for img_bytes, fname in images:
        if not img_bytes:
            continue
        pid = upload_photo_bytes(img_bytes, fname)
        if pid:
            photo_ids.append(pid)
    return publish_post(message, photo_ids if photo_ids else None)


def generate_ai_image_bytes(prompt, width=1200, height=800):
    try:
        encoded = urllib.parse.quote(prompt)
        seed = random.randint(1, 9999999)
        url = f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&nologo=true&seed={seed}"
        r = requests.get(url, timeout=70)
        if r.status_code == 200 and len(r.content) > 5000:
            return raw_to_png_bytes(r.content)
    except Exception as e:
        print("Pollinations image failed:", e)
    return None


def get_ai_action_bytes(home, away, comp):
    prompt = (
        f"Cinematic realistic sports photo of football match action between {home} and {away} in {comp}, "
        f"players battling for the ball on pitch, packed stadium crowd blurred background, floodlights, "
        f"dynamic motion, realistic sports photography, high detail"
    )
    return generate_ai_image_bytes(prompt, 1200, 800)


def get_ai_stadium_bytes(team_name, context=""):
    team = team_name or "top European football"
    prompt = (
        f"Realistic wide shot of {team} football stadium at night, packed crowd with flags and flares, "
        f"electric atmosphere, floodlights, {context}, cinematic sports photography"
    )
    return generate_ai_image_bytes(prompt, 1200, 800)


def get_ai_tactical_bytes(context):
    prompt = (
        f"Realistic photo of football tactical coaching board with magnets and arrows in dressing room, "
        f"coach pointing, players listening, {context}, sports photography"
    )
    return generate_ai_image_bytes(prompt, 1200, 800)


def get_ai_press_bytes(context):
    prompt = (
        f"Realistic photo of football manager press conference, microphones on table, tactical board behind, "
        f"reporters, media room, {context}, sports photography"
    )
    return generate_ai_image_bytes(prompt, 1200, 800)


def get_ai_transfer_bytes(context):
    prompt = (
        f"Realistic photo of football transfer announcement, player holding club jersey at stadium, "
        f"cameras flashing, crowd in background, {context}, sports photography"
    )
    return generate_ai_image_bytes(prompt, 1200, 800)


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


def get_real_player_image_bytes(player_name):
    im, _ = get_real_player_photo(player_name)
    if im:
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="PNG")
        return buf.getvalue()
    return None


def get_real_team_images(team_name):
    urls = []
    team_info = {}
    try:
        url = f"https://www.thesportsdb.com/api/v1/json/3/searchteams.php?t={urllib.parse.quote(team_name)}"
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            teams = r.json().get("teams") or []
            if teams:
                t = teams[0]
                team_info = t
                for field in ("strStadiumThumb", "strFanart1", "strTeamFanart1", "strTeamBadge"):
                    u = t.get(field)
                    if u:
                        urls.append(u)
    except Exception as e:
        print("TheSportsDB team fetch failed:", e)
    images = []
    for u in urls[:2]:
        raw = download_image_bytes(u)
        b = raw_to_png_bytes(raw)
        if b:
            images.append(b)
    return images, team_info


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


def make_news_card(source_name, title, body_lines, bg_bytes=None, label="BREAKING FOOTBALL NEWS"):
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
    draw.text((70, 65), f"{source_name.upper()} • {label}"[:56], fill=(120, 230, 180), font=small, anchor="lm")
    y = 165
    for ln in wrap_text(title, 30, 3):
        draw.text((W / 2, y), ln, fill=(255, 255, 255), font=med, anchor="mm")
        y += 58
    y += 25
    for ln in body_lines:
        draw.text((W / 2, y), ln, fill=(225, 232, 240), font=small, anchor="mm")
        y += 46
    draw.text((70, H - 45), "The Goal Post • Automated Football Update", fill=(140, 160, 180), font=tiny, anchor="lm")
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
        for val, x in zip([r["played"], r["won"], r["draw"], r["lost"], r["gd"], r["pts"]], xs[2:]):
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
    draw.text((60, 390), f"Goals: {goals}   Assists: {assists}", fill=(255, 220, 100), font=med, anchor="lm")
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


def get_match_score(m):
    score = m.get("score", {}) or {}
    ft = score.get("fullTime") or {}
    rt = score.get("regularTime") or {}
    ht = score.get("halfTime") or {}
    hs = ft.get("home")
    as_ = ft.get("away")
    if hs is None or as_ is None:
        hs = rt.get("home")
        as_ = rt.get("away")
    if hs is None or as_ is None:
        hs = ht.get("home")
        as_ = ht.get("away")
    return hs, as_


def get_match_scorers(m):
    scorers = []
    goals = m.get("goals") or []
    for g in goals:
        sc = g.get("scorer")
        if isinstance(sc, dict):
            name = sc.get("name")
        else:
            name = sc
        if name:
            scorers.append(name)
    return scorers


def fetch_all_matches(live_only=False):
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    matches = []

    if live_only:
        now = datetime.now(timezone.utc)
        date_from = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        date_to = (now + timedelta(days=7)).strftime("%Y-%m-%d")
        try:
            r = requests.get(
                "https://api.football-data.org/v4/matches",
                headers=headers,
                params={
                    "competitions": ",".join(LEAGUE_CODES),
                    "dateFrom": date_from,
                    "dateTo": date_to,
                },
                timeout=20,
            )
            print("Live-window matches API:", r.status_code)
            if r.status_code == 200:
                for m in r.json().get("matches", []):
                    code = m.get("competition", {}).get("code", "")
                    m["_league_code"] = code
                    m["_league_name"] = m.get("competition", {}).get("name", LEAGUE_NAMES.get(code, code))
                    matches.append(m)
                return matches
            else:
                print("Live-window API body:", r.text[:200])
        except Exception as e:
            print("Live-window fetch failed:", e)

        try:
            r = requests.get(
                "https://api.football-data.org/v4/matches",
                headers=headers,
                params={"competitions": ",".join(LEAGUE_CODES)},
                timeout=20,
            )
            print("Live-only fallback API:", r.status_code)
            if r.status_code == 200:
                for m in r.json().get("matches", []):
                    code = m.get("competition", {}).get("code", "")
                    m["_league_code"] = code
                    m["_league_name"] = m.get("competition", {}).get("name", LEAGUE_NAMES.get(code, code))
                    matches.append(m)
                return matches
        except Exception as e:
            print("Live-only fallback failed:", e)
        return matches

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
            time.sleep(1.2)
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


def get_local_team_form(matches, team_name, code, limit=5):
    team_lower = normalize_text(team_name)
    finished = []
    for m in matches:
        if m.get("_league_code") != code or m.get("status") != "FINISHED":
            continue
        h = normalize_text(m["homeTeam"]["name"])
        a = normalize_text(m["awayTeam"]["name"])
        if team_lower not in (h, a):
            continue
        d = m.get("utcDate")
        if not d:
            continue
        finished.append((d, m, h, a))
    finished.sort(key=lambda x: x[0], reverse=True)
    results = []
    details = []
    gf, ga = 0, 0
    for _, m, h, a in finished[:limit]:
        hs, as_ = get_match_score(m)
        if hs is None or as_ is None:
            continue
        dt = m.get("utcDate", "")[:10]
        if team_lower == h:
            gf += hs
            ga += as_
            res = "W" if hs > as_ else "D" if hs == as_ else "L"
            details.append(f"{res} {hs}-{as_} vs {m['awayTeam']['name']} ({dt})")
        else:
            gf += as_
            ga += hs
            res = "W" if as_ > hs else "D" if as_ == hs else "L"
            details.append(f"{res} {as_}-{hs} vs {m['homeTeam']['name']} ({dt})")
        results.append(res)
    return {
        "form": "".join(results) if results else "N/A",
        "gf": gf,
        "ga": ga,
        "details": details,
    }


def get_team_standing_info(code, team_name):
    if not code or not team_name:
        return ""
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    if code not in _standings_cache:
        try:
            r = requests.get(
                f"https://api.football-data.org/v4/competitions/{code}/standings",
                headers=headers,
                timeout=20,
            )
            if r.status_code == 200:
                data = r.json()
                table = []
                for st in data.get("standings", []):
                    if st.get("type") == "TOTAL":
                        table = st.get("table", [])
                        break
                _standings_cache[code] = table
            else:
                _standings_cache[code] = []
        except Exception as e:
            print("Standings fetch failed:", e)
            _standings_cache[code] = []
    table = _standings_cache.get(code, [])
    norm = normalize_text(team_name)
    for idx, row in enumerate(table):
        tname = normalize_text(row["team"]["name"])
        if norm in tname or tname in norm:
            return (
                f"Position {idx + 1} ({row['points']} pts, "
                f"P{row['playedGames']} W{row['won']} D{row['draw']} L{row['lost']})"
            )
    return ""


def get_team_upcoming_fixtures(matches, team_name, code, limit=3):
    norm = normalize_text(team_name)
    now = datetime.now(timezone.utc)
    upcoming = []
    for m in matches:
        if m.get("_league_code") != code:
            continue
        if m.get("status") not in ("SCHEDULED", "TIMED"):
            continue
        h = normalize_text(m["homeTeam"]["name"])
        a = normalize_text(m["awayTeam"]["name"])
        if norm not in (h, a):
            continue
        d = m.get("utcDate")
        if not d:
            continue
        dt = datetime.fromisoformat(d.replace("Z", "+00:00"))
        if dt >= now:
            upcoming.append((dt, f"{m['homeTeam']['name']} vs {m['awayTeam']['name']} ({dt.strftime('%b %d')})"))
    upcoming.sort(key=lambda x: x[0])
    return "; ".join([x[1] for x in upcoming[:limit]])


def get_understat_xg(league_code):
    ust_code = UNDERSTAT_CODES.get(league_code)
    if not ust_code:
        return {}
    try:
        url = f"https://understat.com/league/{ust_code}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        if r.status_code != 200:
            return {}
        m = re.search(r"var teamsData = JSON\.parse\('(.*?)'\);", r.text)
        if not m:
            return {}
        raw = m.group(1)
        fixed = re.sub(r"\\x([0-9a-fA-F]{2})", lambda x: chr(int(x.group(1), 16)), raw)
        data = json.loads(fixed)
        result = {}
        for tid, tinfo in data.items():
            title = tinfo.get("title", "")
            hist = tinfo.get("history", [])
            if not hist:
                continue
            recent = hist[-5:]
            xg = sum(float(x.get("xG", 0)) for x in recent)
            xga = sum(float(x.get("xGA", 0)) for x in recent)
            pts = sum(3 if x.get("result") == "w" else 1 if x.get("result") == "d" else 0 for x in recent)
            result[normalize_text(title)] = {
                "name": title,
                "xg_last5": round(xg, 2),
                "xga_last5": round(xga, 2),
                "form_pts_last5": pts,
            }
        return result
    except Exception as e:
        print("Understat xG failed:", e)
        return {}


def find_team_xg(xg_map, team_name):
    key = normalize_text(team_name)
    if not key or not xg_map:
        return None
    if key in xg_map:
        return xg_map[key]
    for k, v in xg_map.items():
        if key in k or k in key:
            return v
    return None


def parse_feed_date(text):
    if not text:
        return 0.0
    try:
        dt = parsedate_to_datetime(text.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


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


def fetch_rss_items(feeds):
    candidates = []
    for source_name, feed_url in feeds:
        try:
            r = requests.get(feed_url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            root = ET.fromstring(r.content)
            for item in root.findall("./channel/item"):
                title = (item.findtext("title") or "").strip()
                desc_raw = (item.findtext("description") or "").strip()
                desc = re.sub(r"<[^>]+>", "", desc_raw)
                desc = re.sub(r"\s+", " ", desc).strip()[:800]
                link = (item.findtext("link") or "").strip()
                pub_raw = item.findtext("pubDate") or item.findtext("date") or ""
                pub_ts = parse_feed_date(pub_raw)
                if not title or not link:
                    continue
                image = extract_image_from_item(item, desc_raw)
                candidates.append({
                    "source": source_name,
                    "title": title,
                    "desc": desc,
                    "link": link,
                    "norm_link": normalize_link(link),
                    "title_hash": hashlib.md5(normalize_text(title).encode()).hexdigest()[:12],
                    "sig": story_signature(title, desc),
                    "entities": extract_entities(title + " " + desc),
                    "tokens": token_set(title + " " + desc),
                    "pub_ts": pub_ts,
                    "image": image,
                })
            for entry in root.findall("{http://www.w3.org/2005/Atom}entry"):
                title = (entry.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
                desc_raw = (entry.findtext("{http://www.w3.org/2005/Atom}summary") or "").strip()
                desc = re.sub(r"<[^>]+>", "", desc_raw)
                desc = re.sub(r"\s+", " ", desc).strip()[:800]
                link = ""
                for l in entry.findall("{http://www.w3.org/2005/Atom}link"):
                    if l.attrib.get("rel") in (None, "alternate"):
                        link = l.attrib.get("href", "")
                        if link:
                            break
                pub_raw = (
                    entry.findtext("{http://www.w3.org/2005/Atom}published")
                    or entry.findtext("{http://www.w3.org/2005/Atom}updated")
                    or ""
                )
                pub_ts = parse_feed_date(pub_raw)
                if not title or not link:
                    continue
                candidates.append({
                    "source": source_name,
                    "title": title,
                    "desc": desc,
                    "link": link,
                    "norm_link": normalize_link(link),
                    "title_hash": hashlib.md5(normalize_text(title).encode()).hexdigest()[:12],
                    "sig": story_signature(title, desc),
                    "entities": extract_entities(title + " " + desc),
                    "tokens": token_set(title + " " + desc),
                    "pub_ts": pub_ts,
                    "image": None,
                })
        except Exception as e:
            print(f"RSS failed ({source_name}):", e)
    return candidates


def get_cached_rss():
    global _rss_cache
    if _rss_cache is None:
        _rss_cache = fetch_rss_items(NEWS_FEEDS)
    return _rss_cache


def find_match_news_snippet(team_names, kw_pattern):
    items = get_cached_rss()
    team_tokens = set()
    for t in team_names:
        for w in token_set(t):
            if len(w) >= 4:
                team_tokens.add(w)
    if not team_tokens:
        return ""
    for c in sorted(items, key=lambda x: x.get("pub_ts", 0), reverse=True):
        text = c["title"] + " " + c["desc"]
        text_tokens = token_set(text)
        if not (team_tokens & text_tokens):
            continue
        if kw_pattern.search(text):
            return f"{c['source']}: {c['title']} — {c['desc'][:320]}"
    return ""


def is_used_story(candidate):
    if f"news_{candidate['norm_link']}" in posted:
        return True
    if f"title_{candidate['title_hash']}" in posted:
        return True
    if f"sig_{candidate['sig']}" in posted:
        return True
    now = time.time()
    for meta in recent_meta[-100:]:
        age = now - float(meta.get("ts", 0))
        if age > 72 * 3600:
            continue
        old_title = meta.get("title", "")
        old_ents = set(meta.get("entities", []))
        old_tokens = set(meta.get("tokens", []))
        if entity_pair_duplicate(candidate["entities"], old_ents):
            print(f"Entity duplicate with: {old_title}")
            return True
        if is_similar_text(candidate["title"], old_title, seq_threshold=0.70, jaccard_threshold=0.45):
            print(f"Title duplicate with: {old_title}")
            return True
        if candidate["tokens"] and old_tokens and jaccard(candidate["tokens"], old_tokens) >= 0.50:
            print(f"Description duplicate with: {old_title}")
            return True
    return False


def filter_fresh_and_clustered(candidates):
    now = time.time()
    recent = [c for c in candidates if c.get("pub_ts", 0) and now - c["pub_ts"] <= 48 * 3600]
    if not recent:
        recent = [c for c in candidates if c.get("pub_ts", 0) and now - c["pub_ts"] <= 7 * 86400]
    if not recent:
        recent = candidates
    fresh = [c for c in recent if not is_used_story(c)]
    fresh.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c.get("desc", ""))), reverse=True)
    clustered = []
    for c in fresh:
        dup = False
        for kept in clustered:
            if entity_pair_duplicate(c["entities"], kept["entities"]):
                dup = True
                break
            if is_similar_text(c["title"], kept["title"], seq_threshold=0.65, jaccard_threshold=0.40):
                dup = True
                break
            if c["sig"] == kept["sig"]:
                dup = True
                break
        if not dup:
            clustered.append(c)
    return clustered


def mark_story_used(candidate):
    global last_news_ts
    posted.append(f"news_{candidate['norm_link']}")
    posted.append(f"title_{candidate['title_hash']}")
    posted.append(f"sig_{candidate['sig']}")
    recent_meta.append({
        "title": candidate["title"],
        "entities": list(candidate["entities"]),
        "tokens": list(candidate["tokens"])[:40],
        "ts": candidate.get("pub_ts") or time.time(),
    })
    if candidate.get("pub_ts", 0) > last_news_ts:
        last_news_ts = candidate["pub_ts"]


def news_style_prompt(kind, source, title, desc, extra_context="", league_code=None):
    extra_tags = LEAGUE_TAGS.get(league_code, []) if league_code else []
    tag_hint = ", ".join(extra_tags + ["#Football", "#TheGoalPost"])
    avoid = "; ".join(m.get("title", "") for m in recent_meta[-6:])
    return f"""You are a senior football news editor writing a viral Facebook post for "The Goal Post".

TYPE: {kind}
SOURCE: {source}
HEADLINE: {title}
DETAILS: {desc}
EXTRA CONTEXT: {extra_context}
RECENT POSTED TOPICS (do not repeat same story): {avoid}

Write a LONG, proper news-style Facebook caption in English (120-200 words).
Structure:
1. Bold hook headline with 1-2 emojis.
2. 2-3 short paragraphs: what happened, club/league context, tactical/game attitude/impact, what it means for fans/table/next fixtures.
3. Engaging question for comments ("What do you think? 👇").
4. End with 6-10 trending football hashtags ({tag_hint}).

STRICT RULES:
- Rewrite in your own words. Never copy source sentences verbatim.
- Only use facts from headline/details/context. Do NOT invent quotes, fees, or injury details.
- Output ONLY the post caption."""


def try_live_match(matches):
    live = [m for m in matches if m.get("status") in ("IN_PLAY", "PAUSED")]
    if not live:
        return False
    live.sort(key=lambda m: (m.get("_league_code") in EUROPEAN_CODES, m.get("utcDate", "")), reverse=True)

    for m in live:
        hs, as_ = get_match_score(m)
        state_key = f"live_{m['id']}_{m['status']}_{hs}_{as_}"
        if state_key in posted:
            continue
        if not can_post(60):
            return False

        home = m["homeTeam"]["name"]
        away = m["awayTeam"]["name"]
        score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "LIVE"
        status_label = match_status_label(m["status"])
        comp = m.get("_league_name", "Football")
        code = m.get("_league_code")
        print(f"Live change: {home} {score_line} {away} [{status_label}]")

        prompt = f"""Write a LIVE match update caption for a Facebook football news page.
League: {comp}
Match: {home} vs {away}
Status: {status_label}
Score: {score_line}

Write 2-3 short paragraphs (70-130 words):
- Headline with emoji (e.g. "⚡ LIVE: {home} vs {away}")
- Current score, match state, tactical/game attitude
- Short question for fans
- 5-8 hashtags including league/team hashtags.
Output ONLY the caption."""
        msg = ask_gemini(prompt, temperature=0.7, max_tokens=600)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []))

        if is_duplicate_caption(msg, strict=False):
            posted.append(state_key)
            return False

        images = []
        graphic = make_match_graphic(
            comp, home, away, score_line, status_label,
            m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
            subtitle="LIVE MATCH UPDATE",
        )
        images.append((graphic, "live_score.png"))
        action = get_ai_action_bytes(home, away, comp)
        if action:
            images.append((action, "live_action.png"))

        scorers = get_match_scorers(m)
        if scorers:
            scorer_img = get_real_player_image_bytes(scorers[-1])
            if scorer_img:
                images.append((scorer_img, "live_scorer.png"))

        if publish_with_images(msg, images):
            posted.append(state_key)
            return True
        return False
    print("Live matches found, but no new score/status changes.")
    return False


def try_post_match(matches):
    if not can_post(600):
        return False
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
        if now - timedelta(hours=8) <= dt <= now and key not in posted:
            finished.append((dt, m, key))
    if not finished:
        return False
    finished.sort(key=lambda x: (x[1].get("_league_code") in EUROPEAN_CODES, x[0].timestamp()), reverse=True)
    _, m, key = finished[0]

    home = m["homeTeam"]["name"]
    away = m["awayTeam"]["name"]
    hs, as_ = get_match_score(m)
    if hs is None or as_ is None:
        return False
    code = m.get("_league_code", "")
    comp = m.get("_league_name", "League")
    score_line = f"{hs} - {as_}"

    home_form = get_local_team_form(matches, home, code)
    away_form = get_local_team_form(matches, away, code)
    xg_map = get_understat_xg(code) if code in UNDERSTAT_CODES else {}
    hx = find_team_xg(xg_map, home)
    ax = find_team_xg(xg_map, away)

    home_standing = get_team_standing_info(code, home)
    away_standing = get_team_standing_info(code, away)
    home_upcoming = get_team_upcoming_fixtures(matches, home, code, limit=3)
    away_upcoming = get_team_upcoming_fixtures(matches, away, code, limit=3)

    extra = (
        f"{home} recent form: {home_form['form']} (GF {home_form['gf']}, GA {home_form['ga']}). "
        f"{away} recent form: {away_form['form']} (GF {away_form['gf']}, GA {away_form['ga']})."
    )
    if hx or ax:
        extra += f" Last 5 xG: {home} {hx['xg_last5'] if hx else 'N/A'}, {away} {ax['xg_last5'] if ax else 'N/A'}."
    if home_standing or away_standing:
        extra += f" Standings: {home} {home_standing or 'N/A'}; {away} {away_standing or 'N/A'}."
    if home_upcoming or away_upcoming:
        extra += f" Upcoming fixtures: {home}: {home_upcoming or 'N/A'}; {away}: {away_upcoming or 'N/A'}."

    reaction = find_match_news_snippet(
        [home, away],
        re.compile(r"(react|says|said|admits|boss|manager|coach|interview|full-time|match report|praises|blast|delighted|furious|player)", re.I),
    )
    extra += f" Reaction/news snippet: {reaction or 'No fresh reaction quote found; focus on tactical review and game attitude.'}"

    prompt = news_style_prompt(
        kind="POST-MATCH SUMMARY, TACTICAL ANALYSIS, STANDINGS & UPCOMING FIXTURES",
        source="Football Data / RSS",
        title=f"FULL TIME: {home} {score_line} {away} | {comp}",
        desc=f"Match finished {home} {score_line} {away} in {comp}.",
        extra_context=extra,
        league_code=code,
    )
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1200)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#PostMatch"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False

    images = []
    graphic = make_match_graphic(
        comp, home, away, score_line, "FULL TIME",
        m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
        subtitle="Post-Match Summary, Standings & Next Fixtures",
    )
    images.append((graphic, "post_score.png"))

    celebration = get_ai_stadium_bytes(home, "fans celebrating after full time, flags and flares")
    if celebration:
        images.append((celebration, "post_crowd.png"))

    scorers = get_match_scorers(m)
    if scorers:
        scorer_img = get_real_player_image_bytes(scorers[-1])
        if scorer_img:
            images.append((scorer_img, "post_scorer.png"))

    if len(images) < 3:
        tactical = get_ai_tactical_bytes(f"{home} vs {away} post-match tactical review")
        if tactical:
            images.append((tactical, "post_tactical.png"))

    if publish_with_images(msg, images):
        posted.append(key)
        return True
    return False


def try_pre_match(matches):
    if not can_post(600):
        return False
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
        if now <= dt <= now + timedelta(hours=2) and key not in posted:
            upcoming.append((dt, m, key))
    if not upcoming:
        return False
    upcoming.sort(key=lambda x: (x[1].get("_league_code") in EUROPEAN_CODES, -x[0].timestamp()), reverse=True)
    _, m, key = upcoming[0]

    home = m["homeTeam"]["name"]
    away = m["awayTeam"]["name"]
    code = m.get("_league_code", "")
    comp = m.get("_league_name", "League")
    kickoff = m.get("utcDate", "")

    home_form = get_local_team_form(matches, home, code)
    away_form = get_local_team_form(matches, away, code)
    xg_map = get_understat_xg(code) if code in UNDERSTAT_CODES else {}
    hx = find_team_xg(xg_map, home)
    ax = find_team_xg(xg_map, away)

    extra = (
        f"Kickoff UTC: {kickoff}. "
        f"{home} last 5 matches: {'; '.join(home_form['details']) or 'N/A'} "
        f"(Form {home_form['form']}, GF {home_form['gf']}, GA {home_form['ga']}). "
        f"{away} last 5 matches: {'; '.join(away_form['details']) or 'N/A'} "
        f"(Form {away_form['form']}, GF {away_form['gf']}, GA {away_form['ga']})."
    )
    if hx or ax:
        extra += f" Last 5 xG: {home} {hx['xg_last5'] if hx else 'N/A'}, {away} {ax['xg_last5'] if ax else 'N/A'}."

    team_news = find_match_news_snippet(
        [home, away],
        re.compile(r"(press conference|team news|injur|doubt|boss|manager|coach|says|admits|preview|ahead of|lineup|squad|interview|confident|warning)", re.I),
    )
    extra += f" Team news/press conference snippet: {team_news or 'No fresh press conference quote found; infer tactical preview from form and xG.'}"

    prompt = news_style_prompt(
        kind="PRE-MATCH ANALYSIS, PREDICTION, TEAM NEWS & LAST 5 MATCH STATUS",
        source="Football Data / RSS",
        title=f"PREVIEW: {home} vs {away} | {comp}",
        desc=f"Upcoming match {home} vs {away}.",
        extra_context=extra + " Include a bold score prediction, favourite, tactical game attitude/pressing style.",
        league_code=code,
    )
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1200)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#MatchPreview"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False

    images = []
    graphic = make_match_graphic(
        comp, home, away, "VS", "PRE-MATCH ANALYSIS",
        m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
        subtitle="Preview, Prediction & Last 5 Form",
    )
    images.append((graphic, "pre_match.png"))

    stadium = get_ai_stadium_bytes(home, "before kickoff, fans filling stands, players warming up")
    if stadium:
        images.append((stadium, "pre_stadium.png"))

    press = get_ai_press_bytes(f"{home} vs {away} pre-match press conference")
    if press:
        images.append((press, "pre_press.png"))

    if len(images) < 4:
        tactical = get_ai_tactical_bytes(f"{home} vs {away} tactical preview")
        if tactical:
            images.append((tactical, "pre_tactical.png"))

    if publish_with_images(msg, images):
        posted.append(key)
        return True
    return False


def try_breaking_news():
    if not can_post(1800):
        return False
    candidates = get_cached_rss()
    fresh = filter_fresh_and_clustered(candidates)
    if not fresh:
        print("No fresh unclustered news found.")
        return False
    fresh.sort(key=lambda c: (round(c.get("pub_ts", 0) / 1800), bool(c.get("image")), len(c.get("desc", ""))), reverse=True)
    chosen = fresh[0]
    print("Selected Latest News:", chosen["source"], "|", chosen["title"], "| pub_ts:", chosen.get("pub_ts"))
    prompt = news_style_prompt("BREAKING FOOTBALL NEWS", chosen["source"], chosen["title"], chosen["desc"])
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1100)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False

    images = []
    raw_article = download_image_bytes(chosen.get("image"))
    article_png = raw_to_png_bytes(raw_article)
    if article_png:
        images.append((article_png, "news_article.png"))

    ai_scene = generate_ai_image_bytes(
        f"Breaking football news scene about: {chosen['title']}, dramatic stadium crowd, news broadcast atmosphere, realistic sports photo"
    )
    if ai_scene:
        images.append((ai_scene, "news_ai_scene.png"))

    if not images:
        card = make_news_card(chosen["source"], chosen["title"], wrap_text(chosen["desc"], 56, 3), bg_bytes=raw_article, label="BREAKING FOOTBALL NEWS")
        images.append((card, "breaking_news.png"))

    if publish_with_images(msg, images):
        mark_story_used(chosen)
        return True
    return False


def try_transfer_rumour():
    if not can_post(1800):
        return False
    candidates = get_cached_rss()
    fresh = filter_fresh_and_clustered(candidates)
    if not fresh:
        return False
    kw = re.compile(r"(transfer|sign|loan|deal|here we go|official|bid|contract|unveil|target|move|joins|agree|fee|rumou?r)", re.I)
    matched = [c for c in fresh if kw.search(c["title"] + " " + c["desc"])]
    if not matched:
        return False
    matched.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c["desc"])), reverse=True)
    chosen = matched[0]
    print("Transfer/Rumour:", chosen["title"])
    prompt = news_style_prompt("TRANSFER NEWS & RUMOUR UPDATE", chosen["source"], chosen["title"], chosen["desc"], "Label official vs rumour. Explain club project and style fit.")
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1100)
    msg = ensure_hashtags(msg, ["#TransferNews", "#TransferWindow"])
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False

    images = []
    raw_article = download_image_bytes(chosen.get("image"))
    article_png = raw_to_png_bytes(raw_article)
    if article_png:
        images.append((article_png, "transfer_article.png"))

    ai_transfer = get_ai_transfer_bytes(f"transfer news: {chosen['title']}")
    if ai_transfer:
        images.append((ai_transfer, "transfer_ai.png"))

    if not images:
        card = make_news_card(chosen["source"], chosen["title"], wrap_text(chosen["desc"], 56, 3), bg_bytes=raw_article, label="TRANSFER NEWS & RUMOURS")
        images.append((card, "transfer_news.png"))

    if publish_with_images(msg, images):
        mark_story_used(chosen)
        return True
    return False


def try_interview_attitude():
    if not can_post(1800):
        return False
    candidates = get_cached_rss()
    fresh = filter_fresh_and_clustered(candidates)
    if not fresh:
        return False
    kw = re.compile(r"(interview|says|admits|reveals|boss|coach|manager|mentality|attitude|quotes|confident|warning|insists|demands|praises)", re.I)
    matched = [c for c in fresh if kw.search(c["title"] + " " + c["desc"])]
    if not matched:
        return False
    matched.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c["desc"])), reverse=True)
    chosen = matched[0]
    print("Interview/Attitude:", chosen["title"])
    prompt = news_style_prompt("INTERVIEW, COACH & PLAYER GAME ATTITUDE", chosen["source"], chosen["title"], chosen["desc"], "Focus on quotes, mentality, pressure, and game attitude.")
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1100)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False

    images = []
    raw_article = download_image_bytes(chosen.get("image"))
    article_png = raw_to_png_bytes(raw_article)
    if article_png:
        images.append((article_png, "interview_article.png"))

    ai_press = get_ai_press_bytes(f"interview about {chosen['title']}")
    if ai_press:
        images.append((ai_press, "interview_ai.png"))

    if not images:
        card = make_news_card(chosen["source"], chosen["title"], wrap_text(chosen["desc"], 56, 3), bg_bytes=raw_article, label="INTERVIEW & GAME ATTITUDE")
        images.append((card, "interview_attitude.png"))

    if publish_with_images(msg, images):
        mark_story_used(chosen)
        return True
    return False


def try_tactical_analysis():
    if not can_post(1800):
        return False
    candidates = fetch_rss_items(ANALYSIS_FEEDS)
    fresh = filter_fresh_and_clustered(candidates)
    if not fresh:
        return False
    fresh.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c["desc"])), reverse=True)
    chosen = fresh[0]
    print("Tactical Analysis:", chosen["source"], "|", chosen["title"])
    prompt = news_style_prompt("TACTICAL ANALYSIS & FOOTBALL INSIGHT", chosen["source"], chosen["title"], chosen["desc"], "Explain formation, pressing, build-up, game attitude.")
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=1100)
    msg = ensure_hashtags(msg, ["#Tactics", "#FootballAnalysis"])
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False

    images = []
    raw_article = download_image_bytes(chosen.get("image"))
    article_png = raw_to_png_bytes(raw_article)
    if article_png:
        images.append((article_png, "tactical_article.png"))

    ai_tactical = get_ai_tactical_bytes(f"tactical analysis: {chosen['title']}")
    if ai_tactical:
        images.append((ai_tactical, "tactical_ai.png"))

    if not images:
        card = make_news_card(chosen["source"], chosen["title"], wrap_text(chosen["desc"], 56, 3), bg_bytes=raw_article, label="TACTICAL ANALYSIS")
        images.append((card, "tactical_analysis.png"))

    if publish_with_images(msg, images):
        mark_story_used(chosen)
        return True
    return False


def try_player_spotlight():
    if not can_post(1800):
        return False
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1", "CL"])
    try:
        r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/scorers?limit=10", headers=headers, timeout=20)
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
        prompt = news_style_prompt("PLAYER PERFORMANCE SPOTLIGHT", "Football Data", f"{p_name} — {goals} Goals & {assists} Assists | {league_name}", f"Top scorer {p_name} for {team_name} with {goals} goals and {assists} assists.", "Discuss form, style, attitude, importance to team.", code)
        msg = ask_gemini(prompt, temperature=0.75, max_tokens=1024)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#TopScorer"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(key)
            return False

        images = []
        real_photo_bytes = get_real_player_image_bytes(p_name)
        if real_photo_bytes:
            images.append((real_photo_bytes, "player_real.png"))

        action = generate_ai_image_bytes(
            f"Cinematic realistic action photo of football striker resembling {p_name}, {team_name} jersey, stadium lights, crowd, dynamic shot"
        )
        if action:
            images.append((action, "player_action.png"))

        photo_img, _ = get_real_player_photo(p_name)
        if not photo_img and action:
            photo_img = Image.open(io.BytesIO(action)).convert("RGBA")

        graphic = make_player_graphic(p_name, team_name, league_name, goals, assists, photo_img)
        images.append((graphic, "player_card.png"))

        if publish_with_images(msg, images):
            posted.append(key)
            return True
    except Exception as e:
        print("Player spotlight failed:", e)
    return False


def try_team_performance_xg():
    if not can_post(1800):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"teamperf_{today}"
    if key in posted:
        return False
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1"])
    xg_map = get_understat_xg(code)
    if not xg_map:
        return False
    teams = list(xg_map.values())
    teams.sort(key=lambda t: t["xg_last5"], reverse=True)
    top = teams[0]
    low = teams[-1]
    league_name = LEAGUE_NAMES.get(code, code)
    prompt = news_style_prompt("TEAM PERFORMANCE & xG INSIGHT", "Understat", f"{league_name} xG Performance: {top['name']} Flying, {low['name']} Struggling", f"Best recent xG: {top['name']} (xG {top['xg_last5']}, xGA {top['xga_last5']}). Struggling xG: {low['name']} (xG {low['xg_last5']}, xGA {low['xga_last5']}).", "Explain what xG shows about attacking/defensive attitude.", code)
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=1024)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#xG", "#Stats"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False

    images = []
    card = make_text_card(f"{league_name} • xG PERFORMANCE", "xG Leaders & Strugglers", wrap_text(msg, 55, 4))
    images.append((card, "xg_card.png"))

    crowd = get_ai_stadium_bytes(top["name"], "fans celebrating strong xG performance")
    if crowd:
        images.append((crowd, "xg_crowd.png"))

    if publish_with_images(msg, images):
        posted.append(key)
        return True
    return False


def try_crazy_football():
    if not can_post(1800):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"crazy_{today}"
    if key in posted:
        return False
    prompt = """Create a LONG, FUNNY, CRAZY football Facebook caption (120-180 words).
Structure: hook headline, 2-3 funny paragraphs, question to fans, 6-8 viral hashtags.
Output ONLY the caption."""
    msg = ask_gemini(prompt, temperature=0.95, max_tokens=900)
    msg = ensure_hashtags(msg, ["#ViralFootball", "#CrazyFootball"])
    if is_duplicate_caption(msg, strict=True):
        return False

    images = []
    img_prompt_1 = ask_gemini(
        f"Short surreal funny football image prompt (max 18 words) for:\n{msg}\nReturn ONLY prompt.",
        temperature=0.9,
        max_tokens=100,
    )
    ai_img_1 = generate_ai_image_bytes(
        img_prompt_1 or "surreal funny football meme, dramatic stadium, crazy celebration, vibrant"
    )
    if ai_img_1:
        images.append((ai_img_1, "crazy_ai_1.png"))

    ai_img_2 = generate_ai_image_bytes(
        "hilarious surreal football scene, fans and players in absurd celebration, giant trophy, confetti, stadium lights, funny meme style"
    )
    if ai_img_2:
        images.append((ai_img_2, "crazy_ai_2.png"))

    if ai_img_1:
        bg = Image.open(io.BytesIO(ai_img_1)).convert("RGB")
        card = make_text_card("CRAZY FOOTBALL", "Viral Football Moment", wrap_text(msg, 55, 4), bg_img=bg)
        images.append((card, "crazy_card.png"))
    else:
        card = make_text_card("CRAZY FOOTBALL", "Viral Football Moment", wrap_text(msg, 55, 4))
        images.append((card, "crazy_card.png"))

    if publish_with_images(msg, images[:4]):
        posted.append(key)
        return True
    return False


def try_team_stadium_vibe():
    if not can_post(1800):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"vibe_{today}"
    if key in posted:
        return False
    teams = ["Real Madrid", "Barcelona", "Manchester City", "Arsenal", "Bayern Munich", "Liverpool", "Inter Milan", "Paris Saint-Germain"]
    team_name = random.choice(teams)
    team_images, team_info = get_real_team_images(team_name)
    stadium = (team_info or {}).get("strStadium") or "home stadium"
    prompt = news_style_prompt("STADIUM ATMOSPHERE & TEAM ATTITUDE", "The Goal Post", f"{team_name} — Stadium Vibe at {stadium}", f"Atmosphere and game attitude of {team_name} at {stadium}.", "Capture crowd energy and home advantage mentality.")
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=1024)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False

    images = []
    for i, img_b in enumerate(team_images[:2]):
        images.append((img_b, f"team_real_{i}.png"))

    crowd = get_ai_stadium_bytes(team_name, "packed crowd with flags and flares, electric atmosphere")
    if crowd:
        images.append((crowd, "team_crowd.png"))

    card = make_text_card(f"{team_name.upper()} • STADIUM VIBE", f"{team_name} Atmosphere", wrap_text(msg, 55, 4))
    images.append((card, "team_vibe.png"))

    if publish_with_images(msg, images[:4]):
        posted.append(key)
        return True
    return False


def try_standings():
    if not can_post(1800):
        return False
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    standings_codes = ["CL", "PL", "PD", "BL1", "SA", "FL1", "DED", "PPL"]
    code = standings_codes[datetime.now(timezone.utc).timetuple().tm_yday % len(standings_codes)]
    table_key = f"table_{code}_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if table_key in posted:
        return False
    try:
        r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/standings", headers=headers, timeout=20)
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
        table_summary = "; ".join(f"{i+1}. {r['team']} {r['pts']}pts" for i, r in enumerate(rows))
        prompt = news_style_prompt("LEAGUE TABLE & TITLE RACE UPDATE", "Football Data", f"{league_name} Standings: {top_team} on Top", f"Top 6: {table_summary}", f"Leader {top_team}, second {second}. Discuss title race and momentum.", code)
        msg = ask_gemini(prompt, temperature=0.7, max_tokens=1024)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#LeagueTable"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(table_key)
            return False

        images = []
        table_img = make_table_graphic(league_name, rows)
        images.append((table_img, "table.png"))

        crowd = get_ai_stadium_bytes(top_team, "fans celebrating top of the league, title race atmosphere")
        if crowd:
            images.append((crowd, "table_crowd.png"))

        if publish_with_images(msg, images):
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
    prompt = news_style_prompt("DAILY FOOTBALL INSIGHT", "The Goal Post", "Daily Football Tactical Insight & Game Attitude", "Write a daily football news-style insight about tactics, mentality, or title race momentum.")
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=900)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False

    images = []
    insight_bg = generate_ai_image_bytes(
        "Cinematic football stadium at night, fans in the crowd, tactical atmosphere, dramatic floodlights, realistic sports photography"
    )
    if insight_bg:
        bg = Image.open(io.BytesIO(insight_bg)).convert("RGB")
        card = make_text_card("THE GOAL POST • DAILY INSIGHT", "Football Tactical Insight", wrap_text(msg, 55, 4), bg_img=bg)
        images.append((card, "daily_insight.png"))
    else:
        card = make_text_card("THE GOAL POST • DAILY INSIGHT", "Football Tactical Insight", wrap_text(msg, 55, 4))
        images.append((card, "daily_insight.png"))

    if publish_with_images(msg, images):
        posted.append(key)
        return True
    return False


def main():
    global last_index
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    print("The Goal Post bot v7 - multi-photo football media automation")
    print("Event:", event_name)

    is_dispatch = event_name == "repository_dispatch"
    matches = fetch_all_matches(live_only=is_dispatch)

    if try_live_match(matches):
        save_history()
        print("Posted: LIVE match update")
        return

    if try_post_match(matches):
        save_history()
        print("Posted: Post-match summary with standings & fixtures")
        return

    if try_pre_match(matches):
        save_history()
        print("Posted: Pre-match analysis (within 2h before kickoff)")
        return

    GENERAL_GAP = 9000
    if not can_post(GENERAL_GAP):
        print(f"General content throttled (gap {GENERAL_GAP}s). Next cron will retry.")
        return

    generators = [
        ("breaking_news", try_breaking_news),
        ("transfer_rumour", try_transfer_rumour),
        ("interview_attitude", try_interview_attitude),
        ("tactical_analysis", try_tactical_analysis),
        ("player_spotlight", try_player_spotlight),
        ("team_performance_xg", try_team_performance_xg),
        ("standings", try_standings),
        ("team_vibe", try_team_stadium_vibe),
        ("crazy_football", try_crazy_football),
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
