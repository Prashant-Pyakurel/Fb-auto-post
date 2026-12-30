import os
import io
import json
import re
import random
import time
import hashlib
import difflib
import traceback
import subprocess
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

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

NAVY = (10, 20, 40)
NAVY_SOFT = (16, 30, 58)
WHITE = (255, 255, 255)
GREEN = (0, 230, 118)
MUTED = (165, 185, 210)
YELLOW = (255, 214, 102)
RED = (255, 92, 92)

BRAND = "THEGOALPOST"
BRAND_TAGLINE = "Football, Beyond the 90 Minutes"
BRAND_FOOTER = "THEGOALPOST • Football, Beyond the 90 Minutes"
LOGO_PATH = "logo.png"

MAX_REELS_PER_DAY = 5
REEL_MIN_GAP = 1800
NEWS_MIN_GAP = 6600
LIVE_MIN_GAP = 300

MUSIC_DIR = "music"
MUSIC_VOLUME_FRAMES = 0.90
MUSIC_VOLUME_DUCKED = 0.35
ORIGINAL_AUDIO_VOLUME = 0.75

MUSIC_MAP = {
    "breaking": f"{MUSIC_DIR}/cinematic_dramatic.mp3",
    "matchday": f"{MUSIC_DIR}/football_energetic.mp3",
    "goal":     f"{MUSIC_DIR}/goal_upbeat.mp3",
    "transfer": f"{MUSIC_DIR}/transfer_suspense.mp3",
    "analysis": f"{MUSIC_DIR}/analysis_soft.mp3",
    "star":     f"{MUSIC_DIR}/star_epic.mp3",
    "default":  f"{MUSIC_DIR}/football_energetic.mp3",
}

AUDIO_PROFILE_TO_MUSIC = {
    "match": "matchday",
    "star": "star",
    "goal": "goal",
    "breaking": "breaking",
    "transfer": "transfer",
    "analysis": "analysis",
    "default": "default",
}

LEAGUE_CODES = ["CL", "EL", "PL", "PD", "BL1", "SA", "FL1", "DED", "PPL"]

LEAGUE_NAMES = {
    "CL": "UEFA Champions League", "EL": "UEFA Europa League",
    "PL": "Premier League", "PD": "La Liga", "BL1": "Bundesliga",
    "SA": "Serie A", "FL1": "Ligue 1", "DED": "Eredivisie", "PPL": "Primeira Liga",
}

LEAGUE_TAGS = {
    "CL": ["#UCL"], "EL": ["#UEL"], "PL": ["#PremierLeague"],
    "PD": ["#LaLiga"], "BL1": ["#Bundesliga"], "SA": ["#SerieA"],
    "FL1": ["#Ligue1"], "DED": ["#Eredivisie"], "PPL": ["#PrimeiraLiga"],
}

UNDERSTAT_CODES = {
    "PL": "EPL", "PD": "La_liga", "BL1": "Bundesliga",
    "SA": "Serie_A", "FL1": "Ligue_1",
}

EUROPEAN_CODES = {"CL", "EL"}

NEWS_FEEDS = [
    ("BBC Football", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports Football", "https://www.skysports.com/rss/12040"),
    ("ESPN Soccer", "https://www.espn.com/espn/rss/soccer/news"),
    ("Football Italia", "https://www.football-italia.net/feed"),
    ("Football España", "https://www.football-espana.net/feed"),
    ("Google News Transfers", "https://news.google.com/rss/search?q=football+transfer+news+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Fabrizio Romano", "https://news.google.com/rss/search?q=Fabrizio+Romano+transfer&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Football", "https://news.google.com/rss/search?q=football+news+when:1d&hl=en-US&gl=US&ceid=US:en"),
]

ANALYSIS_FEEDS = [
    ("These Football Times", "https://thesefootballtimes.co/feed/"),
]

SOURCE_TIERS = {
    "BBC Football": 5, "Sky Sports Football": 5, "The Guardian Football": 5,
    "ESPN Soccer": 4, "Premier League Official": 5, "Bundesliga Official": 5,
    "Football Italia": 3, "Football España": 3, "Get French Football News": 3,
    "Google News Transfers": 1, "Google News Fabrizio Romano": 2,
}

TOP_CLUB_TAGS = {
    "manchester city": "#ManCity", "manchester united": "#ManUtd",
    "arsenal": "#Arsenal", "chelsea": "#Chelsea", "liverpool": "#Liverpool",
    "tottenham": "#Spurs", "real madrid": "#RealMadrid", "barcelona": "#Barca",
    "atletico madrid": "#Atleti", "bayern munich": "#Bayern",
    "borussia dortmund": "#BVB", "juventus": "#Juventus", "inter milan": "#Inter",
    "ac milan": "#ACMilan", "napoli": "#Napoli",
    "paris saint-germain": "#PSG", "psg": "#PSG",
}

IMPORTANCE_KW = re.compile(
    r"(official|confirmed|announced|signs|joins|unveiled|sacked|appointed|"
    r"injur|ruled out|returns|derby|title race|record|hat-trick|winner|"
    r"final|semi-final|qualified|eliminated|transfer fee|release clause)", re.I,
)

HISTORY_FILE = "history.json"
COACH_OVERRIDES = {"manchester city": "Enzo Maresca"}
GLOBAL_HASHTAGS = ["#Football", "#TheGoalPost"]

RUMOR_KW = re.compile(
    r"\b(rumou?r|linked|eyeing|interest|could|may|might|target|set to|expected to|reportedly|tracking|monitoring)\b", re.I
)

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

BANNED_PHRASES = (
    "thrilling", "clash", "in this", "added yet", "just yet",
    "it's worth noting", "without a doubt", "picture this",
    "in a stunning turn", "the beautiful game", "unbelievable scenes",
)

GLOBAL_STARS = [
    "Lionel Messi", "Cristiano Ronaldo", "Kylian Mbappe", "Erling Haaland",
    "Mohamed Salah", "Vinicius Junior", "Jude Bellingham", "Lamine Yamal",
    "Neymar", "Harry Kane", "Robert Lewandowski", "Victor Osimhen",
]

DEBATE_TOPICS = [
    ("Who is the GOAT?", "Lionel Messi or Cristiano Ronaldo? 🐐"),
    ("Best striker in the world?", "Haaland, Mbappé or Kane? 🎯"),
    ("Best young talent?", "Lamine Yamal or Jude Bellingham? ⭐"),
    ("Best winger?", "Vinícius Jr or Salah? ⚡"),
    ("Best goalkeeper?", "Alisson, Courtois or Donnarumma? 🧤"),
    ("Best midfielder?", "Rodri, Bellingham or Valverde? 🎯"),
    ("Who wins UCL?", "Real Madrid, Man City or Bayern? 🏆"),
    ("Best transfer signing?", "Which club did the best business? 🔄"),
]

DEFAULT_STATE = {
    "posted": [], "last_index": 0, "recent_captions": [], "recent_meta": [],
    "last_news_ts": 0, "last_post_ts": 0,
    "last_reel_ts": 0, "last_news_post_ts": 0,
    "standings_snapshot": {}, "last_token_check": "",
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
last_reel_ts = state.get("last_reel_ts", 0)
last_news_post_ts = state.get("last_news_post_ts", 0)
standings_snapshot = state.get("standings_snapshot", {})
last_token_check = state.get("last_token_check", "")

_fb_recent_cache = None
_rss_cache = None
_standings_cache = {}
_coach_cache = {}


def save_history():
    global posted, last_index, recent_captions, recent_meta, last_news_ts, last_post_ts
    global standings_snapshot, last_token_check, last_reel_ts, last_news_post_ts
    seen = set()
    clean = []
    for item in posted:
        if item not in seen:
            seen.add(item)
            clean.append(item)
    posted = clean[-900:]
    recent_captions = recent_captions[-100:]
    recent_meta = recent_meta[-150:]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "posted": posted, "last_index": last_index,
            "recent_captions": recent_captions, "recent_meta": recent_meta,
            "last_news_ts": last_news_ts, "last_post_ts": last_post_ts,
            "last_reel_ts": last_reel_ts,
            "last_news_post_ts": last_news_post_ts,
            "standings_snapshot": standings_snapshot,
            "last_token_check": last_token_check,
        }, f, indent=2, ensure_ascii=False)
    print(f"Saved history.json (posted={len(posted)})")


def can_post(min_gap_seconds):
    if os.environ.get("GITHUB_EVENT_NAME", "") == "workflow_dispatch":
        return True
    ref_ts = last_news_post_ts if min_gap_seconds >= 3000 else last_post_ts
    if not ref_ts:
        return True
    elapsed = time.time() - float(ref_ts)
    if elapsed < min_gap_seconds:
        print(f"Throttled: last matching post {int(elapsed)}s ago (need {min_gap_seconds}s).")
        return False
    return True


def reels_posted_today():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    prefix = f"reel_{today}_"
    return sum(1 for x in posted if str(x).startswith(prefix))


def can_post_reel(min_gap=REEL_MIN_GAP):
    if reels_posted_today() >= MAX_REELS_PER_DAY:
        print(f"Reel cap reached: {reels_posted_today()}/{MAX_REELS_PER_DAY} today.")
        return False
    if os.environ.get("GITHUB_EVENT_NAME", "") == "workflow_dispatch":
        return True
    if not last_reel_ts:
        return True
    elapsed = time.time() - float(last_reel_ts)
    if elapsed < min_gap:
        print(f"Reel throttled: last reel {int(elapsed)}s ago (need {min_gap}s).")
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


def ensure_hashtags(message, extra_tags=None, min_tags=2, max_tags=5):
    extra_tags = extra_tags or []
    existing = re.findall(r"#[A-Za-z0-9_]+", message or "")
    clean = re.sub(r"#[A-Za-z0-9_]+", " ", message or "")
    clean = re.sub(r"[ \t]+\n", "\n", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean)
    clean = re.sub(r" {2,}", " ", clean).strip()
    seen = set()
    ordered = []
    candidates = list(extra_tags) + existing + GLOBAL_HASHTAGS + ["#Soccer", "#FootballNews"]
    for tag in candidates:
        if not tag:
            continue
        tag = tag.strip()
        if not tag.startswith("#"):
            tag = "#" + tag
        tag = "#" + re.sub(r"[^A-Za-z0-9_]", "", tag[1:])
        if len(tag) < 2:
            continue
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(tag)
        if len(ordered) >= max_tags:
            break
    for fallback in ["#Football", "#TheGoalPost", "#Soccer"]:
        if len(ordered) >= min_tags:
            break
        if fallback.lower() not in seen:
            seen.add(fallback.lower())
            ordered.append(fallback)
    return clean.rstrip() + "\n\n" + " ".join(ordered)


def add_rumor_disclaimer(message):
    if RUMOR_KW.search(message):
        if "unofficial" not in message.lower() and "not yet confirmed" not in message.lower():
            return message.rstrip() + "\n\n⚠️ Unofficial rumour — not yet confirmed by club."
    return message


def telegram_notify(text):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            data={"chat_id": TELEGRAM_CHAT_ID, "text": text[:4000], "parse_mode": "HTML"},
            timeout=15,
        )
    except Exception as e:
        print("Telegram notify failed:", e)


def check_token_expiry():
    global last_token_check
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if last_token_check == today:
        return
    try:
        r = requests.get(
            "https://graph.facebook.com/v21.0/debug_token",
            params={"input_token": TOKEN, "access_token": TOKEN}, timeout=20,
        )
        if r.status_code == 200:
            data = r.json().get("data", {})
            exp = data.get("expires_at", 0)
            if exp and exp > 0:
                days_left = (exp - int(time.time())) / 86400
                print(f"Page token expires in {int(days_left)} days")
                if days_left < 14:
                    telegram_notify(f"⚠️ <b>FB Page token expires in {int(days_left)} days</b>")
    except Exception as e:
        print("Token check failed:", e)
    last_token_check = today


def load_fonts():
    try:
        big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 62)
        med = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 42)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 28)
        tiny = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
        return big, med, small, tiny
    except Exception:
        f = ImageFont.load_default()
        return f, f, f, f


def _clean_caption(text):
    if not text:
        return ""
    text = re.sub(
        r"^\s*(\*+\s*)?(TYPE|SOURCE|HEADLINE|DETAILS|EXTRA CONTEXT)\s*:\s*[^\n]*\n?",
        "", text, flags=re.I | re.M,
    )
    text = re.sub(r"^\s*\*\s*Sentence:\s*", "", text, flags=re.I)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


_models_cache = None


def get_gemini_models():
    global _models_cache
    if _models_cache:
        return _models_cache
    fallback = ["gemini-flash-lite-latest", "gemini-2.0-flash-lite", "gemini-2.0-flash", "gemini-1.5-flash"]
    try:
        r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_KEY}", timeout=20)
        if r.status_code == 200:
            names = []
            for m in r.json().get("models", []):
                name = m["name"].split("/")[-1]
                if "generateContent" not in m.get("supportedGenerationMethods", []):
                    continue
                if any(bad in name for bad in ("tts", "embedding", "image", "audio", "vision")):
                    continue
                if "gemini" in name and ("flash" in name or "pro" in name):
                    names.append(name)
            lite = [n for n in names if "lite" in n]
            flash = [n for n in names if "flash" in n and n not in lite]
            pro = [n for n in names if "pro" in n]
            ordered = lite + flash + pro
            if ordered:
                _models_cache = ordered[:6]
                return _models_cache
    except Exception as e:
        print("Model list fetch failed:", e)
    _models_cache = fallback
    return _models_cache


def ask_groq(prompt, temperature=0.75, max_tokens=700):
    if not GROQ_API_KEY:
        return None
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature, "max_tokens": max_tokens,
            },
            timeout=45,
        )
        print("Groq status:", r.status_code)
        if r.status_code == 200:
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print("Groq failed:", e)
    return None


def ask_gemini(prompt, temperature=0.75, max_tokens=700, fallback_template=None):
    last_error = None
    for model in get_gemini_models():
        for attempt in range(3):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_KEY}"
                r = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
                    },
                    timeout=45,
                )
                print(f"[{model}] attempt {attempt + 1}: {r.status_code}")
                if r.status_code == 200:
                    data = r.json()
                    if "candidates" in data and data["candidates"]:
                        cand = data["candidates"][0]
                        parts = cand.get("content", {}).get("parts", []) or []
                        text = "".join(p.get("text", "") for p in parts).strip()
                        finish = cand.get("finishReason")
                        if finish == "MAX_TOKENS":
                            print("WARN: Gemini hit MAX_TOKENS")
                        if text:
                            return _clean_caption(text)
                        last_error = f"{model}: empty parts (finish={finish})"
                        break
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

    groq_result = ask_groq(prompt, temperature, max_tokens)
    if groq_result:
        print("Used Groq fallback")
        return _clean_caption(groq_result)
    if fallback_template:
        print("Using template fallback")
        return fallback_template
    raise RuntimeError(f"All AI failed: {last_error}")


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
    except Exception as e:
        print("Recent FB fetch failed:", e)
    _fb_recent_cache = []
    return []


def is_duplicate_caption(message, strict=True):
    if not message or len(normalize_text(message)) < 15:
        return False
    for old in recent_captions[-100:]:
        if strict:
            if is_similar_text(message, old, seq_threshold=0.76, jaccard_threshold=0.55):
                return True
        else:
            if is_similar_text(message, old, seq_threshold=0.93, jaccard_threshold=0.85):
                return True
    for post in get_recent_fb_posts(40):
        old_msg = post.get("message", "")
        if strict:
            if is_similar_text(message, old_msg, seq_threshold=0.76, jaccard_threshold=0.55):
                return True
        else:
            if is_similar_text(message, old_msg, seq_threshold=0.93, jaccard_threshold=0.85):
                return True
    return False


def upload_photo_bytes(img_bytes, filename="post.png"):
    ext = filename.lower()
    mime = "image/jpeg" if ext.endswith((".jpg", ".jpeg")) else "image/png"
    with io.BytesIO(img_bytes) as f:
        res = requests.post(
            f"https://graph.facebook.com/v21.0/{PAGE_ID}/photos",
            data={"published": "false", "access_token": TOKEN},
            files={"source": (filename, f, mime)}, timeout=60,
        )
    print("Photo upload:", res.status_code)
    if res.status_code == 200:
        return res.json().get("id")
    err = f"❌ Photo upload failed {res.status_code}: {res.text[:250]}"
    print(err)
    telegram_notify(err)
    return None


def download_image_bytes(url):
    if not url:
        return None
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; GoalPostBot/1.0)"}, timeout=30)
        if r.status_code == 200 and len(r.content) > 3000:
            return r.content
    except Exception as e:
        print("Image download failed:", e)
    return None


def open_pil_raw(raw):
    if not raw:
        return None
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        return im
    except Exception as e:
        print("Open image failed:", e)
        return None


def photo_to_jpeg_bytes(raw, min_width=1200, max_width=2400, quality=95):
    im = open_pil_raw(raw)
    if not im:
        return None
    try:
        if im.mode in ("RGBA", "LA") or "transparency" in im.info:
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, NAVY)
            bg.paste(rgba, mask=rgba.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
        w, h = im.size
        if w > max_width:
            ratio = max_width / float(w)
            im = im.resize((max_width, max(1, int(h * ratio))), Image.Resampling.LANCZOS)
        elif w < min_width:
            ratio = min_width / float(w)
            if ratio > 2.5:
                ratio = 2.5
            im = im.resize((int(w * ratio), max(1, int(h * ratio))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()
    except Exception as e:
        print("HD JPEG convert failed:", e)
        return None


def wrap_text(text, max_chars=34, max_lines=4):
    words = (text or "").split()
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


def add_bottom_caption_to_image(img_bytes, caption_text, out_width=1200, out_height=675):
    if not img_bytes:
        return img_bytes
    try:
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        im = ImageOps.fit(im, (out_width, out_height), method=Image.Resampling.LANCZOS)
        draw = ImageDraw.Draw(im, "RGBA")
        bar_h = 156
        draw.rectangle([0, out_height - bar_h, out_width, out_height], fill=(4, 10, 24, 195))
        draw.rectangle([0, out_height - bar_h, 14, out_height], fill=GREEN + (255,))
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
        except Exception:
            font = ImageFont.load_default()
        clean = re.sub(r"\s+", " ", (caption_text or "")).strip()[:92]
        lines = wrap_text(clean, 44, 2)
        line_h = 44
        total_h = len(lines) * line_h
        cy_start = out_height - bar_h + (bar_h - total_h) // 2 + line_h // 2
        for i, ln in enumerate(lines):
            cy = cy_start + i * line_h
            draw.text((out_width // 2 + 2, cy + 2), ln, fill=(0, 0, 0, 210), font=font, anchor="mm")
            draw.text((out_width // 2, cy), ln, fill=WHITE, font=font, anchor="mm")
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=95, optimize=True)
        return buf.getvalue()
    except Exception as e:
        print("Bottom caption overlay failed:", e)
        return img_bytes


def post_first_comment(post_id, comment_text):
    if not post_id or not comment_text:
        return False
    try:
        r = requests.post(
            f"https://graph.facebook.com/v21.0/{post_id}/comments",
            data={"message": comment_text, "access_token": TOKEN}, timeout=20,
        )
        print("First comment:", r.status_code)
        return r.status_code == 200
    except Exception as e:
        print("First comment failed:", e)
        return False


def publish_post_and_get_id(message, photo_ids=None):
    global _fb_recent_cache, last_post_ts
    payload = {"message": message, "access_token": TOKEN}
    if photo_ids:
        if isinstance(photo_ids, str):
            photo_ids = [photo_ids]
        for i, pid in enumerate(photo_ids[:10]):
            payload[f"attached_media[{i}]"] = json.dumps({"media_fbid": pid})
    res = requests.post(f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed", data=payload, timeout=30)
    print("Publish status:", res.status_code)
    print("Publish response:", res.text[:500])
    if res.status_code == 200:
        try:
            post_id = res.json().get("id")
        except Exception:
            post_id = None
        if post_id:
            recent_captions.append(message)
            last_post_ts = time.time()
            _fb_recent_cache = None
            print("FB post URL: https://facebook.com/" + str(post_id))
            return post_id
    err = f"❌ FB publish failed {res.status_code}: {res.text[:300]}"
    print(err)
    telegram_notify(err)
    return None


def publish_post(message, photo_ids=None):
    return publish_post_and_get_id(message, photo_ids) is not None


def _enforce_word_cap(message, max_words=90):
    lines = message.split("\n")
    hashtag_line = ""
    body_lines = []
    for l in lines:
        if l.strip().startswith("#"):
            hashtag_line = l.strip()
        else:
            body_lines.append(l)
    body = "\n".join(body_lines).strip()
    if len(body.split()) <= max_words:
        return message
    paragraphs = [p for p in body.split("\n\n") if p.strip()]
    if len(paragraphs) >= 2:
        rebuilt = paragraphs[0] + "\n\n" + paragraphs[-1]
    else:
        rebuilt = body
    if hashtag_line:
        rebuilt += "\n\n" + hashtag_line
    return rebuilt


def publish_with_images(message, images, source_name=None, first_comment=None, enable_rumor_disclaimer=False):
    global last_post_ts
    message = _enforce_word_cap(message, max_words=90)
    photo_ids = []
    first_image_bytes = None
    first_image_name = None
    for img_bytes, fname in images:
        if not img_bytes:
            continue
        if first_image_bytes is None:
            first_image_bytes = img_bytes
            first_image_name = fname
        pid = upload_photo_bytes(img_bytes, fname)
        if pid:
            photo_ids.append(pid)
    if enable_rumor_disclaimer:
        message = add_rumor_disclaimer(message)
    if source_name and "📸" not in message:
        message = message.rstrip() + f"\n\n📸 {source_name}"
    message = message.rstrip() + f"\n⚽ {BRAND} — {BRAND_TAGLINE}"

    post_id = publish_post_and_get_id(message, photo_ids if photo_ids else None)

    if not post_id and first_image_bytes:
        # Fallback: publish directly as a photo post
        print("Feed publish failed — trying direct /photos fallback...")
        mime = "image/jpeg" if (first_image_name or "").lower().endswith((".jpg", ".jpeg")) else "image/png"
        with io.BytesIO(first_image_bytes) as f:
            res = requests.post(
                f"https://graph.facebook.com/v21.0/{PAGE_ID}/photos",
                data={"message": message, "access_token": TOKEN},
                files={"source": (first_image_name or "post.jpg", f, mime)},
                timeout=60,
            )
        print("Direct photo publish:", res.status_code, res.text[:300])
        if res.status_code == 200:
            post_id = res.json().get("id") or res.json().get("post_id")
            if post_id:
                recent_captions.append(message)
                last_post_ts = time.time()
                _fb_recent_cache = None
                print("FB post URL: https://facebook.com/" + str(post_id))
                if first_comment and post_id:
                    post_first_comment(post_id, first_comment)
                telegram_notify(f"✅ <b>Posted (photo fallback)</b>\n{message[:250]}")
                return True

    if post_id:
        if first_comment:
            post_first_comment(post_id, first_comment)
        telegram_notify(f"✅ <b>Posted</b>\n{message[:250]}")
        return True
    return False


def get_article_images(chosen, entity_queries=None):
    images = []
    credits = []
    caption_line = (chosen.get("title") or "").strip()[:90]
    raw_article = download_image_bytes(chosen.get("image"))
    if not raw_article and chosen.get("link"):
        og = fetch_og_image(chosen["link"])
        raw_article = download_image_bytes(og)
    hd_article = photo_to_jpeg_bytes(raw_article)
    if hd_article:
        hd_article = add_bottom_caption_to_image(hd_article, caption_line)
        images.append((hd_article, "article_photo.jpg"))
        credits.append(chosen.get("source", "RSS"))
    if not images and entity_queries:
        for q in entity_queries[:2]:
            pimg = get_real_player_image_bytes(q)
            if pimg:
                pimg = add_bottom_caption_to_image(pimg, caption_line)
                images.append((pimg, "entity_player.jpg"))
                credits.append("TheSportsDB / Wikimedia")
    if not images:
        card = make_news_card(chosen["source"], chosen["title"], wrap_text(chosen["desc"], 56, 2), label="FOOTBALL NEWS")
        images.append((card, "news_card.png"))
        credits.append(BRAND)
    return images, " / ".join(sorted(set(credits)))
    # ================= PART 2: HELPERS, GRAPHICS, REELS, POSTS, MAIN =================

def sportsdb_hd(url):
    if not url or "thesportsdb.com" not in url:
        return url
    if re.search(r"/(tiny|small|medium|large)$", url):
        return re.sub(r"/(tiny|small|medium|large)$", "/large", url)
    return url.rstrip("/") + "/large"


def fetch_og_image(article_url):
    if not article_url:
        return None
    try:
        r = requests.get(article_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        if r.status_code != 200:
            return None
        html = r.text[:250000]
        patterns = [
            r'property=["\']og:image(?::url|:secure_url)?["\']\s+content=["\']([^"\']+)["\']',
            r'content=["\']([^"\']+)["\']\s+property=["\']og:image(?::url|:secure_url)?["\']',
            r'name=["\']twitter:image(?::src)?["\']\s+content=["\']([^"\']+)["\']',
            r'content=["\']([^"\']+)["\']\s+name=["\']twitter:image(?::src)?["\']',
        ]
        for pat in patterns:
            m = re.search(pat, html, re.I)
            if m:
                return m.group(1).strip()
    except Exception as e:
        print("OG image failed:", e)
    return None


def fetch_wikimedia_exact(query, limit=1):
    results = []
    if not query:
        return results
    try:
        r = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query", "generator": "search",
                "gsrsearch": f'"{query}" football', "gsrnamespace": 6,
                "gsrlimit": limit + 4, "prop": "imageinfo",
                "iiprop": "url|size", "iiurlwidth": 1920, "format": "json",
            },
            headers={"User-Agent": "GoalPostBot/1.0"}, timeout=25,
        )
        if r.status_code != 200:
            return results
        pages = (r.json().get("query") or {}).get("pages") or {}
        q_low = query.lower()
        for p in pages.values():
            title = (p.get("title") or "").lower()
            if q_low not in title and not any(w in title for w in q_low.split() if len(w) > 3):
                continue
            infos = p.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            if info.get("width") and info["width"] < 600:
                continue
            raw = download_image_bytes(info.get("thumburl") or info.get("url"))
            hd = photo_to_jpeg_bytes(raw)
            if hd:
                results.append(hd)
                if len(results) >= limit:
                    break
    except Exception as e:
        print("Wikimedia fetch failed:", e)
    return results


def get_real_player_photo(player_name):
    try:
        r = requests.get(
            f"https://www.thesportsdb.com/api/v1/json/3/searchplayers.php?p={urllib.parse.quote(player_name)}",
            timeout=20,
        )
        if r.status_code == 200:
            for p in (r.json().get("player") or []):
                pname = (p.get("strPlayer") or "").lower()
                if player_name.lower() not in pname and pname not in player_name.lower():
                    continue
                for field in ("strCutout", "strRender", "strThumb"):
                    u = p.get(field)
                    if u:
                        ir = requests.get(sportsdb_hd(u), timeout=25)
                        if ir.status_code == 200 and len(ir.content) > 2000:
                            return Image.open(io.BytesIO(ir.content)).convert("RGBA"), p
    except Exception as e:
        print("Player photo failed:", e)
    return None, None


def get_real_player_image_bytes(player_name):
    im, _ = get_real_player_photo(player_name)
    if im:
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        hd = photo_to_jpeg_bytes(buf.getvalue(), min_width=1000)
        if hd:
            return hd
    wm = fetch_wikimedia_exact(player_name, limit=1)
    return wm[0] if wm else None


def get_real_team_images(team_name):
    urls, team_info = [], {}
    try:
        r = requests.get(
            f"https://www.thesportsdb.com/api/v1/json/3/searchteams.php?t={urllib.parse.quote(team_name)}",
            timeout=20,
        )
        if r.status_code == 200:
            for t in (r.json().get("teams") or []):
                tname = (t.get("strTeam") or "").lower()
                if team_name.lower() in tname or tname in team_name.lower():
                    team_info = t
                    for field in ("strStadiumThumb", "strFanart1", "strTeamFanart1", "strTeamBadge"):
                        if t.get(field):
                            urls.append(sportsdb_hd(t[field]))
                    break
    except Exception as e:
        print("Team fetch failed:", e)
    images = []
    for u in urls[:2]:
        hd = photo_to_jpeg_bytes(download_image_bytes(u))
        if hd:
            images.append(hd)
    if not images:
        images.extend(fetch_wikimedia_exact(f"{team_name} stadium", limit=1))
    return images, team_info


def get_real_match_event_photo(home, away):
    try:
        r = requests.get(
            f"https://www.thesportsdb.com/api/v1/json/3/searchevents.php?e={urllib.parse.quote(f'{home} vs {away}')}",
            timeout=20,
        )
        if r.status_code == 200:
            for e in (r.json().get("event") or []):
                if e.get("strThumb"):
                    hd = photo_to_jpeg_bytes(download_image_bytes(sportsdb_hd(e["strThumb"])))
                    if hd:
                        return hd
    except Exception as e:
        print("Event photo failed:", e)
    return None


def get_current_coach(team_name):
    if not team_name:
        return ""
    norm = normalize_text(team_name)
    if norm in _coach_cache:
        return _coach_cache[norm]
    for k, v in COACH_OVERRIDES.items():
        if k in norm or norm in k:
            _coach_cache[norm] = v
            return v
    try:
        r = requests.get(
            f"https://www.thesportsdb.com/api/v1/json/3/searchteams.php?t={urllib.parse.quote(team_name)}",
            timeout=20,
        )
        if r.status_code == 200:
            teams = r.json().get("teams") or []
            if teams and (teams[0].get("strManager") or "").strip():
                _coach_cache[norm] = teams[0]["strManager"].strip()
                return _coach_cache[norm]
    except Exception:
        pass
    _coach_cache[norm] = ""
    return ""


def fetch_match_detail(match_id):
    if not match_id:
        return {}
    try:
        r = requests.get(
            f"https://api.football-data.org/v4/matches/{match_id}",
            headers={"X-Auth-Token": FOOTBALL_API_KEY}, timeout=20,
        )
        if r.status_code == 200:
            return r.json()
    except Exception as e:
        print("Match detail failed:", e)
    return {}


def extract_goals_with_assists(match_obj):
    out = []
    for g in ((match_obj or {}).get("goals") or []):
        minute = g.get("minute")
        injury = g.get("injuryTime")
        minute_str = f"{minute}+{injury}'" if injury else (f"{minute}'" if minute is not None else "")
        scorer = g.get("scorer")
        if isinstance(scorer, dict):
            scorer = scorer.get("name")
        assist = g.get("assist")
        if isinstance(assist, dict):
            assist = assist.get("name")
        team = g.get("team")
        if isinstance(team, dict):
            team = team.get("name")
        out.append({
            "minute": minute, "minute_str": minute_str,
            "scorer": scorer or "", "assist": assist or "",
            "team": team or "", "type": g.get("type") or "REGULAR",
        })
    return out


def format_goals_line(goals, limit=4):
    parts = []
    for g in (goals or [])[:limit]:
        sc, ast = g.get("scorer"), g.get("assist")
        if not sc:
            continue
        if g.get("type") == "OWN":
            sc = f"{sc} (OG)"
        elif g.get("type") == "PENALTY":
            sc = f"{sc} (pen)"
        if ast and g.get("type") not in ("OWN",):
            parts.append(f"⚽ {g.get('minute_str','')} {sc} (A: {ast})")
        else:
            parts.append(f"⚽ {g.get('minute_str','')} {sc}")
    return " | ".join(parts)


def to_png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def draw_pitch_lines(draw, W, H):
    draw.rectangle([20, 20, W - 20, H - 20], outline=(26, 52, 84), width=2)
    draw.line([(W // 2, 20), (W // 2, H - 20)], fill=(26, 52, 84), width=2)
    r = min(W, H) // 8
    draw.ellipse([W // 2 - r, H // 2 - r, W // 2 + r, H // 2 + r], outline=(26, 52, 84), width=2)


def make_match_graphic(league_name, home, away, score_line, status_label, home_crest, away_crest, subtitle="", goals=None, minute_text=""):
    W, H = 1200, 675
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    draw_pitch_lines(draw, W, H)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    draw.text((70, 52), league_name.upper()[:42], fill=GREEN, font=small, anchor="lm")
    draw.text((W - 40, 52), BRAND, fill=WHITE, font=small, anchor="rm")
    draw.text((W / 2, 260), score_line, fill=WHITE, font=big, anchor="mm")
    draw.text((280, 400), home[:18], fill=WHITE, font=med, anchor="mm")
    draw.text((920, 400), away[:18], fill=WHITE, font=med, anchor="mm")
    draw.text((W / 2, 460), status_label + (f" • {minute_text}" if minute_text else ""), fill=GREEN, font=small, anchor="mm")
    if subtitle:
        draw.text((W / 2, 510), subtitle[:70], fill=MUTED, font=tiny, anchor="mm")
    gl = format_goals_line(goals or [])
    if gl:
        for i, ln in enumerate(wrap_text(gl, 78, 2)):
            draw.text((W / 2, 560 + i * 30), ln, fill=WHITE, font=tiny, anchor="mm")
    for url, pos in ((home_crest, (120, 130)), (away_crest, (W - 280, 130))):
        if not url:
            continue
        try:
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            c = Image.open(io.BytesIO(r.content)).convert("RGBA")
            c.thumbnail((160, 160))
            img.paste(c, pos, c)
        except Exception:
            pass
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)


def make_goals_card(home, away, goals, league_name=""):
    W, H = 1200, 675
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    draw_pitch_lines(draw, W, H)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    draw.text((70, 52), "GOALS & ASSISTS", fill=GREEN, font=small, anchor="lm")
    draw.text((W - 40, 52), BRAND, fill=WHITE, font=small, anchor="rm")
    draw.text((W / 2, 120), f"{home} vs {away}"[:50], fill=WHITE, font=med, anchor="mm")
    if league_name:
        draw.text((W / 2, 170), league_name.upper()[:50], fill=MUTED, font=tiny, anchor="mm")
    y = 240
    for g in goals[:7]:
        sc = g.get("scorer") or ""
        if not sc:
            continue
        label = f"⚽ {g.get('minute_str','')} {sc}"
        if g.get("assist") and g.get("type") not in ("OWN",):
            label += f"   🎯 Assist: {g['assist']}"
        draw.text((W / 2, y), label[:78], fill=WHITE, font=small, anchor="mm")
        y += 52
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)


def make_photo_card(top_label, title, body_lines, bg_bytes=None):
    W, H = 1200, 675
    if bg_bytes:
        try:
            bg = Image.open(io.BytesIO(bg_bytes)).convert("RGB")
            img = ImageOps.fit(bg, (W, H), method=Image.Resampling.LANCZOS)
            overlay = Image.new("RGBA", (W, H), (4, 10, 24, 175))
            img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        except Exception:
            img = Image.new("RGB", (W, H), NAVY)
    else:
        img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    big, med, small, tiny = load_fonts()
    draw.text((70, 52), top_label.upper()[:48], fill=GREEN, font=small, anchor="lm")
    draw.text((W - 40, 52), BRAND, fill=WHITE, font=small, anchor="rm")
    y = 170
    for ln in wrap_text(title, 34, 3):
        draw.text((W / 2, y), ln, fill=WHITE, font=med, anchor="mm")
        y += 58
    y += 20
    for ln in body_lines:
        draw.text((W / 2, y), ln, fill=WHITE, font=small, anchor="mm")
        y += 46
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)


def make_news_card(source_name, title, body_lines, bg_bytes=None, label="FOOTBALL NEWS"):
    W, H = 1200, 675
    if bg_bytes:
        try:
            bg = Image.open(io.BytesIO(bg_bytes)).convert("RGB")
            img = ImageOps.fit(bg, (W, H), method=Image.Resampling.LANCZOS)
            overlay = Image.new("RGBA", (W, H), (4, 10, 24, 175))
            img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        except Exception:
            img = Image.new("RGB", (W, H), NAVY_SOFT)
    else:
        img = Image.new("RGB", (W, H), NAVY_SOFT)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    big, med, small, tiny = load_fonts()
    draw.text((70, 52), f"{source_name.upper()} • {label}"[:58], fill=GREEN, font=small, anchor="lm")
    draw.text((W - 40, 52), BRAND, fill=WHITE, font=small, anchor="rm")
    y = 165
    for ln in wrap_text(title, 32, 3):
        draw.text((W / 2, y), ln, fill=WHITE, font=med, anchor="mm")
        y += 58
    y += 20
    for ln in body_lines:
        draw.text((W / 2, y), ln, fill=MUTED, font=small, anchor="mm")
        y += 44
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)


def make_table_graphic(league_name, rows, arrows=None):
    W, H = 1200, 680
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    draw.text((70, 52), f"{league_name.upper()} STANDINGS"[:45], fill=GREEN, font=small, anchor="lm")
    draw.text((W - 40, 52), BRAND, fill=WHITE, font=small, anchor="rm")
    xs = [90, 230, 760, 830, 900, 970, 1050, 1130]
    for h, x in zip(["#", "Team", "P", "W", "D", "L", "GD", "Pts"], xs):
        draw.text((x, 120), h, fill=GREEN, font=tiny, anchor="mm")
    y = 170
    for idx, r in enumerate(rows[:6], start=1):
        draw.text((xs[0], y), str(idx), fill=WHITE, font=tiny, anchor="mm")
        draw.text((150, y), r["team"][:22], fill=WHITE, font=tiny, anchor="lm")
        if arrows:
            arrow = arrows.get(r["team"], "")
            color = {"↑": GREEN, "↓": RED, "→": MUTED}.get(arrow, MUTED)
            draw.text((xs[1] + 230, y), arrow, fill=color, font=tiny, anchor="mm")
        for val, x in zip([r["played"], r["won"], r["draw"], r["lost"], r["gd"], r["pts"]], xs[2:]):
            draw.text((x, y), str(val), fill=WHITE, font=tiny, anchor="mm")
        y += 68
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)


def make_player_graphic(player_name, team_name, league_name, goals, assists, photo_img=None):
    W, H = 1200, 675
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    draw_pitch_lines(draw, W, H)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    draw.text((70, 52), f"{league_name.upper()} • PLAYER SPOTLIGHT"[:48], fill=GREEN, font=small, anchor="lm")
    draw.text((W - 40, 52), BRAND, fill=WHITE, font=small, anchor="rm")
    draw.text((60, 200), player_name[:24], fill=WHITE, font=big, anchor="lm")
    draw.text((60, 290), f"Club: {team_name}"[:36], fill=MUTED, font=med, anchor="lm")
    draw.text((60, 390), f"⚽ Goals: {goals}   🎯 Assists: {assists}", fill=GREEN, font=med, anchor="lm")
    if photo_img:
        try:
            p = photo_img.copy()
            p.thumbnail((460, 560))
            img.paste(p, (W - p.width - 40, (H - p.height) // 2), p)
        except Exception:
            pass
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)


def make_h2h_graphic(home, away, h2h_list, league_name=""):
    W, H = 1200, 675
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    draw.text((70, 52), f"{league_name.upper() if league_name else 'HEAD TO HEAD'}"[:45], fill=GREEN, font=small, anchor="lm")
    draw.text((W - 40, 52), BRAND, fill=WHITE, font=small, anchor="rm")
    draw.text((W / 2, 130), f"{home} vs {away}", fill=WHITE, font=med, anchor="mm")
    draw.text((W / 2, 190), "Recent meetings", fill=GREEN, font=tiny, anchor="mm")
    y = 250
    if h2h_list:
        for m in h2h_list[:5]:
            line = f"{m['date']}   {m['home']}  {m['home_score']}-{m['away_score']}  {m['away']}"
            draw.text((W / 2, y), line[:74], fill=WHITE, font=small, anchor="mm")
            y += 62
    else:
        draw.text((W / 2, y), "No previous meetings in current data", fill=MUTED, font=small, anchor="mm")
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)


def get_match_score(m):
    score = m.get("score", {}) or {}
    ft, rt, ht = score.get("fullTime") or {}, score.get("regularTime") or {}, score.get("halfTime") or {}
    hs, as_ = ft.get("home"), ft.get("away")
    if hs is None or as_ is None:
        hs, as_ = rt.get("home"), rt.get("away")
    if hs is None or as_ is None:
        hs, as_ = ht.get("home"), ht.get("away")
    return hs, as_


def get_h2h_matches(matches, team_a, team_b, limit=5):
    ta, tb = normalize_text(team_a), normalize_text(team_b)
    h2h = []
    for m in matches:
        if m.get("status") != "FINISHED" or ta == tb:
            continue
        h, a = normalize_text(m["homeTeam"]["name"]), normalize_text(m["awayTeam"]["name"])
        if ta in (h, a) and tb in (h, a):
            hs, as_ = get_match_score(m)
            if hs is not None and as_ is not None:
                h2h.append({
                    "date": (m.get("utcDate") or "")[:10],
                    "home": m["homeTeam"]["name"], "away": m["awayTeam"]["name"],
                    "home_score": hs, "away_score": as_,
                })
    h2h.sort(key=lambda x: x["date"], reverse=True)
    return h2h[:limit]


def fetch_all_matches(live_only=False):
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    matches = []
    if live_only:
        now = datetime.now(timezone.utc)
        date_from = (now - timedelta(days=2)).strftime("%Y-%m-%d")
        date_to = (now + timedelta(days=3)).strftime("%Y-%m-%d")
        try:
            r = requests.get(
                "https://api.football-data.org/v4/matches", headers=headers,
                params={"competitions": ",".join(LEAGUE_CODES), "dateFrom": date_from, "dateTo": date_to},
                timeout=20,
            )
            if r.status_code == 200:
                for m in r.json().get("matches", []):
                    code = m.get("competition", {}).get("code", "")
                    m["_league_code"] = code
                    m["_league_name"] = m.get("competition", {}).get("name", LEAGUE_NAMES.get(code, code))
                    matches.append(m)
                if matches:
                    return matches
        except Exception as e:
            print("Window fetch failed:", e)
    for code in LEAGUE_CODES:
        try:
            r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/matches", headers=headers, timeout=20)
            if r.status_code == 200:
                data = r.json()
                comp_name = data.get("competition", {}).get("name", LEAGUE_NAMES.get(code, code))
                for m in data.get("matches", []):
                    m["_league_code"] = code
                    m["_league_name"] = comp_name
                    matches.append(m)
            time.sleep(1.2)
        except Exception as e:
            print(f"{code} fetch failed:", e)
    return matches


def match_status_label(status):
    return {
        "FINISHED": "FULL TIME", "IN_PLAY": "LIVE", "PAUSED": "HALF TIME",
        "SCHEDULED": "UPCOMING", "TIMED": "UPCOMING",
    }.get(status, status)


def get_local_team_form(matches, team_name, code, limit=5):
    tl = normalize_text(team_name)
    finished = []
    for m in matches:
        if m.get("_league_code") != code or m.get("status") != "FINISHED":
            continue
        h, a = normalize_text(m["homeTeam"]["name"]), normalize_text(m["awayTeam"]["name"])
        if tl in (h, a) and m.get("utcDate"):
            finished.append((m["utcDate"], m, h, a))
    finished.sort(key=lambda x: x[0], reverse=True)
    results, details = [], []
    gf = ga = 0
    for _, m, h, a in finished[:limit]:
        hs, as_ = get_match_score(m)
        if hs is None or as_ is None:
            continue
        dt = m.get("utcDate", "")[:10]
        if tl == h:
            gf, ga = gf + hs, ga + as_
            res = "W" if hs > as_ else "D" if hs == as_ else "L"
            details.append(f"{res} {hs}-{as_} vs {m['awayTeam']['name']} ({dt})")
        else:
            gf, ga = gf + as_, ga + hs
            res = "W" if as_ > hs else "D" if as_ == hs else "L"
            details.append(f"{res} {as_}-{hs} vs {m['homeTeam']['name']} ({dt})")
        results.append(res)
    return {"form": "".join(results) if results else "N/A", "gf": gf, "ga": ga, "details": details}


def get_team_standing_info(code, team_name):
    if not code or not team_name:
        return ""
    if code not in _standings_cache:
        try:
            r = requests.get(
                f"https://api.football-data.org/v4/competitions/{code}/standings",
                headers={"X-Auth-Token": FOOTBALL_API_KEY}, timeout=20,
            )
            table = []
            if r.status_code == 200:
                for st in r.json().get("standings", []):
                    if st.get("type") == "TOTAL":
                        table = st.get("table", [])
                        break
            _standings_cache[code] = table
        except Exception:
            _standings_cache[code] = []
    norm = normalize_text(team_name)
    for idx, row in enumerate(_standings_cache.get(code, [])):
        tname = normalize_text(row["team"]["name"])
        if norm in tname or tname in norm:
            return f"#{idx + 1} ({row['points']} pts)"
    return ""


def get_team_upcoming_fixtures(matches, team_name, code, limit=2):
    norm = normalize_text(team_name)
    now = datetime.now(timezone.utc)
    upcoming = []
    for m in matches:
        if m.get("_league_code") != code or m.get("status") not in ("SCHEDULED", "TIMED"):
            continue
        h, a = normalize_text(m["homeTeam"]["name"]), normalize_text(m["awayTeam"]["name"])
        if norm not in (h, a) or not m.get("utcDate"):
            continue
        dt = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
        if dt >= now:
            upcoming.append((dt, f"{m['homeTeam']['name']} vs {m['awayTeam']['name']} ({dt.strftime('%b %d')})"))
    upcoming.sort(key=lambda x: x[0])
    return "; ".join([x[1] for x in upcoming[:limit]])


def get_understat_xg(league_code):
    ust_code = UNDERSTAT_CODES.get(league_code)
    if not ust_code:
        return {}
    try:
        r = requests.get(f"https://understat.com/league/{ust_code}", headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        if r.status_code != 200:
            return {}
        m = re.search(r"var teamsData = JSON\.parse\('(.*?)'\);", r.text)
        if not m:
            return {}
        raw = re.sub(r"\\x([0-9a-fA-F]{2})", lambda x: chr(int(x.group(1), 16)), m.group(1))
        data = json.loads(raw)
        result = {}
        for _, tinfo in data.items():
            title = tinfo.get("title", "")
            hist = tinfo.get("history", [])
            if not hist:
                continue
            recent = hist[-5:]
            result[normalize_text(title)] = {
                "name": title,
                "xg_last5": round(sum(float(x.get("xG", 0)) for x in recent), 2),
                "xga_last5": round(sum(float(x.get("xGA", 0)) for x in recent), 2),
                "form_pts_last5": sum(3 if x.get("result") == "w" else 1 if x.get("result") == "d" else 0 for x in recent),
            }
        return result
    except Exception as e:
        print("Understat failed:", e)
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
    for fn in (
        lambda s: parsedate_to_datetime(s.strip()),
        lambda s: datetime.fromisoformat(s.strip().replace("Z", "+00:00")),
    ):
        try:
            dt = fn(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except Exception:
            pass
    return 0.0


def extract_image_from_item(item, desc_raw):
    for child in item:
        tag = child.tag.lower()
        if "thumbnail" in tag and child.attrib.get("url"):
            return child.attrib["url"]
        if "content" in tag and child.attrib.get("url"):
            url = child.attrib["url"]
            if url.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) or "image" in child.attrib.get("type", ""):
                return url
        if tag.endswith("enclosure") and "image" in child.attrib.get("type", ""):
            return child.attrib.get("url")
    if desc_raw:
        mm = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', desc_raw)
        if mm:
            return mm.group(1)
    return None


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
                desc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", desc_raw)).strip()[:800]
                link = (item.findtext("link") or "").strip()
                pub_ts = parse_feed_date(item.findtext("pubDate") or item.findtext("date") or "")
                if not title or not link:
                    continue
                candidates.append({
                    "source": source_name, "title": title, "desc": desc,
                    "link": link, "norm_link": normalize_link(link),
                    "title_hash": hashlib.md5(normalize_text(title).encode()).hexdigest()[:12],
                    "sig": story_signature(title, desc),
                    "entities": extract_entities(title + " " + desc),
                    "tokens": token_set(title + " " + desc),
                    "pub_ts": pub_ts, "image": extract_image_from_item(item, desc_raw),
                })
            for entry in root.findall("{http://www.w3.org/2005/Atom}entry"):
                title = (entry.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
                desc_raw = (entry.findtext("{http://www.w3.org/2005/Atom}summary") or "").strip()
                desc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", desc_raw)).strip()[:800]
                link = ""
                for l in entry.findall("{http://www.w3.org/2005/Atom}link"):
                    if l.attrib.get("rel") in (None, "alternate") and l.attrib.get("href"):
                        link = l.attrib["href"]
                        break
                pub_ts = parse_feed_date(
                    entry.findtext("{http://www.w3.org/2005/Atom}published")
                    or entry.findtext("{http://www.w3.org/2005/Atom}updated") or ""
                )
                if not title or not link:
                    continue
                candidates.append({
                    "source": source_name, "title": title, "desc": desc,
                    "link": link, "norm_link": normalize_link(link),
                    "title_hash": hashlib.md5(normalize_text(title).encode()).hexdigest()[:12],
                    "sig": story_signature(title, desc),
                    "entities": extract_entities(title + " " + desc),
                    "tokens": token_set(title + " " + desc),
                    "pub_ts": pub_ts, "image": None,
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
    team_tokens = {w for t in team_names for w in token_set(t) if len(w) >= 4}
    if not team_tokens:
        return ""
    for c in sorted(items, key=lambda x: x.get("pub_ts", 0), reverse=True):
        text = c["title"] + " " + c["desc"]
        if (team_tokens & token_set(text)) and kw_pattern.search(text):
            return f"{c['source']}: {c['title']} — {c['desc'][:260]}"
    return ""


def is_used_story(candidate):
    if f"news_{candidate['norm_link']}" in posted or f"title_{candidate['title_hash']}" in posted or f"sig_{candidate['sig']}" in posted:
        return True
    now = time.time()
    for meta in recent_meta[-100:]:
        if now - float(meta.get("ts", 0)) > 72 * 3600:
            continue
        if entity_pair_duplicate(candidate["entities"], set(meta.get("entities", []))):
            return True
        if is_similar_text(candidate["title"], meta.get("title", ""), 0.70, 0.45):
            return True
        if candidate["tokens"] and set(meta.get("tokens", [])) and jaccard(candidate["tokens"], set(meta.get("tokens", []))) >= 0.50:
            return True
    return False


def filter_fresh_and_clustered(candidates):
    now = time.time()
    recent = [c for c in candidates if c.get("pub_ts", 0) and now - c["pub_ts"] <= 48 * 3600]
    if not recent:
        recent = [c for c in candidates if c.get("pub_ts", 0) and now - c["pub_ts"] <= 7 * 86400] or candidates
    fresh = [c for c in recent if not is_used_story(c)]
    fresh.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c.get("desc", ""))), reverse=True)
    clustered = []
    for c in fresh:
        if not any(
            entity_pair_duplicate(c["entities"], k["entities"])
            or is_similar_text(c["title"], k["title"], 0.65, 0.40)
            or c["sig"] == k["sig"]
            for k in clustered
        ):
            clustered.append(c)
    return clustered


def mark_story_used(candidate):
    global last_news_ts
    posted.extend([f"news_{candidate['norm_link']}", f"title_{candidate['title_hash']}", f"sig_{candidate['sig']}"])
    recent_meta.append({
        "title": candidate["title"],
        "entities": list(candidate["entities"]),
        "tokens": list(candidate["tokens"])[:40],
        "ts": candidate.get("pub_ts") or time.time(),
    })
    if candidate.get("pub_ts", 0) > last_news_ts:
        last_news_ts = candidate["pub_ts"]


def detect_league_code(text):
    t = (text or "").lower()
    for k, v in {
        "premier league": "PL", "epl": "PL", "la liga": "PD", "laliga": "PD",
        "bundesliga": "BL1", "serie a": "SA", "ligue 1": "FL1",
        "champions league": "CL", "ucl": "CL", "europa league": "EL", "uel": "EL",
    }.items():
        if k in t:
            return v
    return None


def news_extra_hashtags(rep, max_tier, distinct_sources):
    text = (rep.get("title", "") + " " + rep.get("desc", "")).lower()
    tags = []
    code = detect_league_code(text)
    if code and code in LEAGUE_TAGS:
        tags.extend(LEAGUE_TAGS[code][:1])
    for club, tag in TOP_CLUB_TAGS.items():
        if club in text and tag not in tags:
            tags.append(tag)
        if len(tags) >= 3:
            break
    if re.search(r"(transfer|sign|loan|bid|contract|deal|joins|unveil)", text, re.I):
        tags.append("#TransferNews")
    if re.search(r"(injur|ruled out|return|fitness|doubt)", text, re.I):
        tags.append("#InjuryNews")
    tags.append("#Football")
    if max_tier >= 4 or distinct_sources >= 2:
        tags.append("#TheGoalPost")
    seen, clean = set(), []
    for t in tags:
        if t.lower() not in seen:
            seen.add(t.lower())
            clean.append(t)
    return clean[:5]


def group_story_clusters(items):
    clusters = []
    for c in items:
        for cl in clusters:
            rep = cl[0]
            if (
                entity_pair_duplicate(c["entities"], rep["entities"])
                or is_similar_text(c["title"], rep["title"], 0.65, 0.40)
                or c["sig"] == rep["sig"]
            ):
                cl.append(c)
                break
        else:
            clusters.append([c])
    return clusters


def get_unused_fresh_news(max_hours=24):
    now = time.time()
    items = get_cached_rss()
    recent = [c for c in items if c.get("pub_ts", 0) and now - c["pub_ts"] <= max_hours * 3600]
    if not recent:
        recent = [c for c in items if c.get("pub_ts", 0) and now - c["pub_ts"] <= 48 * 3600]
    return [c for c in recent if not is_used_story(c)]


def select_top_trending_news():
    fresh = get_unused_fresh_news(24) or get_unused_fresh_news(48)
    if not fresh:
        return None
    scored, now = [], time.time()
    for cl in group_story_clusters(fresh):
        distinct_sources = len({c["source"] for c in cl})
        max_tier = max(SOURCE_TIERS.get(c["source"], 2) for c in cl)
        if max_tier < 3 and distinct_sources < 2:
            continue
        rep = max(cl, key=lambda c: (SOURCE_TIERS.get(c["source"], 2), c.get("pub_ts", 0), bool(c.get("image"))))
        imp = len(IMPORTANCE_KW.findall(rep.get("title", "") + " " + rep.get("desc", "")))
        recency = max(0.0, 10.0 - min(max(0.0, (now - float(rep.get("pub_ts") or now)) / 3600.0), 10.0))
        score = max_tier * 10 + distinct_sources * 8 + min(imp, 5) * 2 + recency + (3 if rep.get("image") else 0)
        scored.append((score, rep, cl, max_tier, distinct_sources))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1], scored[0][2], scored[0][3], scored[0][4], scored[0][0]


def short_caption_prompt(kind, source, title, desc, extra_context="", league_code=None, max_words=55):
    extra_tags = LEAGUE_TAGS.get(league_code, []) if league_code else []
    tag_hint = ", ".join(extra_tags[:2] + ["#Football", "#TheGoalPost"])
    avoid = "; ".join(m.get("title", "") for m in recent_meta[-5:])
    banned = ", ".join(BANNED_PHRASES)
    return f"""You are the football editor for THEGOALPOST — Football, Beyond the 90 Minutes.

TYPE: {kind}
SOURCE: {source}
HEADLINE: {title}
DETAILS: {desc}
EXTRA CONTEXT: {extra_context}
RECENT POSTED (do not repeat): {avoid}

Write a SHORT Facebook caption in football-broadcast English.

HARD RULES:
1. Body text (excluding hashtags) MUST be under {max_words} words.
2. Structure: ONE hook line with 1-2 emojis -> ONE fact sentence -> ONE fan question.
3. NEVER use: {banned}.
4. Only mention players/coaches/clubs in DETAILS or EXTRA CONTEXT. Never invent names/fees/injuries.
5. If scorer/assist provided, name them with minute. If NOT provided, do not mention scorers.
6. End with 3-5 hashtags ONLY, from: {tag_hint}.
7. Output ONLY the caption body."""


# ---------------- REELS ----------------

def paste_watermark(img, max_size=180, margin=30):
    if not os.path.exists(LOGO_PATH):
        return img
    try:
        logo = Image.open(LOGO_PATH).convert("RGBA")
        logo.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        img.paste(logo, (img.size[0] - logo.width - margin, margin), logo)
    except Exception as e:
        print("Watermark failed:", e)
    return img


def make_vertical_frame(photo_bytes, title, subtitle, accent=None):
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), NAVY)
    if photo_bytes:
        try:
            bg = ImageOps.fit(Image.open(io.BytesIO(photo_bytes)).convert("RGB"), (W, H), method=Image.Resampling.LANCZOS)
            img = Image.alpha_composite(bg.convert("RGBA"), Image.new("RGBA", (W, H), (4, 10, 24, 175))).convert("RGB")
        except Exception:
            pass
    draw = ImageDraw.Draw(img)
    try:
        big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 96)
        med = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 62)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 42)
    except Exception:
        f = ImageFont.load_default()
        big = med = small = f
    draw.rectangle([0, 0, W, 30], fill=GREEN)
    draw.text((W / 2, 90), BRAND, fill=WHITE, font=med, anchor="mm")
    draw.text((W / 2, 150), BRAND_TAGLINE, fill=GREEN, font=small, anchor="mm")
    y = H // 2 - 120
    for ln in wrap_text(title, 22, 4):
        draw.text((W / 2, y), ln, fill=WHITE, font=big, anchor="mm")
        y += 110
    y += 40
    for ln in wrap_text(subtitle, 34, 3):
        draw.text((W / 2, y), ln, fill=accent or GREEN, font=med, anchor="mm")
        y += 80
    draw.rectangle([0, H - 30, W, H], fill=GREEN)
    draw.text((W / 2, H - 90), "⚽ Follow for more", fill=WHITE, font=small, anchor="mm")
    draw.text((W / 2, H - 160), BRAND_FOOTER, fill=MUTED, font=small, anchor="mm")
    return to_png_bytes(paste_watermark(img))


def make_vertical_match_frame(comp, home, away, score_line, status_label, home_crest, away_crest, goals=None):
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    draw_pitch_lines(draw, W, H)
    try:
        big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 130)
        med = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 68)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 48)
        tiny = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
    except Exception:
        f = ImageFont.load_default()
        big = med = small = tiny = f
    draw.rectangle([0, 0, W, 30], fill=GREEN)
    draw.text((W / 2, 100), BRAND, fill=WHITE, font=med, anchor="mm")
    draw.text((W / 2, 170), comp.upper()[:40], fill=GREEN, font=small, anchor="mm")
    draw.text((W / 2, 640), score_line, fill=WHITE, font=big, anchor="mm")
    draw.text((W / 2, 760), status_label, fill=GREEN, font=med, anchor="mm")
    draw.text((270, 980), home[:14], fill=WHITE, font=small, anchor="mm")
    draw.text((W - 270, 980), away[:14], fill=WHITE, font=small, anchor="mm")
    for url, pos in ((home_crest, (180, 700)), (away_crest, (W - 360, 700))):
        if not url:
            continue
        try:
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            c = Image.open(io.BytesIO(r.content)).convert("RGBA")
            c.thumbnail((180, 180))
            img.paste(c, pos, c)
        except Exception:
            pass
    gl = format_goals_line(goals or [], limit=3)
    if gl:
        for i, ln in enumerate(wrap_text(gl, 36, 3)):
            draw.text((W / 2, 1180 + i * 55), ln, fill=WHITE, font=tiny, anchor="mm")
    draw.rectangle([0, H - 30, W, H], fill=GREEN)
    draw.text((W / 2, H - 90), "⚽ Follow for more", fill=WHITE, font=small, anchor="mm")
    draw.text((W / 2, H - 160), BRAND_FOOTER, fill=MUTED, font=small, anchor="mm")
    return to_png_bytes(paste_watermark(img))


def build_reel_video(frame_bytes_list, out_path, per_frame_sec=3, audio_profile="match", music_path=None):
    try:
        tmp_dir = "/tmp/reel_frames"
        os.makedirs(tmp_dir, exist_ok=True)
        frame_files = []
        for i, fb in enumerate(frame_bytes_list):
            p = os.path.join(tmp_dir, f"f{i}.png")
            with open(p, "wb") as f:
                f.write(fb)
            frame_files.append(p)
        if not frame_files:
            return False
        n = len(frame_files)
        total_dur = n * per_frame_sec
        if music_path is None:
            music_path = MUSIC_MAP.get(AUDIO_PROFILE_TO_MUSIC.get(audio_profile, "default"))
        use_music = bool(music_path) and os.path.exists(music_path)
        print(f"Reel audio: {'music -> ' + music_path if use_music else 'synthetic fallback'}")
        cmd = ["ffmpeg", "-y"]
        for p in frame_files:
            cmd += ["-loop", "1", "-t", str(per_frame_sec), "-i", p]
        if use_music:
            cmd += ["-stream_loop", "-1", "-i", music_path]
        else:
            cmd += ["-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.05:duration={total_dur}"]
            cmd += ["-f", "lavfi", "-i", f"sine=frequency=90:duration={total_dur}"]
            cmd += ["-f", "lavfi", "-i", f"sine=frequency=180:duration={total_dur}"]
        concat_inputs = "".join([f"[{i}:v]" for i in range(n)])
        fade_out_start = max(0.0, total_dur - 0.8)
        if use_music:
            filter_complex = (
                f"{concat_inputs}concat=n={n}:v=1:a=0,fps=30,format=yuv420p[v];"
                f"[{n}:a]volume={MUSIC_VOLUME_FRAMES},afade=t=in:st=0:d=0.5,"
                f"afade=t=out:st={fade_out_start}:d=0.8[aout]"
            )
        else:
            filter_complex = (
                f"{concat_inputs}concat=n={n}:v=1:a=0,fps=30,format=yuv420p[v];"
                f"[{n}:a]volume=0.4[n1];[{n+1}:a]volume=0.16[a1];[{n+2}:a]volume=0.08[a2];"
                f"[n1][a1][a2]amix=inputs=3:duration=longest,lowpass=f=1200,"
                f"afade=t=in:st=0:d=0.5,afade=t=out:st={fade_out_start}:d=0.8[aout]"
            )
        cmd += ["-filter_complex", filter_complex, "-map", "[v]", "-map", "[aout]"]
        cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "22", "-r", "30"]
        cmd += ["-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", "-shortest", "-movflags", "+faststart", out_path]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if res.returncode != 0:
            print("ffmpeg failed:", res.stderr[-500:])
            return False
        return os.path.exists(out_path) and os.path.getsize(out_path) > 10000
    except Exception as e:
        print("Reel build failed:", e)
        return False


def has_audio_stream(path):
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=30,
        )
        return bool(r.stdout.strip())
    except Exception:
        return False


def get_highlight_video_url(date_str):
    try:
        r = requests.get(f"https://www.thesportsdb.com/api/v1/json/3/eventshighlights.php?d={date_str}", timeout=20)
        if r.status_code != 200:
            return None
        data = r.json()
        for e in (data.get("event") or data.get("events") or []):
            vid = e.get("strVideo")
            if vid and ("youtube.com" in vid or "youtu.be" in vid):
                return {
                    "url": vid,
                    "title": e.get("strEvent") or e.get("strFilename") or "Football Highlights",
                    "home": e.get("strHomeTeam", ""),
                    "away": e.get("strAwayTeam", ""),
                    "score": f'{e.get("intHomeScore","?")}-{e.get("intAwayScore","?")}',
                    "league": e.get("strLeague", ""),
                }
    except Exception as e:
        print("Highlight lookup failed:", e)
    return None


def get_scorebat_highlights():
    try:
        r = requests.get("https://www.scorebat.com/video-api/v3/", headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
        if r.status_code != 200:
            return []
        data = r.json().get("response") or []
        out = []
        for item in data:
            title = item.get("title", "")
            date = item.get("date", "")
            for v in (item.get("videos") or []):
                embed = v.get("embed", "")
                mp4_m = re.search(r'https?://[^"\'\s<>]+\.mp4[^"\'\s<>]*', embed)
                src_m = re.search(r'src=["\']([^"\']+)["\']', embed)
                out.append({
                    "title": title,
                    "date": date,
                    "competition": item.get("competition", ""),
                    "mp4": mp4_m.group(0) if mp4_m else None,
                    "src": src_m.group(1) if src_m else None,
                    "embed": embed,
                })
        return out
    except Exception as e:
        print("ScoreBat fetch failed:", e)
        return []


def download_direct_mp4(url, out_path):
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60, stream=True)
        if r.status_code != 200:
            return None
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
        if os.path.exists(out_path) and os.path.getsize(out_path) > 50000:
            return out_path
    except Exception as e:
        print("Direct mp4 download failed:", e)
    return None


def extract_mp4_from_embed_page(url):
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=25)
        if r.status_code != 200:
            return None
        m = re.search(r'https?://[^"\'\s<>]+\.mp4[^"\'\s<>]*', r.text)
        if m:
            return m.group(0)
        m2 = re.search(r'["\'](https?://[^"\']+?\.m3u8[^"\']*)["\']', r.text)
        if m2:
            return m2.group(1)
    except Exception as e:
        print("Embed extract failed:", e)
    return None


def get_thesportsdb_recent_highlight():
    for days_back in range(0, 5):
        d = (datetime.now(timezone.utc) - timedelta(days=days_back)).strftime("%Y-%m-%d")
        hl = get_highlight_video_url(d)
        if hl:
            hl["date"] = d
            return hl
    return None


def download_youtube_clip_robust(url, out_path, max_seconds=15):
    clients = ["android_vr,web_safari,ios", "android,web", "tv"]
    for client in clients:
        try:
            cmd = [
                "yt-dlp",
                "-f", "best[height<=1080][ext=mp4]/best[height<=1080]/best",
                "--download-sections", "*10-25",
                "--force-keyframes-at-cuts",
                "--no-playlist",
                "--extractor-args", f"youtube:player_client={client}",
                "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36",
                "-o", out_path,
                url,
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if res.returncode == 0:
                base, folder = os.path.splitext(os.path.basename(out_path))[0], os.path.dirname(out_path)
                for f in os.listdir(folder):
                    if f.startswith(base) and f.endswith(".mp4"):
                        return os.path.join(folder, f)
        except Exception as e:
            print("yt-dlp client failed:", client, e)
    return None


def download_youtube_clip(url, out_path, max_seconds=15):
    try:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        cmd = [
            "yt-dlp",
            "-f", "best[height<=1080][ext=mp4]/best[height<=1080]/best",
            "--download-sections", "*8-23",
            "--force-keyframes-at-cuts",
            "--no-playlist",
            "--extractor-args", "youtube:player_client=android,web_safari",
            "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
            "-o", out_path,
            url,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if res.returncode != 0:
            print("yt-dlp failed:", res.stderr[-400:])
            return None
        base, folder = os.path.splitext(os.path.basename(out_path))[0], os.path.dirname(out_path)
        for f in os.listdir(folder):
            if f.startswith(base) and f.endswith(".mp4"):
                return os.path.join(folder, f)
        return out_path if os.path.exists(out_path) else None
    except Exception as e:
        print("YouTube clip failed:", e)
        return None


def make_vertical_clip_reel(clip_path, out_path, music_path=None, max_seconds=12):
    try:
        use_music = bool(music_path) and os.path.exists(music_path)
        has_logo = os.path.exists(LOGO_PATH)
        clip_has_audio = has_audio_stream(clip_path)
        cmd = ["ffmpeg", "-y", "-i", clip_path]
        next_idx, music_idx, logo_idx = 1, None, None
        if use_music:
            cmd += ["-stream_loop", "-1", "-i", music_path]
            music_idx = next_idx
            next_idx += 1
        if has_logo:
            cmd += ["-loop", "1", "-i", LOGO_PATH]
            logo_idx = next_idx
            next_idx += 1
        vf = "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30[vbase]"
        if has_logo:
            vf += f";[{logo_idx}:v]scale=180:-1,format=rgba[logo];[vbase][logo]overlay=W-w-30:30:shortest=1[v]"
        else:
            vf += ";[vbase]null[v]"
        map_audio = False
        if use_music and clip_has_audio:
            vf += (
                f";[0:a]volume={ORIGINAL_AUDIO_VOLUME}[orig];[{music_idx}:a]volume={MUSIC_VOLUME_DUCKED}[bgm];"
                "[orig][bgm]amix=inputs=2:duration=first:dropout_transition=2[a]"
            )
            map_audio = True
        elif use_music:
            vf += f";[{music_idx}:a]volume={MUSIC_VOLUME_FRAMES}[a]"
            map_audio = True
        elif clip_has_audio:
            vf += f";[0:a]volume={ORIGINAL_AUDIO_VOLUME}[a]"
            map_audio = True
        cmd += ["-filter_complex", vf, "-map", "[v]"]
        if map_audio:
            cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2"]
        else:
            cmd += ["-an"]
        cmd += ["-t", str(max_seconds), "-c:v", "libx264", "-preset", "fast", "-crf", "22", "-r", "30", "-movflags", "+faststart", out_path]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if res.returncode != 0:
            print("clip reel ffmpeg failed:", res.stderr[-500:])
            return False
        return os.path.exists(out_path) and os.path.getsize(out_path) > 10000
    except Exception as e:
        print("clip reel failed:", e)
        return False


def upload_reel_to_facebook(video_path, description):
    try:
        init = requests.post(
            f"https://graph.facebook.com/v21.0/{PAGE_ID}/video_reels",
            data={"upload_phase": "start", "access_token": TOKEN}, timeout=60,
        )
        if init.status_code != 200:
            print("Reel init failed:", init.text[:300])
            telegram_notify(f"❌ Reel init failed {init.status_code}: {init.text[:250]}")
            return None
        data = init.json()
        video_id, upload_url = data.get("video_id"), data.get("upload_url")
        if not video_id or not upload_url:
            return None
        with open(video_path, "rb") as f:
            up = requests.post(
                upload_url,
                headers={"Authorization": f"OAuth {TOKEN}", "offset": "0", "file_size": str(os.path.getsize(video_path))},
                data=f, timeout=300,
            )
        print("Reel upload:", up.status_code)
        if up.status_code not in (200, 201):
            return None
        fin = requests.post(
            f"https://graph.facebook.com/v21.0/{PAGE_ID}/video_reels",
            data={
                "upload_phase": "finish", "video_id": video_id,
                "description": description, "video_state": "PUBLISHED", "access_token": TOKEN,
            },
            timeout=60,
        )
        print("Reel finish:", fin.status_code, fin.text[:200])
        if fin.status_code == 200:
            return fin.json()
    except Exception as e:
        print("Reel upload exception:", e)
    return None


def register_reel_post():
    global last_post_ts, last_reel_ts
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    posted.append(f"reel_{today}_{int(time.time())}")
    last_post_ts = time.time()
    last_reel_ts = last_post_ts


def try_reel_live_match(matches):
    if not can_post_reel(REEL_MIN_GAP):
        return False
    live = [m for m in matches if m.get("status") in ("IN_PLAY", "PAUSED", "LIVE")]
    if not live:
        return False
    live.sort(key=lambda m: (m.get("_league_code") in EUROPEAN_CODES, m.get("utcDate", "")), reverse=True)
    m = live[0]
    hs, as_ = get_match_score(m)
    key = f"reel_live_{m['id']}_{m['status']}_{hs}_{as_}"
    if key in posted:
        return False
    detail = fetch_match_detail(m["id"])
    goals = extract_goals_with_assists(detail if detail else m)
    home, away = m["homeTeam"]["name"], m["awayTeam"]["name"]
    score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "LIVE"
    comp, status_label = m.get("_league_name", "Football"), match_status_label(m["status"])
    code, goal_text = m.get("_league_code"), format_goals_line(goals, limit=3)
    reel_desc = f"🔴 LIVE: {home} {score_line} {away}\n{goal_text}\nFollow {BRAND} for live football! ⚽"
    reel_desc = ensure_hashtags(reel_desc, LEAGUE_TAGS.get(code, [])) + f"\n{BRAND} — {BRAND_TAGLINE}"
    frames = [
        make_vertical_match_frame(comp, home, away, score_line, status_label,
                                  m["homeTeam"].get("crest"), m["awayTeam"].get("crest"), goals)
    ]
    if goals:
        frames.append(make_vertical_frame(None, "⚽ GOALS", goal_text or "", accent=GREEN))
    frames.append(make_vertical_frame(None, "Who wins this one?", f"{home} vs {away}", accent=YELLOW))
    out = "/tmp/reel_live.mp4"
    if not build_reel_video(frames, out, per_frame_sec=3, audio_profile="match"):
        return False
    if upload_reel_to_facebook(out, reel_desc):
        posted.append(key)
        register_reel_post()
        telegram_notify(f"🎬 <b>Live Reel posted</b>\n{home} {score_line} {away}")
        return True
    return False


def try_real_moment_reel(matches=None):
    if not can_post_reel(REEL_MIN_GAP):
        return False

    clip_path = "/tmp/real_clip.mp4"
    got = None
    title = "Football Highlights"
    home = ""
    away = ""
    score = ""

    # 1) Try ScoreBat latest real clips
    sb = get_scorebat_highlights()
    for item in sb[:10]:
        if item.get("mp4"):
            got = download_direct_mp4(item["mp4"], clip_path)
            if got:
                title = item.get("title") or title
                break
        if item.get("src"):
            mp4_url = extract_mp4_from_embed_page(item["src"])
            if mp4_url:
                got = download_direct_mp4(mp4_url, clip_path)
                if got:
                    title = item.get("title") or title
                    break
            got = download_youtube_clip_robust(item["src"], clip_path, 15)
            if got:
                title = item.get("title") or title
                break

    # 2) Try TheSportsDB last 5 days YouTube highlights
    if not got:
        hl = get_thesportsdb_recent_highlight()
        if hl:
            title = hl.get("title", title)
            home = hl.get("home", "")
            away = hl.get("away", "")
            score = hl.get("score", "")
            got = download_youtube_clip_robust(hl["url"], clip_path, 15)

    if not got:
        print("No real match clip available — skipping reel (no fake text reel).")
        return False

    key = f"realreel_{normalize_text(title)[:60]}_{datetime.now(timezone.utc).strftime('%Y-%m-%d_%H')}"
    if key in posted:
        print("Real reel already posted for this title this hour.")
        return False

    low = title.lower()
    music = MUSIC_MAP.get("goal") if ("goal" in low or "highlights" in low) else MUSIC_MAP.get("matchday")
    out_path = "/tmp/reel_real_moment.mp4"
    if not make_vertical_clip_reel(got, out_path, music_path=music, max_seconds=12):
        return False

    desc = f"🔥 {title}\n"
    if home and away:
        desc += f"{home} {score} {away}\n"
    desc += "\nWhat was the moment of the match? 👇"
    desc = ensure_hashtags(desc, ["#Highlights", "#Football"]) + f"\n{BRAND} — {BRAND_TAGLINE}"

    if upload_reel_to_facebook(out_path, desc):
        posted.append(key)
        register_reel_post()
        telegram_notify(f"🎬 <b>Real Match Reel posted</b>\n{title}")
        return True
    return False

def try_global_star_spotlight():
    if not can_post_reel(REEL_MIN_GAP):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if sum(1 for k in posted[-80:] if k.startswith(f"star_{today}")) >= 1:
        return False
    star = random.choice(GLOBAL_STARS)
    photo = get_real_player_image_bytes(star)
    club_hint = ""
    try:
        _, pinfo = get_real_player_photo(star)
        if pinfo:
            club_hint = (pinfo.get("strTeam") or "").strip()
    except Exception:
        pass
    fallback = f"⭐ {star}\n\n{club_hint or 'Football star'}\n\nStill the best? 👇"
    prompt = short_caption_prompt(
        "GLOBAL STAR SPOTLIGHT", BRAND,
        star + (f" — {club_hint}" if club_hint else ""),
        f"Global star spotlight on {star}. " + (f"Current club: {club_hint}." if club_hint else ""),
        "Global hook. Ask the world fan base a question. Max 35 words.", max_words=35,
    )
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=250, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#Football", "#" + star.replace(" ", "")])
    if is_duplicate_caption(msg, strict=True):
        return False
    key = f"star_{today}_{normalize_text(star).replace(' ', '_')}"
    frames = [
        make_vertical_frame(photo, star, club_hint or "Football star", accent=GREEN),
        make_vertical_frame(None, "Still the best?", "Your thoughts 👇", accent=YELLOW),
    ]
    out = "/tmp/reel_star.mp4"
    if build_reel_video(frames, out, per_frame_sec=3, audio_profile="star"):
        if upload_reel_to_facebook(out, msg + f"\n{BRAND} — {BRAND_TAGLINE}"):
            posted.append(key)
            register_reel_post()
            telegram_notify(f"🎬 <b>Star Reel posted</b>\n{star}")
            return True
    images = [(photo, "star_photo.jpg"),
              (make_photo_card(f"⭐ {star}", "Global Star Spotlight", wrap_text(msg, 40, 3), bg_bytes=photo), "star_card.png")]
    if publish_with_images(msg, [x for x in images if x[0]][:2], source_name=BRAND):
        posted.append(key)
        return True
    return False


# ---------------- IMAGE/NEWS POSTS ----------------

def try_live_match(matches):
    live = [m for m in matches if m.get("status") in ("IN_PLAY", "PAUSED", "LIVE")]
    if not live:
        return False
    live.sort(key=lambda m: (m.get("_league_code") in EUROPEAN_CODES, m.get("utcDate", "")), reverse=True)
    for m in live:
        hs, as_ = get_match_score(m)
        state_key = f"live_{m['id']}_{m['status']}_{hs}_{as_}"
        if state_key in posted or not can_post(LIVE_MIN_GAP):
            continue
        detail = fetch_match_detail(m["id"]) or m
        goals = extract_goals_with_assists(detail)
        minute_text = str(detail.get("minute") or m.get("minute") or "")
        if minute_text and not minute_text.endswith("'"):
            minute_text += "'"
        home, away = m["homeTeam"]["name"], m["awayTeam"]["name"]
        score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "LIVE"
        status_label = match_status_label(m["status"])
        comp, code = m.get("_league_name", "Football"), m.get("_league_code")
        goals_line = format_goals_line(goals)
        fallback = f"🔴 LIVE: {home} {score_line} {away} ({status_label})\n{goals_line}\n\nWho will win this one? 👇"
        prompt = short_caption_prompt(
            "LIVE MATCH UPDATE", "Football Data",
            f"LIVE: {home} {score_line} {away} | {comp}",
            f"Status: {status_label}. Minute: {minute_text or 'live'}. Score: {score_line}. Goals: {goals_line}.",
            "Mention exact scorers/assists shown above. Max 40 words.", code, max_words=40,
        )
        msg = ask_gemini(prompt, temperature=0.65, max_tokens=350, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []))
        if is_duplicate_caption(msg, strict=False):
            posted.append(state_key)
            continue
        images = [(make_match_graphic(comp, home, away, score_line, status_label,
                                      m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
                                      "LIVE MATCH UPDATE", goals=goals, minute_text=minute_text), "live_score.png")]
        if goals:
            images.append((make_goals_card(home, away, goals, comp), "live_goals.png"))
        if publish_with_images(msg, images[:4], source_name=BRAND):
            posted.append(state_key)
            return True
        return False
    return False


def try_post_match(matches):
    if not can_post(NEWS_MIN_GAP):
        return False
    now = datetime.now(timezone.utc)
    finished = []
    for m in matches:
        if m.get("status") != "FINISHED" or not m.get("utcDate"):
            continue
        dt = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
        key = f"post_{m['id']}"
        if now - timedelta(hours=14) <= dt <= now and key not in posted:
            finished.append((dt, m, key))
    if not finished:
        return False
    finished.sort(key=lambda x: (x[1].get("_league_code") in EUROPEAN_CODES, x[0].timestamp()), reverse=True)
    _, m, key = finished[0]
    detail = fetch_match_detail(m["id"]) or m
    goals = extract_goals_with_assists(detail)
    home, away = m["homeTeam"]["name"], m["awayTeam"]["name"]
    hs, as_ = get_match_score(detail)
    if hs is None or as_ is None:
        return False
    code, comp = m.get("_league_code", ""), m.get("_league_name", "League")
    score_line, goals_line = f"{hs} - {as_}", format_goals_line(goals, limit=6)
    extra = (
        f"Goals: {goals_line or 'None'}. Form: {home} {get_local_team_form(matches, home, code)['form']} | "
        f"{away} {get_local_team_form(matches, away, code)['form']}."
    )
    fallback = f"🏁 FT: {home} {score_line} {away}\n{goals_line}\n\nWhat did you make of the match? 👇"
    prompt = short_caption_prompt(
        "POST-MATCH SUMMARY", "Football Data",
        f"FT: {home} {score_line} {away} | {comp}",
        f"Full time. Scorers/Assists: {goals_line or 'None'}.", extra + " Max 75 words.", code, max_words=75,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=500, fallback_template=fallback)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#PostMatch"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    images = [(make_match_graphic(comp, home, away, score_line, "FULL TIME",
                                  m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
                                  "Post-Match Summary", goals=goals), "post_score.png")]
    if goals:
        images.append((make_goals_card(home, away, goals, comp), "post_goals.png"))
    h2h = get_h2h_matches(matches, home, away, limit=5)
    if h2h:
        images.append((make_h2h_graphic(home, away, h2h, comp), "post_h2h.png"))
    if publish_with_images(msg, images[:4], source_name=BRAND):
        posted.append(key)
        return True
    return False


def try_pre_match(matches):
    if not can_post(NEWS_MIN_GAP):
        return False
    now = datetime.now(timezone.utc)
    upcoming = []
    for m in matches:
        if m.get("status") not in ("SCHEDULED", "TIMED") or not m.get("utcDate"):
            continue
        dt = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
        key = f"pre_{m['id']}"
        if now <= dt <= now + timedelta(hours=2) and key not in posted:
            upcoming.append((dt, m, key))
    if not upcoming:
        return False
    upcoming.sort(key=lambda x: (x[1].get("_league_code") in EUROPEAN_CODES, -x[0].timestamp()), reverse=True)
    _, m, key = upcoming[0]
    home, away = m["homeTeam"]["name"], m["awayTeam"]["name"]
    code, comp = m.get("_league_code", ""), m.get("_league_name", "League")
    fallback = f"⚽ PREVIEW: {home} vs {away}\n\nYour prediction? 👇"
    prompt = short_caption_prompt(
        "PRE-MATCH PREVIEW", "Football Data",
        f"PREVIEW: {home} vs {away} | {comp}",
        f"Kickoff soon. Match upcoming.", "Add 1 bold score prediction. Max 65 words.", code, max_words=65,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=450, fallback_template=fallback)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#MatchPreview"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    images = [(make_match_graphic(comp, home, away, "VS", "PRE-MATCH PREVIEW",
                                  m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
                                  "Preview, Prediction & Form"), "pre_match.png")]
    h2h = get_h2h_matches(matches, home, away, limit=5)
    if h2h:
        images.append((make_h2h_graphic(home, away, h2h, comp), "pre_h2h.png"))
    if publish_with_images(msg, images[:4], source_name=BRAND):
        posted.append(key)
        return True
    return False


def try_breaking_news():
    if not can_post(NEWS_MIN_GAP):
        return False
    selected = select_top_trending_news()
    if not selected:
        print("No verified trending news eligible.")
        return False
    chosen, cluster, max_tier, distinct_sources, score = selected
    print(f"TRENDING #1: {chosen['title']} | source={chosen['source']} | tier={max_tier} | sources={distinct_sources}")
    extra_tags = news_extra_hashtags(chosen, max_tier, distinct_sources)
    fallback = f"🚨 TRENDING: {chosen['title']}\n\n{chosen['desc'][:150]}"
    prompt = short_caption_prompt(
        "TRENDING FOOTBALL NEWS", chosen["source"], chosen["title"], chosen["desc"],
        f"Corroborated by {distinct_sources} source(s). Use ONLY facts above. Max 55 words.", max_words=55,
    )
    msg = ask_gemini(prompt, temperature=0.6, max_tokens=380, fallback_template=fallback)
    msg = ensure_hashtags(msg, extra_tags)
    if is_duplicate_caption(msg, strict=True):
        for c in cluster:
            mark_story_used(c)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ {BRAND} — {BRAND_TAGLINE}"
    if publish_with_images(msg, images[:3], source_name=credit, first_comment=first_comment):
        for c in cluster:
            mark_story_used(c)
        return True
    return False


def try_transfer_rumour():
    if not can_post(NEWS_MIN_GAP):
        return False
    fresh = filter_fresh_and_clustered(get_cached_rss())
    if not fresh:
        return False
    kw = re.compile(r"(transfer|sign|loan|deal|here we go|official|bid|contract|unveil|target|move|joins|agree|fee|rumou?r)", re.I)
    matched = [c for c in fresh if kw.search(c["title"] + " " + c["desc"])]
    if not matched:
        return False
    matched.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c["desc"])), reverse=True)
    chosen = matched[0]
    fallback = f"🔄 TRANSFER: {chosen['title']}\n\n{chosen['desc'][:160]}"
    prompt = short_caption_prompt(
        "TRANSFER NEWS / RUMOUR", chosen["source"], chosen["title"], chosen["desc"],
        "Label official vs rumour clearly. Max 60 words.", max_words=60,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=400, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#TransferNews"])
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ {BRAND} — {BRAND_TAGLINE}"
    if publish_with_images(msg, images[:3], source_name=credit, first_comment=first_comment, enable_rumor_disclaimer=True):
        mark_story_used(chosen)
        return True
    return False


def try_interview_attitude():
    if not can_post(NEWS_MIN_GAP):
        return False
    fresh = filter_fresh_and_clustered(get_cached_rss())
    if not fresh:
        return False
    kw = re.compile(r"(interview|says|admits|reveals|boss|coach|manager|mentality|attitude|quotes|confident|warning|insists|demands|praises)", re.I)
    matched = [c for c in fresh if kw.search(c["title"] + " " + c["desc"])]
    if not matched:
        return False
    matched.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c["desc"])), reverse=True)
    chosen = matched[0]
    fallback = f"🎙️ {chosen['title']}\n\n{chosen['desc'][:160]}"
    prompt = short_caption_prompt(
        "INTERVIEW / GAME ATTITUDE", chosen["source"], chosen["title"], chosen["desc"],
        "Focus on quotes/mentality. Max 60 words.", max_words=60,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=400, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    if publish_with_images(msg, images[:3], source_name=credit):
        mark_story_used(chosen)
        return True
    return False


def try_tactical_analysis():
    if not can_post(NEWS_MIN_GAP):
        return False
    fresh = filter_fresh_and_clustered(fetch_rss_items(ANALYSIS_FEEDS))
    if not fresh:
        return False
    fresh.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c.get("desc", ""))), reverse=True)
    chosen = fresh[0]
    fallback = f"📋 TACTICS: {chosen['title']}\n\n{chosen['desc'][:160]}"
    prompt = short_caption_prompt(
        "TACTICAL ANALYSIS", chosen["source"], chosen["title"], chosen["desc"],
        "Explain formation/pressing briefly. Max 60 words.", max_words=60,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=400, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#Tactics"])
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    if publish_with_images(msg, images[:3], source_name=credit):
        mark_story_used(chosen)
        return True
    return False


def try_player_spotlight():
    if not can_post(NEWS_MIN_GAP):
        return False
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1", "CL"])
    try:
        r = requests.get(
            f"https://api.football-data.org/v4/competitions/{code}/scorers?limit=10",
            headers={"X-Auth-Token": FOOTBALL_API_KEY}, timeout=20,
        )
        if r.status_code != 200:
            return False
        scorers = r.json().get("scorers", [])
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
        p_name, team_name = s["player"]["name"], s["team"]["name"]
        goals, assists = s.get("goals", 0), s.get("assists", 0)
        league_name = LEAGUE_NAMES.get(code, code)
        fallback = f"🎯 {p_name} ({team_name})\n⚽ {goals} goals • 🎯 {assists} assists\n\nBest form in {league_name}? 👇"
        prompt = short_caption_prompt(
            "PLAYER SPOTLIGHT", "Football Data",
            f"{p_name} — {goals}G {assists}A",
            f"{p_name} ({team_name}): {goals} goals, {assists} assists in {league_name}.",
            "Max 50 words.", code, max_words=50,
        )
        msg = ask_gemini(prompt, temperature=0.7, max_tokens=350, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#TopScorer"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(key)
            return False
        images = []
        credits = [BRAND]
        real_b = get_real_player_image_bytes(p_name)
        if real_b:
            images.append((real_b, "player_real.jpg"))
            credits.append("TheSportsDB / Wikimedia")
        photo_img, _ = get_real_player_photo(p_name)
        images.append((make_player_graphic(p_name, team_name, league_name, goals, assists, photo_img), "player_card.png"))
        if publish_with_images(msg, images[:3], source_name=" / ".join(sorted(set(credits)))):
            posted.append(key)
            return True
    except Exception as e:
        print("Player spotlight failed:", e)
    return False


def try_team_performance_xg():
    if not can_post(NEWS_MIN_GAP):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"teamperf_{today}"
    if key in posted:
        return False
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1"])
    xg_map = get_understat_xg(code)
    if not xg_map:
        return False
    teams = sorted(xg_map.values(), key=lambda t: t["xg_last5"], reverse=True)
    top, low = teams[0], teams[-1]
    league_name = LEAGUE_NAMES.get(code, code)
    fallback = f"📊 {league_name} xG\n🔥 {top['name']} ({top['xg_last5']})\n📉 {low['name']} ({low['xg_last5']})\n\nWho bounces back? 👇"
    prompt = short_caption_prompt(
        "TEAM xG INSIGHT", "Understat",
        f"{league_name} xG Leaders",
        f"Best: {top['name']} xG {top['xg_last5']}. Struggling: {low['name']} xG {low['xg_last5']}.",
        "Max 45 words.", code, max_words=45,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=300, fallback_template=fallback)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#xG"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    images = [(make_photo_card(f"{league_name} • xG", "xG Leaders & Strugglers", wrap_text(msg, 55, 3)), "xg_card.png")]
    if publish_with_images(msg, images[:3], source_name=BRAND):
        posted.append(key)
        return True
    return False


def try_standings():
    global standings_snapshot
    if not can_post(NEWS_MIN_GAP):
        return False
    standings_codes = ["CL", "PL", "PD", "BL1", "SA", "FL1", "DED", "PPL"]
    code = standings_codes[datetime.now(timezone.utc).timetuple().tm_yday % len(standings_codes)]
    table_key = f"table_{code}_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if table_key in posted:
        return False
    try:
        r = requests.get(
            f"https://api.football-data.org/v4/competitions/{code}/standings",
            headers={"X-Auth-Token": FOOTBALL_API_KEY}, timeout=20,
        )
        if r.status_code != 200:
            return False
        total = None
        for st in r.json().get("standings", []):
            if st.get("type") == "TOTAL":
                total = st.get("table", [])
                break
        if not total:
            return False
        rows = [{
            "team": row["team"]["name"], "played": row["playedGames"],
            "won": row["won"], "draw": row["draw"], "lost": row["lost"],
            "gd": row["goalDifference"], "pts": row["points"],
        } for row in total[:6]]
        league_name = LEAGUE_NAMES.get(code, code)
        fallback = f"📊 {league_name} table\n🥇 {rows[0]['team']}\n🥈 {rows[1]['team'] if len(rows)>1 else ''}\n\nCan they hold on? 👇"
        prompt = short_caption_prompt(
            "STANDINGS UPDATE", "Football Data",
            f"{league_name} standings: {rows[0]['team']} top",
            f"Top 2: {rows[0]['team']}, {rows[1]['team'] if len(rows)>1 else ''}.",
            "Max 40 words.", code, max_words=40,
        )
        msg = ask_gemini(prompt, temperature=0.7, max_tokens=280, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#LeagueTable"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(table_key)
            return False
        images = [(make_table_graphic(league_name, rows), "table.png")]
        if publish_with_images(msg, images[:3], source_name=BRAND):
            posted.append(table_key)
            standings_snapshot[code] = [r["team"] for r in rows]
            return True
    except Exception as e:
        print("Standings failed:", e)
    return False


def try_team_stadium_vibe():
    if not can_post(NEWS_MIN_GAP):
        return False
    key = f"vibe_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if key in posted:
        return False
    team_name = random.choice(["Real Madrid", "Barcelona", "Manchester City", "Arsenal", "Bayern Munich", "Liverpool", "Inter Milan", "Paris Saint-Germain"])
    team_images, team_info = get_real_team_images(team_name)
    stadium = (team_info or {}).get("strStadium") or "home stadium"
    fallback = f"🏟️ {team_name} — {stadium}\n\nBest atmosphere in Europe? 👇"
    prompt = short_caption_prompt("STADIUM VIBE", BRAND, f"{team_name} at {stadium}", f"{team_name} home atmosphere.", "Max 35 words.", max_words=35)
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=250, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    images = [(make_photo_card(f"{team_name.upper()} • STADIUM", f"{team_name} — {stadium}", wrap_text(msg, 55, 3), bg_bytes=team_images[0] if team_images else None), "team_vibe.png")]
    if publish_with_images(msg, images[:3], source_name="TheSportsDB"):
        posted.append(key)
        return True
    return False


def try_crazy_football():
    if not can_post(NEWS_MIN_GAP):
        return False
    key = f"crazy_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if key in posted:
        return False
    fallback = "🤯 Football never stops surprising us — impossible comebacks, last-second winners! ⚽\n\nCraziest moment you've seen? 👇"
    msg = ask_gemini(
        "Write a SHORT, FUNNY football Facebook caption (max 45 words). Football only. Hook + funny lines + question + 3-4 hashtags. Output ONLY caption.",
        temperature=0.95, max_tokens=300, fallback_template=fallback,
    )
    msg = ensure_hashtags(msg, ["#ViralFootball"])
    if is_duplicate_caption(msg, strict=True):
        return False
    card = make_photo_card("CRAZY FOOTBALL", "Unbelievable Football Moments", wrap_text(msg, 55, 3))
    if publish_with_images(msg, [(card, "crazy_card.png")], source_name=BRAND):
        posted.append(key)
        return True
    return False


def try_weekly_roundup():
    if datetime.now(timezone.utc).weekday() != 6:
        return False
    week_key = f"weekly_{datetime.now(timezone.utc).strftime('%Y-W%W')}"
    if week_key in posted or not can_post(NEWS_MIN_GAP):
        return False
    titles_text = "; ".join([m.get("title", "") for m in recent_meta[-10:] if m.get("title")][-8:]) or "Top league clashes and transfers."
    prompt = f"Write a SHORT Sunday WEEK IN REVIEW caption (max 75 words). Topics: {titles_text}. Hook + highlights + question + hashtags. Output ONLY caption."
    fallback = "🗓️ WEEK IN REVIEW\n\nBig league battles, transfer buzz, title races heating up. ⚽🔥\n\nYour highlight of the week? 👇"
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=450, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#WeeklyRoundup", "#TheGoalPost", "#Football"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(week_key)
        return False
    card = make_photo_card("THEGOALPOST • WEEK IN REVIEW", "Weekly Football Recap", wrap_text(msg, 55, 3))
    if publish_with_images(msg, [(card, "weekly_roundup.png")], source_name=BRAND):
        posted.append(week_key)
        return True
    return False


def try_generic_football_update():
    now = datetime.now(timezone.utc)
    key = f"update_{now.strftime('%Y-%m-%d')}_{now.hour // 6}"
    if key in posted:
        return False
    fallback = "⚽ Tactics + mentality win big matches. High press, tempo control, calm under pressure = champions. 🏆\n\nFavourite tactical trend? 👇"
    prompt = short_caption_prompt("DAILY FOOTBALL INSIGHT", BRAND, "Daily Football Tactical Insight", "Short insight on tactics/mentality.", "Max 40 words.", max_words=40)
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=280, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    card = make_photo_card("THEGOALPOST • DAILY INSIGHT", "Football Tactical Insight", wrap_text(msg, 55, 3))
    if publish_with_images(msg, [(card, "daily_insight.png")], source_name=BRAND):
        posted.append(key)
        return True
    return False


def make_comparison_card(n1, t1, g1, a1, img1, n2, t2, g2, a2, img2, league_name):
    W, H = 1200, 675
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, W, 14], fill=GREEN)
    draw.text((W / 2, 60), f"{league_name.upper()} • VS"[:45], fill=GREEN, font=small, anchor="mm")
    draw.text((W - 40, 60), BRAND, fill=WHITE, font=small, anchor="rm")
    draw.line([(W // 2, 100), (W // 2, H - 100)], fill=(40, 68, 100), width=3)
    for pimg, pos in ((img1, (80, 110)), (img2, (W - 360, 110))):
        if not pimg:
            continue
        try:
            p = Image.open(io.BytesIO(pimg)).convert("RGBA")
            p.thumbnail((280, 280))
            img.paste(p, pos, p)
        except Exception:
            pass
    draw.text((W // 4, 420), n1[:16], fill=WHITE, font=med, anchor="mm")
    draw.text((3 * W // 4, 420), n2[:16], fill=WHITE, font=med, anchor="mm")
    draw.text((W // 4, 470), t1[:18], fill=MUTED, font=tiny, anchor="mm")
    draw.text((3 * W // 4, 470), t2[:18], fill=MUTED, font=tiny, anchor="mm")
    draw.text((W // 4, 530), f"⚽ {g1}  🎯 {a1}", fill=GREEN, font=small, anchor="mm")
    draw.text((3 * W // 4, 530), f"⚽ {g2}  🎯 {a2}", fill=GREEN, font=small, anchor="mm")
    draw.text((W / 2, H - 30), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)


def try_player_comparison():
    if not can_post(NEWS_MIN_GAP):
        return False
    key = f"compare_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if key in posted:
        return False
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1"])
    try:
        r = requests.get(
            f"https://api.football-data.org/v4/competitions/{code}/scorers?limit=10",
            headers={"X-Auth-Token": FOOTBALL_API_KEY}, timeout=20,
        )
        if r.status_code != 200:
            return False
        scorers = r.json().get("scorers", [])
        if len(scorers) < 2:
            return False
        s1, s2 = scorers[0], scorers[1]
        n1, t1, g1, a1 = s1["player"]["name"], s1["team"]["name"], s1.get("goals", 0), s1.get("assists", 0)
        n2, t2, g2, a2 = s2["player"]["name"], s2["team"]["name"], s2.get("goals", 0), s2.get("assists", 0)
        league_name = LEAGUE_NAMES.get(code, code)
        fallback = f"⚔️ {n1} vs {n2}\n\n{n1}: {g1}G {a1}A\n{n2}: {g2}G {a2}A\n\nWho's ahead? 👇"
        prompt = short_caption_prompt(
            "PLAYER COMPARISON", "Football Data", f"{n1} vs {n2}",
            f"{n1} ({t1}): {g1}G {a1}A. {n2} ({t2}): {g2}G {a2}A in {league_name}.",
            "Max 50 words.", code, max_words=50,
        )
        msg = ask_gemini(prompt, temperature=0.7, max_tokens=350, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#TopScorer"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(key)
            return False
        card = make_comparison_card(
            n1, t1, g1, a1, get_real_player_image_bytes(n1),
            n2, t2, g2, a2, get_real_player_image_bytes(n2), league_name,
        )
        if publish_with_images(msg, [(card, "compare.png")], source_name="TheSportsDB / Wikimedia"):
            posted.append(key)
            return True
    except Exception as e:
        print("Player comparison failed:", e)
    return False


def try_debate():
    if not can_post(NEWS_MIN_GAP):
        return False
    key = f"debate_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if key in posted:
        return False
    topic, question = random.choice(DEBATE_TOPICS)
    fallback = f"🗣️ {topic}\n{question}\n\nDrop your pick below 👇"
    prompt = short_caption_prompt("FAN DEBATE", BRAND, topic, question, "Short debate hook, max 40 words.", max_words=40)
    msg = ask_gemini(prompt, temperature=0.85, max_tokens=280, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#FootballDebate"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    card = make_photo_card("THEGOALPOST • DEBATE", topic, wrap_text(msg, 55, 3))
    if publish_with_images(msg, [(card, "debate.png")], source_name=BRAND):
        posted.append(key)
        return True
    return False


def main():
    global last_news_post_ts
    print("=== THEGOALPOST bot starting ===")
    check_token_expiry()
    matches = fetch_all_matches(live_only=True)
    print(f"Matches fetched: {len(matches)}")
    posted_any = False

    try:
        if try_live_match(matches):
            posted_any = True
            print("Live match update posted.")
    except Exception as e:
        print("Live match error:", e)

    try:
        if try_highlight_reel(matches):
            posted_any = True
            print("Highlight reel posted.")
        elif try_reel_live_match(matches):
            posted_any = True
            print("Live reel posted.")
        elif try_global_star_spotlight():
            posted_any = True
            print("Star reel posted.")
    except Exception as e:
        print("Reel error:", e)

    if can_post(NEWS_MIN_GAP):
        news_fns = (
            try_breaking_news, try_transfer_rumour, try_post_match, try_pre_match,
            try_interview_attitude, try_tactical_analysis, try_player_spotlight,
            try_team_performance_xg, try_standings, try_team_stadium_vibe,
            try_player_comparison, try_debate, try_weekly_roundup,
        )
        for fn in news_fns:
            try:
                ok = fn(matches) if fn.__code__.co_argcount == 1 else fn()
                if ok:
                    posted_any = True
                    last_news_post_ts = time.time()
                    print(f"News posted by {fn.__name__}")
                    break
            except Exception as e:
                print(f"{fn.__name__} error:", e)

    if not posted_any and can_post(NEWS_MIN_GAP):
        try:
            if try_generic_football_update():
                last_news_post_ts = time.time()
        except Exception as e:
            print("Generic update error:", e)

    save_history()
    print("=== Done ===")


if __name__ == "__main__":
    main()
