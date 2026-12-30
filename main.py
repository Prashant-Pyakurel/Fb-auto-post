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

# ============== LIMITS & SCHEDULE ==============
MAX_REELS_PER_DAY = 5
REEL_MIN_GAP = 1800          # 30 min between reels
NEWS_MIN_GAP = 6600          # ~110 min (with 30-min cron = every 2 hours)
LIVE_MIN_GAP = 300           # 5 min between live updates
LIVE_REEL_MIN_GAP = 1800

# ============== MUSIC ==============
MUSIC_DIR = "music"
MUSIC_VOLUME_FRAMES = 0.90       # music-only reels (clearly audible)
MUSIC_VOLUME_DUCKED = 0.35       # music mixed with clip audio
ORIGINAL_AUDIO_VOLUME = 0.75     # original clip crowd/commentary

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
    ("The Guardian Football", "https://www.theguardian.com/football/rss"),
    ("ESPN Soccer", "https://www.espn.com/espn/rss/soccer/news"),
    ("Football Italia", "https://www.football-italia.net/feed"),
    ("Football España", "https://www.football-espana.net/feed"),
    ("Get French Football News", "https://www.getfootballnewsfrance.com/feed"),
    ("Google News Transfers", "https://news.google.com/rss/search?q=football+transfer+news+when:2d&hl=en-US&gl=US&ceid=US:en"),
    ("Google News Fabrizio Romano", "https://news.google.com/rss/search?q=Fabrizio+Romano+transfer&hl=en-US&gl=US&ceid=US:en"),
    ("Bundesliga Official", "https://www.bundesliga.com/en/bundesliga/news/rss"),
    ("Premier League Official", "https://www.premierleague.com/news/rss"),
]

ANALYSIS_FEEDS = [
    ("Total Football Analysis", "https://totalfootballanalysis.com/feed"),
    ("Coaches' Voice", "https://www.coachesvoice.com/feed/"),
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
standings_snapshot = state.get("standings_snapshot", {})
last_token_check = state.get("last_token_check", "")
last_reel_ts = state.get("last_reel_ts", 0)
last_news_post_ts = state.get("last_news_post_ts", 0)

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
    fallback = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.0-flash-lite", "gemini-1.5-flash"]
    try:
        r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_KEY}", timeout=20)
        if r.status_code == 200:
            names = [
                m["name"].split("/")[-1] for m in r.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])
                and "gemini" in m["name"]
                and ("flash" in m["name"] or "pro" in m["name"])
            ]
            flash = [n for n in names if "flash" in n]
            ordered = flash + [n for n in names if n not in flash]
            if ordered:
                _models_cache = ordered[:5]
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
    print(res.text[:300])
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

def photo_to_jpeg_bytes(raw, min_width=1000, max_width=2048, quality=92):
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
    message = _enforce_word_cap(message, max_words=90)
    photo_ids = []
    for img_bytes, fname in images:
        if not img_bytes:
            continue
        pid = upload_photo_bytes(img_bytes, fname)
        if pid:
            photo_ids.append(pid)
    if enable_rumor_disclaimer:
        message = add_rumor_disclaimer(message)
    if source_name and "📸" not in message:
        message = message.rstrip() + f"\n\n📸 {source_name}"
    message = message.rstrip() + f"\n⚽ {BRAND} — {BRAND_TAGLINE}"
    post_id = publish_post_and_get_id(message, photo_ids if photo_ids else None)
    if post_id:
        if first_comment:
            post_first_comment(post_id, first_comment)
        telegram_notify(f"✅ <b>Posted</b>\n{message[:250]}")
        return True
    return False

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
        candidates = []
        patterns = [
            r'property=["\']og:image(?::url|:secure_url)?["\']\s+content=["\']([^"\']+)["\']',
            r'content=["\']([^"\']+)["\']\s+property=["\']og:image(?::url|:secure_url)?["\']',
            r'name=["\']twitter:image(?::src)?["\']\s+content=["\']([^"\']+)["\']',
            r'content=["\']([^"\']+)["\']\s+name=["\']twitter:image(?::src)?["\']',
        ]
        for pat in patterns:
            for m in re.finditer(pat, html, re.I):
                u = m.group(1).strip()
                if u and u not in candidates:
                    candidates.append(u)
        return candidates[0] if candidates else None
    except Exception as e:
        print("OG image failed:", e)
    return None

def fetch_wikimedia_exact(query, limit=1):
    results = []
    if not query:
        return results
    try:
        api = "https://commons.wikimedia.org/w/api.php"
        params = {
            "action": "query", "generator": "search",
            "gsrsearch": f'"{query}" football', "gsrnamespace": 6,
            "gsrlimit": limit + 4, "prop": "imageinfo",
            "iiprop": "url|size|extmetadata", "iiurlwidth": 1920, "format": "json",
        }
        r = requests.get(api, params=params, headers={"User-Agent": "GoalPostBot/1.0"}, timeout=25)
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
            orig_w = info.get("width") or 0
            if orig_w and orig_w < 600:
                continue
            url = info.get("thumburl") or info.get("url")
            if not url:
                continue
            raw = download_image_bytes(url)
            hd = photo_to_jpeg_bytes(raw)
            if hd:
                results.append(hd)
                if len(results) >= limit:
                    break
    except Exception as e:
        print("Wikimedia exact fetch failed:", e)
    return results

def get_real_player_photo(player_name):
    try:
        url = f"https://www.thesportsdb.com/api/v1/json/3/searchplayers.php?p={urllib.parse.quote(player_name)}"
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            players = r.json().get("player") or []
            for p in players:
                pname = (p.get("strPlayer") or "").lower()
                if player_name.lower() not in pname and pname not in player_name.lower():
                    continue
                for field in ("strCutout", "strRender", "strThumb"):
                    img_url = p.get(field)
                    if img_url:
                        img_url = sportsdb_hd(img_url)
                        ir = requests.get(img_url, timeout=25)
                        if ir.status_code == 200 and len(ir.content) > 2000:
                            return Image.open(io.BytesIO(ir.content)).convert("RGBA"), p
    except Exception as e:
        print("TheSportsDB player photo failed:", e)
    return None, None

def get_real_player_image_bytes(player_name):
    im, _ = get_real_player_photo(player_name)
    if im:
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        hd = photo_to_jpeg_bytes(buf.getvalue(), min_width=800)
        if hd:
            return hd
    wm = fetch_wikimedia_exact(player_name, limit=1)
    return wm[0] if wm else None

def get_real_team_images(team_name):
    urls = []
    team_info = {}
    try:
        url = f"https://www.thesportsdb.com/api/v1/json/3/searchteams.php?t={urllib.parse.quote(team_name)}"
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            teams = r.json().get("teams") or []
            for t in teams:
                tname = (t.get("strTeam") or "").lower()
                if team_name.lower() in tname or tname in team_name.lower():
                    team_info = t
                    for field in ("strStadiumThumb", "strFanart1", "strTeamFanart1", "strTeamBadge"):
                        u = t.get(field)
                        if u:
                            urls.append(sportsdb_hd(u))
                    break
    except Exception as e:
        print("TheSportsDB team fetch failed:", e)
    images = []
    for u in urls[:2]:
        raw = download_image_bytes(u)
        hd = photo_to_jpeg_bytes(raw)
        if hd:
            images.append(hd)
    if not images:
        images.extend(fetch_wikimedia_exact(f"{team_name} stadium", limit=1))
    return images, team_info

def get_real_match_event_photo(home, away):
    try:
        q = urllib.parse.quote(f"{home} vs {away}")
        r = requests.get(f"https://www.thesportsdb.com/api/v1/json/3/searchevents.php?e={q}", timeout=20)
        if r.status_code == 200:
            events = r.json().get("event") or []
            for e in events:
                thumb = e.get("strThumb")
                if thumb:
                    thumb = sportsdb_hd(thumb)
                    raw = download_image_bytes(thumb)
                    hd = photo_to_jpeg_bytes(raw)
                    if hd:
                        return hd
    except Exception as e:
        print("SportsDB event thumb failed:", e)
    return None

def get_current_coach(team_name):
    if not team_name:
        return ""
    norm_team = normalize_text(team_name)
    if norm_team in _coach_cache:
        return _coach_cache[norm_team]
    for k, v in COACH_OVERRIDES.items():
        if k in norm_team or norm_team in k:
            _coach_cache[norm_team] = v
            return v
    try:
        url = f"https://www.thesportsdb.com/api/v1/json/3/searchteams.php?t={urllib.parse.quote(team_name)}"
        r = requests.get(url, timeout=20)
        if r.status_code == 200:
            teams = r.json().get("teams") or []
            if teams:
                manager = (teams[0].get("strManager") or "").strip()
                if manager:
                    _coach_cache[norm_team] = manager
                    return manager
    except Exception as e:
        print("Coach lookup failed:", e)
    _coach_cache[norm_team] = ""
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
        print(f"Match detail status: {r.status_code} body={r.text[:200]}")
    except Exception as e:
        print("Match detail failed:", e)
    return {}

def extract_goals_with_assists(match_obj):
    goals_out = []
    goals = (match_obj or {}).get("goals") or []
    for g in goals:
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
        gtype = g.get("type") or "REGULAR"
        goals_out.append({
            "minute": minute, "minute_str": minute_str,
            "scorer": scorer or "", "assist": assist or "",
            "team": team or "", "type": gtype,
        })
    return goals_out

def format_goals_line(goals, limit=4):
    if not goals:
        return ""
    parts = []
    for g in goals[:limit]:
        sc = g["scorer"]
        ast = g["assist"]
        if not sc:
            continue
        if g["type"] == "OWN":
            sc = f"{sc} (OG)"
        elif g["type"] == "PENALTY":
            sc = f"{sc} (pen)"
        if ast and g["type"] not in ("OWN",):
            parts.append(f"⚽ {g['minute_str']} {sc} (A: {ast})")
        else:
            parts.append(f"⚽ {g['minute_str']} {sc}")
    return " | ".join(parts)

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
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    draw_pitch_lines(draw, W, H)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    draw.text((70, 52), league_name.upper()[:42], fill=GREEN, font=small, anchor="lm")
    draw.text((W - 40, 52), BRAND, fill=WHITE, font=small, anchor="rm")
    draw.text((W / 2, 250), score_line, fill=WHITE, font=big, anchor="mm")
    draw.text((280, 390), home[:18], fill=WHITE, font=med, anchor="mm")
    draw.text((920, 390), away[:18], fill=WHITE, font=med, anchor="mm")
    draw.text((W / 2, 440), status_label + (f" • {minute_text}" if minute_text else ""), fill=GREEN, font=small, anchor="mm")
    if subtitle:
        draw.text((W / 2, 490), subtitle[:70], fill=MUTED, font=tiny, anchor="mm")
    goals_line = format_goals_line(goals or [])
    if goals_line:
        lines = wrap_text(goals_line, 78, 2)
        gy = 535
        for ln in lines:
            draw.text((W / 2, gy), ln, fill=WHITE, font=tiny, anchor="mm")
            gy += 30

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

    paste_crest(home_crest, (120, 130))
    paste_crest(away_crest, (W - 120 - 160, 130))
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)

def make_goals_card(home, away, goals, league_name=""):
    W, H = 1200, 630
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
        ast = g.get("assist") or ""
        minute = g.get("minute_str") or ""
        if not sc:
            continue
        label = f"⚽ {minute} {sc}"
        if ast and g.get("type") not in ("OWN",):
            label += f"   🎯 Assist: {ast}"
        draw.text((W / 2, y), label[:78], fill=WHITE, font=small, anchor="mm")
        y += 52
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)

def make_photo_card(top_label, title, body_lines, bg_bytes=None):
    W, H = 1200, 630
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
    y = 160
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
    W, H = 1200, 630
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
    y = 150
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
    headers = ["#", "Team", "P", "W", "D", "L", "GD", "Pts"]
    xs = [90, 230, 760, 830, 900, 970, 1050, 1130]
    for h, x in zip(headers, xs):
        draw.text((x, 120), h, fill=GREEN, font=tiny, anchor="mm")
    y = 170
    for idx, r in enumerate(rows[:6], start=1):
        draw.text((xs[0], y), str(idx), fill=WHITE, font=tiny, anchor="mm")
        team_text = r["team"][:22]
        if arrows:
            arrow = arrows.get(r["team"], "")
            color = {"↑": GREEN, "↓": RED, "→": MUTED}.get(arrow, MUTED)
            draw.text((150, y), team_text, fill=WHITE, font=tiny, anchor="lm")
            draw.text((xs[1] + 230, y), arrow, fill=color, font=tiny, anchor="mm")
        else:
            draw.text((150, y), team_text, fill=WHITE, font=tiny, anchor="lm")
        for val, x in zip([r["played"], r["won"], r["draw"], r["lost"], r["gd"], r["pts"]], xs[2:]):
            draw.text((x, y), str(val), fill=WHITE, font=tiny, anchor="mm")
        y += 68
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)

def make_player_graphic(player_name, team_name, league_name, goals, assists, photo_img=None):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    draw_pitch_lines(draw, W, H)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    draw.text((70, 52), f"{league_name.upper()} • PLAYER SPOTLIGHT"[:48], fill=GREEN, font=small, anchor="lm")
    draw.text((W - 40, 52), BRAND, fill=WHITE, font=small, anchor="rm")
    draw.text((60, 190), player_name[:24], fill=WHITE, font=big, anchor="lm")
    draw.text((60, 280), f"Club: {team_name}"[:36], fill=MUTED, font=med, anchor="lm")
    draw.text((60, 380), f"⚽ Goals: {goals}   🎯 Assists: {assists}", fill=GREEN, font=med, anchor="lm")
    if photo_img:
        try:
            p = photo_img.copy()
            p.thumbnail((460, 560))
            x = W - p.width - 40
            y = (H - p.height) // 2
            img.paste(p, (x, y), p)
        except Exception as e:
            print("Player paste failed:", e)
    draw.text((W / 2, H - 18), BRAND_FOOTER, fill=MUTED, font=tiny, anchor="mm")
    return to_png_bytes(img)

def make_h2h_graphic(home, away, h2h_list, league_name=""):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, 14, H], fill=GREEN)
    draw.text((70, 52), f"{league_name.upper() if league_name else 'HEAD TO HEAD'}".strip()[:45], fill=GREEN, font=small, anchor="lm")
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

def get_h2h_matches(matches, team_a, team_b, limit=5):
    ta, tb = normalize_text(team_a), normalize_text(team_b)
    h2h = []
    for m in matches:
        if m.get("status") != "FINISHED":
            continue
        h = normalize_text(m["homeTeam"]["name"])
        a = normalize_text(m["awayTeam"]["name"])
        if ta == tb:
            continue
        if (ta in (h, a)) and (tb in (h, a)):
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
        date_from = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        date_to = (now + timedelta(days=3)).strftime("%Y-%m-%d")
        try:
            r = requests.get(
                "https://api.football-data.org/v4/matches", headers=headers,
                params={"competitions": ",".join(LEAGUE_CODES), "dateFrom": date_from, "dateTo": date_to},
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
        except Exception as e:
            print("Live-window fetch failed:", e)
        return matches
    for code in LEAGUE_CODES:
        try:
            r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/matches", headers=headers, timeout=20)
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
        "FINISHED": "FULL TIME", "IN_PLAY": "LIVE", "PAUSED": "HALF TIME",
        "SCHEDULED": "UPCOMING", "TIMED": "UPCOMING",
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
    results, details = [], []
    gf = ga = 0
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
    return {"form": "".join(results) if results else "N/A", "gf": gf, "ga": ga, "details": details}

def get_team_standing_info(code, team_name):
    if not code or not team_name:
        return ""
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    if code not in _standings_cache:
        try:
            r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/standings", headers=headers, timeout=20)
            if r.status_code == 200:
                table = []
                for st in r.json().get("standings", []):
                    if st.get("type") == "TOTAL":
                        table = st.get("table", [])
                        break
                _standings_cache[code] = table
            else:
                _standings_cache[code] = []
        except Exception:
            _standings_cache[code] = []
    table = _standings_cache.get(code, [])
    norm = normalize_text(team_name)
    for idx, row in enumerate(table):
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
        r = requests.get(f"https://understat.com/league/{ust_code}", headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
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
                "name": title, "xg_last5": round(xg, 2),
                "xga_last5": round(xga, 2), "form_pts_last5": pts,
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
                    "source": source_name, "title": title, "desc": desc,
                    "link": link, "norm_link": normalize_link(link),
                    "title_hash": hashlib.md5(normalize_text(title).encode()).hexdigest()[:12],
                    "sig": story_signature(title, desc),
                    "entities": extract_entities(title + " " + desc),
                    "tokens": token_set(title + " " + desc),
                    "pub_ts": pub_ts, "image": image,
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
                pub_raw = entry.findtext("{http://www.w3.org/2005/Atom}published") or entry.findtext("{http://www.w3.org/2005/Atom}updated") or ""
                pub_ts = parse_feed_date(pub_raw)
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
    team_tokens = set()
    for t in team_names:
        for w in token_set(t):
            if len(w) >= 4:
                team_tokens.add(w)
    if not team_tokens:
        return ""
    for c in sorted(items, key=lambda x: x.get("pub_ts", 0), reverse=True):
        text = c["title"] + " " + c["desc"]
        if not (team_tokens & token_set(text)):
            continue
        if kw_pattern.search(text):
            return f"{c['source']}: {c['title']} — {c['desc'][:260]}"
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
        if now - float(meta.get("ts", 0)) > 72 * 3600:
            continue
        old_title = meta.get("title", "")
        if entity_pair_duplicate(candidate["entities"], set(meta.get("entities", []))):
            return True
        if is_similar_text(candidate["title"], old_title, seq_threshold=0.70, jaccard_threshold=0.45):
            return True
        if candidate["tokens"] and set(meta.get("tokens", [])) and jaccard(candidate["tokens"], set(meta.get("tokens", []))) >= 0.50:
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
            if entity_pair_duplicate(c["entities"], kept["entities"]) or is_similar_text(c["title"], kept["title"], 0.65, 0.40) or c["sig"] == kept["sig"]:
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

def detect_league_code(text):
    t = (text or "").lower()
    mapping = {
        "premier league": "PL", "epl": "PL", "la liga": "PD", "laliga": "PD",
        "bundesliga": "BL1", "serie a": "SA", "ligue 1": "FL1",
        "champions league": "CL", "ucl": "CL", "europa league": "EL", "uel": "EL",
    }
    for k, v in mapping.items():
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
    seen = set()
    clean = []
    for t in tags:
        if t.lower() not in seen:
            seen.add(t.lower())
            clean.append(t)
    return clean[:5]

def group_story_clusters(items):
    clusters = []
    for c in items:
        placed = False
        for cl in clusters:
            rep = cl[0]
            if (entity_pair_duplicate(c["entities"], rep["entities"])
                    or is_similar_text(c["title"], rep["title"], 0.65, 0.40)
                    or c["sig"] == rep["sig"]):
                cl.append(c)
                placed = True
                break
        if not placed:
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
    fresh = get_unused_fresh_news(24)
    if not fresh:
        fresh = get_unused_fresh_news(48)
    if not fresh:
        return None
    clusters = group_story_clusters(fresh)
    scored = []
    now = time.time()
    for cl in clusters:
        sources = {c["source"] for c in cl}
        distinct_sources = len(sources)
        max_tier = max(SOURCE_TIERS.get(c["source"], 2) for c in cl)
        if max_tier < 3 and distinct_sources < 2:
            continue
        rep = max(cl, key=lambda c: (SOURCE_TIERS.get(c["source"], 2), c.get("pub_ts", 0), bool(c.get("image"))))
        text = rep.get("title", "") + " " + rep.get("desc", "")
        imp = len(IMPORTANCE_KW.findall(text))
        age_h = max(0.0, (now - float(rep.get("pub_ts") or now)) / 3600.0)
        recency = max(0.0, 10.0 - min(age_h, 10.0))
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

HARD RULES — breaking any rule is a failure:
1. Body text (excluding hashtags) MUST be under {max_words} words. Count them.
2. Structure: ONE hook line with 1-2 emojis -> ONE fact sentence (or two short ones) -> ONE fan question.
3. Use football idiom when natural: "buried the chance", "from the spot", "late winner", "in the mixer", "tucks it home", "off the post", "sets up", "bagged a brace". Do not force it.
4. NEVER use these phrases: {banned}.
5. Only mention players/coaches/clubs that appear in DETAILS or EXTRA CONTEXT. Never invent names, fees, injuries, or lineups.
6. If scorer/assist are provided, name them with minute — e.g. "23' Mbappé, assisted by Vinícius". If they are NOT provided, do not mention scorers at all.
7. End with 3-5 hashtags ONLY, from: {tag_hint}.
8. Do not echo the labels TYPE/SOURCE/HEADLINE/DETAILS.
9. Output ONLY the caption body — no preamble, no explanation."""

def get_article_images(chosen, entity_queries=None):
    images = []
    credits = []
    raw_article = download_image_bytes(chosen.get("image"))
    if not raw_article and chosen.get("link"):
        og = fetch_og_image(chosen["link"])
        raw_article = download_image_bytes(og)
    hd_article = photo_to_jpeg_bytes(raw_article)
    if hd_article:
        images.append((hd_article, "article_photo.jpg"))
        credits.append(chosen.get("source", "RSS"))
    if not images and entity_queries:
        for q in entity_queries[:2]:
            pimg = get_real_player_image_bytes(q)
            if pimg:
                images.append((pimg, "entity_player.jpg"))
                credits.append("TheSportsDB / Wikimedia")
    if not images:
        card = make_news_card(chosen["source"], chosen["title"], wrap_text(chosen["desc"], 56, 2), label="FOOTBALL NEWS")
        images.append((card, "news_card.png"))
        credits.append(BRAND)
    return images, " / ".join(sorted(set(credits)))

def try_live_match(matches):
    live = [m for m in matches if m.get("status") in ("IN_PLAY", "PAUSED", "LIVE")]
    if not live:
        return False
    live.sort(key=lambda m: (m.get("_league_code") in EUROPEAN_CODES, m.get("utcDate", "")), reverse=True)
    for m in live:
        hs, as_ = get_match_score(m)
        state_key = f"live_{m['id']}_{m['status']}_{hs}_{as_}"
        if state_key in posted:
            continue
        if not can_post(LIVE_MIN_GAP):
            return False

        detail = fetch_match_detail(m["id"])
        if not detail:
            time.sleep(2)
            detail = fetch_match_detail(m["id"])

        if detail:
            goals = extract_goals_with_assists(detail)
            minute_text = str(detail.get("minute") or m.get("minute") or "")
            if minute_text and not minute_text.endswith("'"):
                minute_text += "'"
        else:
            goals = []
            minute_text = str(m.get("minute") or "")
            if minute_text and not minute_text.endswith("'"):
                minute_text += "'"

        home = m["homeTeam"]["name"]
        away = m["awayTeam"]["name"]
        score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "LIVE"
        status_label = match_status_label(m["status"])
        comp = m.get("_league_name", "Football")
        code = m.get("_league_code")
        goals_line = format_goals_line(goals)
        print(f"Live change: {home} {score_line} {away} [{status_label}] goals={goals_line}")

        fallback = f"🔴 LIVE: {home} {score_line} {away} ({status_label})\n{goals_line}\n\nWho will win this one? 👇"
        detail_for_prompt = f"Status: {status_label}. Minute: {minute_text or 'live'}. Score: {score_line}."
        if goals_line:
            detail_for_prompt += f" Goals/Assists: {goals_line}."

        prompt = short_caption_prompt(
            "LIVE MATCH UPDATE", "Football Data",
            f"LIVE: {home} {score_line} {away} | {comp}",
            detail_for_prompt,
            extra_context="Mention exact scorers and assist providers shown above. Keep very short (max 40 words).",
            league_code=code, max_words=40,
        )
        msg = ask_gemini(prompt, temperature=0.65, max_tokens=350, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []))
        if is_duplicate_caption(msg, strict=False):
            posted.append(state_key)
            return False

        images = []
        credits = [BRAND]
        images.append((make_match_graphic(comp, home, away, score_line, status_label,
                                          m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
                                          "LIVE MATCH UPDATE", goals=goals, minute_text=minute_text),
                       "live_score.png"))
        if goals:
            images.append((make_goals_card(home, away, goals, comp), "live_goals.png"))
            added_players = set()
            for g in goals[-2:]:
                for pname in (g.get("scorer"), g.get("assist")):
                    if pname and pname not in added_players and len(images) < 4:
                        pimg = get_real_player_image_bytes(pname)
                        if pimg:
                            images.append((pimg, f"live_player_{len(added_players)}.jpg"))
                            credits.append("TheSportsDB / Wikimedia")
                            added_players.add(pname)

        if publish_with_images(msg, images[:4], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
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
        if m.get("status") != "FINISHED":
            continue
        d = m.get("utcDate")
        if not d:
            continue
        dt = datetime.fromisoformat(d.replace("Z", "+00:00"))
        key = f"post_{m['id']}"
        if now - timedelta(hours=14) <= dt <= now and key not in posted:
            finished.append((dt, m, key))
    if not finished:
        return False
    finished.sort(key=lambda x: (x[1].get("_league_code") in EUROPEAN_CODES, x[0].timestamp()), reverse=True)
    _, m, key = finished[0]
    detail = fetch_match_detail(m["id"])
    goals = extract_goals_with_assists(detail if detail else m)
    home = m["homeTeam"]["name"]
    away = m["awayTeam"]["name"]
    hs, as_ = get_match_score(detail if detail else m)
    if hs is None or as_ is None:
        return False
    code = m.get("_league_code", "")
    comp = m.get("_league_name", "League")
    score_line = f"{hs} - {as_}"
    home_form = get_local_team_form(matches, home, code)
    away_form = get_local_team_form(matches, away, code)
    home_standing = get_team_standing_info(code, home)
    away_standing = get_team_standing_info(code, away)
    home_upcoming = get_team_upcoming_fixtures(matches, home, code, limit=2)
    away_upcoming = get_team_upcoming_fixtures(matches, away, code, limit=2)
    home_coach = get_current_coach(home)
    away_coach = get_current_coach(away)
    goals_line = format_goals_line(goals, limit=6)
    extra = (
        f"Verified coaches: {home} — {home_coach or 'unknown'}; {away} — {away_coach or 'unknown'}. "
        f"Goals: {goals_line or 'None'}. "
        f"Form: {home} {home_form['form']} | {away} {away_form['form']}. "
        f"Standings: {home} {home_standing or 'N/A'}, {away} {away_standing or 'N/A'}."
    )
    if home_upcoming or away_upcoming:
        extra += f" Next: {home}: {home_upcoming or 'N/A'}; {away}: {away_upcoming or 'N/A'}."
    reaction = find_match_news_snippet([home, away], re.compile(r"(react|says|admits|boss|manager|coach|praises|blast)", re.I))
    if reaction:
        extra += f" Reaction: {reaction}"
    fallback = f"🏁 FT: {home} {score_line} {away}\n{goals_line}\n\nWhat did you make of the match? 👇"
    prompt = short_caption_prompt(
        "POST-MATCH SUMMARY & REACTION", "Football Data / RSS",
        f"FT: {home} {score_line} {away} | {comp}",
        f"Full time. Scorers/Assists: {goals_line or 'None'}.",
        extra + " Include standing/upcoming in 1 short line. Max 75 words.",
        code, max_words=75,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=500, fallback_template=fallback)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#PostMatch"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    images = []
    credits = [BRAND]
    images.append((make_match_graphic(comp, home, away, score_line, "FULL TIME",
                                      m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
                                      "Post-Match Summary", goals=goals), "post_score.png"))
    if goals:
        images.append((make_goals_card(home, away, goals, comp), "post_goals.png"))
        added_players = set()
        for g in goals[-2:]:
            for pname in (g.get("scorer"), g.get("assist")):
                if pname and pname not in added_players and len(images) < 4:
                    pimg = get_real_player_image_bytes(pname)
                    if pimg:
                        images.append((pimg, f"post_player_{len(added_players)}.jpg"))
                        credits.append("TheSportsDB / Wikimedia")
                        added_players.add(pname)
    h2h = get_h2h_matches(matches, home, away, limit=5)
    if h2h and len(images) < 4:
        images.append((make_h2h_graphic(home, away, h2h, comp), "post_h2h.png"))
    if publish_with_images(msg, images[:4], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False

def try_pre_match(matches):
    if not can_post(NEWS_MIN_GAP):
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
    home_coach = get_current_coach(home)
    away_coach = get_current_coach(away)
    extra = (
        f"Kickoff UTC: {kickoff}. Coaches: {home} — {home_coach or 'unknown'}; {away} — {away_coach or 'unknown'}. "
        f"Last5 form: {home} {home_form['form']} ({'; '.join(home_form['details'][:3])}); "
        f"{away} {away_form['form']} ({'; '.join(away_form['details'][:3])})."
    )
    team_news = find_match_news_snippet([home, away], re.compile(r"(press conference|team news|injur|doubt|lineup|squad|preview)", re.I))
    if team_news:
        extra += f" Team news: {team_news}"
    fallback = f"⚽ PREVIEW: {home} vs {away}\nForm: {home} {home_form['form']} | {away} {away_form['form']}\n\nYour prediction? 👇"
    prompt = short_caption_prompt(
        "PRE-MATCH PREVIEW", "Football Data / RSS",
        f"PREVIEW: {home} vs {away} | {comp}",
        f"Kickoff soon. Last 5: {home} {home_form['form']}, {away} {away_form['form']}.",
        extra + " Add 1 bold score prediction. Max 65 words.",
        code, max_words=65,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=450, fallback_template=fallback)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#MatchPreview"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    images = []
    credits = [BRAND]
    images.append((make_match_graphic(comp, home, away, "VS", "PRE-MATCH PREVIEW",
                                      m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
                                      "Preview, Prediction & Last 5 Form"), "pre_match.png"))
    team_imgs, _ = get_real_team_images(home)
    if team_imgs:
        images.append((team_imgs[0], "pre_stadium.jpg"))
        credits.append("TheSportsDB")
    h2h = get_h2h_matches(matches, home, away, limit=5)
    if h2h:
        images.append((make_h2h_graphic(home, away, h2h, comp), "pre_h2h.png"))
    if len(images) < 4:
        ev = get_real_match_event_photo(home, away)
        if ev:
            images.append((ev, "pre_event.jpg"))
            credits.append("TheSportsDB")
    if publish_with_images(msg, images[:4], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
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
    print(f"TRENDING #1: {chosen['title']} | source={chosen['source']} | tier={max_tier} | sources={distinct_sources} | score={score:.1f}")
    if not chosen.get("link") or not chosen.get("source"):
        return False
    extra_tags = news_extra_hashtags(chosen, max_tier, distinct_sources)
    verification_note = f"Corroborated by {distinct_sources} source(s). Highest source tier: {max_tier}/5."
    fallback = f"🚨 TRENDING: {chosen['title']}\n\n{chosen['desc'][:150]}"
    prompt = short_caption_prompt(
        "TRENDING FOOTBALL NEWS (VERIFIED)",
        chosen["source"], chosen["title"], chosen["desc"],
        extra_context=(verification_note + " Use ONLY facts from DETAILS above. Name the source. "
                       "If not confirmed, say 'Reports say' — do not claim official. Max 55 words."),
        max_words=55,
    )
    msg = ask_gemini(prompt, temperature=0.6, max_tokens=380, fallback_template=fallback)
    msg = ensure_hashtags(msg, extra_tags)
    if is_duplicate_caption(msg, strict=True):
        for c in cluster:
            mark_story_used(c)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = (
        f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n"
        f"✅ Verified across {distinct_sources} source(s)\n⚽ {BRAND} — {BRAND_TAGLINE}"
    )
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
        "Focus on quotes/mentality. Use only names in source. Max 60 words.", max_words=60,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=400, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ {BRAND} — {BRAND_TAGLINE}"
    if publish_with_images(msg, images[:3], source_name=credit, first_comment=first_comment):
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
        "Explain formation/pressing/game attitude briefly. Max 60 words.", max_words=60,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=400, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#Tactics"])
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ {BRAND} — {BRAND_TAGLINE}"
    if publish_with_images(msg, images[:3], source_name=credit, first_comment=first_comment):
        mark_story_used(chosen)
        return True
    return False

def try_player_spotlight():
    if not can_post(NEWS_MIN_GAP):
        return False
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1", "CL"])
    try:
        r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/scorers?limit=10", headers=headers, timeout=20)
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
        fallback = f"🎯 {p_name} ({team_name})\n⚽ {goals} goals • 🎯 {assists} assists\n\nBest form in {league_name}? 👇"
        prompt = short_caption_prompt(
            "PLAYER SPOTLIGHT", "Football Data",
            f"{p_name} — {goals}G {assists}A",
            f"{p_name} ({team_name}): {goals} goals, {assists} assists in {league_name}.",
            "Keep it very short (max 50 words).", code, max_words=50,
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
        if publish_with_images(msg, images[:3], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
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
    teams = list(xg_map.values())
    teams.sort(key=lambda t: t["xg_last5"], reverse=True)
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
    images = []
    credits = [BRAND]
    team_imgs, _ = get_real_team_images(top["name"])
    if team_imgs:
        images.append((team_imgs[0], "xg_team.jpg"))
        credits.append("TheSportsDB")
    bg = team_imgs[0] if team_imgs else None
    images.append((make_photo_card(f"{league_name} • xG", "xG Leaders & Strugglers", wrap_text(msg, 55, 3), bg_bytes=bg), "xg_card.png"))
    if publish_with_images(msg, images[:3], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False

def try_standings():
    global standings_snapshot
    if not can_post(NEWS_MIN_GAP):
        return False
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    standings_codes = ["CL", "PL", "PD", "BL1", "SA", "FL1", "DED", "PPL"]
    code = standings_codes[datetime.now(timezone.utc).timetuple().tm_yday % len(standings_codes)]
    table_key = f"table_{code}_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if table_key in posted:
        return False
    try:
        r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/standings", headers=headers, timeout=20)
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
            "team": row["team"]["name"],
            "played": row["playedGames"],
            "won": row["won"],
            "draw": row["draw"],
            "lost": row["lost"],
            "gd": row["goalDifference"],
            "pts": row["points"],
        } for row in total[:6]]
        league_name = LEAGUE_NAMES.get(code, code)
        top_team = rows[0]["team"]
        second = rows[1]["team"] if len(rows) > 1 else ""
        old_order = standings_snapshot.get(code, [])
        arrows = {}
        if old_order:
            old_pos = {t: i for i, t in enumerate(old_order)}
            for i, r_item in enumerate(rows):
                old_i = old_pos.get(r_item["team"])
                if old_i is None:
                    arrows[r_item["team"]] = "→"
                elif i < old_i:
                    arrows[r_item["team"]] = "↑"
                elif i > old_i:
                    arrows[r_item["team"]] = "↓"
                else:
                    arrows[r_item["team"]] = "→"
        fallback = f"📊 {league_name} table\n🥇 {top_team}\n🥈 {second}\n\nCan they hold on? 👇"
        prompt = short_caption_prompt(
            "STANDINGS UPDATE", "Football Data",
            f"{league_name} standings: {top_team} top",
            f"Top 2: {top_team}, {second}.",
            "Max 40 words.", code, max_words=40,
        )
        msg = ask_gemini(prompt, temperature=0.7, max_tokens=280, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#LeagueTable"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(table_key)
            return False
        images = [(make_table_graphic(league_name, rows, arrows=arrows if arrows else None), "table.png")]
        team_imgs, _ = get_real_team_images(top_team)
        if team_imgs:
            images.append((team_imgs[0], "table_team.jpg"))
        if publish_with_images(msg, images[:3], source_name=BRAND, enable_rumor_disclaimer=False):
            posted.append(table_key)
            standings_snapshot[code] = [r_item["team"] for r_item in rows]
            return True
    except Exception as e:
        print("Standings failed:", e)
    return False


def try_team_stadium_vibe():
    if not can_post(NEWS_MIN_GAP):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"vibe_{today}"
    if key in posted:
        return False
    teams = ["Real Madrid", "Barcelona", "Manchester City", "Arsenal", "Bayern Munich", "Liverpool", "Inter Milan", "Paris Saint-Germain"]
    team_name = random.choice(teams)
    team_images, team_info = get_real_team_images(team_name)
    stadium = (team_info or {}).get("strStadium") or "home stadium"
    fallback = f"🏟️ {team_name} — {stadium}\n\nBest atmosphere in Europe? 👇"
    prompt = short_caption_prompt(
        "STADIUM VIBE", BRAND,
        f"{team_name} at {stadium}",
        f"{team_name} home atmosphere and crowd.",
        "Max 35 words. Football only.", max_words=35,
    )
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=250, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    images = []
    for i, img_b in enumerate(team_images[:2]):
        images.append((img_b, f"team_real_{i}.jpg"))
    bg = team_images[0] if team_images else None
    images.append((make_photo_card(f"{team_name.upper()} • STADIUM", f"{team_name} — {stadium}", wrap_text(msg, 55, 3), bg_bytes=bg), "team_vibe.png"))
    if publish_with_images(msg, images[:3], source_name="TheSportsDB", enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False


def try_crazy_football():
    if not can_post(NEWS_MIN_GAP):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"crazy_{today}"
    if key in posted:
        return False
    prompt = (
        "Write a SHORT, FUNNY football Facebook caption (max 45 words). "
        "Football only. Hook + 1-2 funny lines + question + 3-4 hashtags. Output ONLY caption."
    )
    fallback = "🤯 Football never stops surprising us — impossible comebacks, last-second winners, crazy scenes! ⚽\n\nCraziest moment you've seen? 👇"
    msg = ask_gemini(prompt, temperature=0.95, max_tokens=300, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#ViralFootball"])
    if is_duplicate_caption(msg, strict=True):
        return False
    card = make_photo_card("CRAZY FOOTBALL", "Unbelievable Football Moments", wrap_text(msg, 55, 3))
    if publish_with_images(msg, [(card, "crazy_card.png")], source_name=BRAND, enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False


def try_weekly_roundup():
    if datetime.now(timezone.utc).weekday() != 6:
        return False
    week_key = f"weekly_{datetime.now(timezone.utc).strftime('%Y-W%W')}"
    if week_key in posted:
        return False
    if not can_post(NEWS_MIN_GAP):
        return False
    recent_titles = [m.get("title", "") for m in recent_meta[-10:] if m.get("title")]
    titles_text = "; ".join(recent_titles[-8:]) if recent_titles else "Top league clashes, transfers, and tactical stories."
    prompt = (
        f"You are the football editor for THEGOALPOST — Football, Beyond the 90 Minutes.\n"
        f"Write a SHORT Sunday WEEK IN REVIEW caption (max 75 words).\n"
        f"Topics this week: {titles_text}\n"
        f"Include: 1 bold hook, 2-3 quick highlights, 1 question, 3-5 hashtags (#TheGoalPost #Football #WeeklyRoundup).\n"
        f"Only use topics provided. Output ONLY caption."
    )
    fallback = "🗓️ WEEK IN REVIEW\n\nBig league battles, transfer buzz, title races heating up. ⚽🔥\n\nYour highlight of the week? 👇"
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=450, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#WeeklyRoundup", "#TheGoalPost", "#Football"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(week_key)
        return False
    card = make_photo_card("THEGOALPOST • WEEK IN REVIEW", "Weekly Football Recap", wrap_text(msg, 55, 3))
    if publish_with_images(msg, [(card, "weekly_roundup.png")], source_name=BRAND, enable_rumor_disclaimer=False):
        posted.append(week_key)
        return True
    return False


def try_generic_football_update():
    now = datetime.now(timezone.utc)
    slot = now.hour // 6
    key = f"update_{now.strftime('%Y-%m-%d')}_{slot}"
    if key in posted:
        return False
    fallback = "⚽ Tactics + mentality win big matches. High press, tempo control, calm under pressure = champions. 🏆\n\nFavourite tactical trend? 👇"
    prompt = short_caption_prompt(
        "DAILY FOOTBALL INSIGHT", BRAND,
        "Daily Football Tactical Insight",
        "Short insight on tactics, mentality or title race.",
        "Max 40 words. Football only.", max_words=40,
    )
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=280, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    card = make_photo_card("THEGOALPOST • DAILY INSIGHT", "Football Tactical Insight", wrap_text(msg, 55, 3))
    if publish_with_images(msg, [(card, "daily_insight.png")], source_name=BRAND, enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False


def paste_watermark(img, max_size=180, margin=30):
    if not os.path.exists(LOGO_PATH):
        print(f"Watermark skipped: {LOGO_PATH} not found")
        return img
    try:
        logo = Image.open(LOGO_PATH).convert("RGBA")
        logo.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        W, _ = img.size
        x = W - logo.width - margin
        y = margin
        img.paste(logo, (x, y), logo)
    except Exception as e:
        print("Watermark failed:", e)
    return img


def make_vertical_frame(photo_bytes, title, subtitle, accent=None):
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), NAVY)
    if photo_bytes:
        try:
            bg = Image.open(io.BytesIO(photo_bytes)).convert("RGB")
            bg = ImageOps.fit(bg, (W, H), method=Image.Resampling.LANCZOS)
            overlay = Image.new("RGBA", (W, H), (4, 10, 24, 175))
            img = Image.alpha_composite(bg.convert("RGBA"), overlay).convert("RGB")
        except Exception as e:
            print("Vertical bg failed:", e)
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
    sub_color = accent if accent else GREEN
    for ln in wrap_text(subtitle, 34, 3):
        draw.text((W / 2, y), ln, fill=sub_color, font=med, anchor="mm")
        y += 80
    draw.rectangle([0, H - 30, W, H], fill=GREEN)
    draw.text((W / 2, H - 90), "⚽ Follow for more", fill=WHITE, font=small, anchor="mm")
    draw.text((W / 2, H - 160), BRAND_FOOTER, fill=MUTED, font=small, anchor="mm")
    img = paste_watermark(img)
    return to_png_bytes(img)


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

    def paste_crest(url, pos, size=180):
        if not url:
            return
        try:
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            crest = Image.open(io.BytesIO(r.content)).convert("RGBA")
            crest.thumbnail((size, size))
            img.paste(crest, pos, crest)
        except Exception as e:
            print("Crest v failed:", e)

    paste_crest(home_crest, (180, 700))
    paste_crest(away_crest, (W - 180 - 180, 700))
    goals_line = format_goals_line(goals or [], limit=3)
    if goals_line:
        gy = 1180
        for ln in wrap_text(goals_line, 36, 3):
            draw.text((W / 2, gy), ln, fill=WHITE, font=tiny, anchor="mm")
            gy += 55
    draw.rectangle([0, H - 30, W, H], fill=GREEN)
    draw.text((W / 2, H - 90), "⚽ Follow for more", fill=WHITE, font=small, anchor="mm")
    draw.text((W / 2, H - 160), BRAND_FOOTER, fill=MUTED, font=small, anchor="mm")
    img = paste_watermark(img)
    return to_png_bytes(img)


def build_reel_video(frame_bytes_list, out_path, per_frame_sec=3, audio_profile="match", music_path=None):
    try:
        import subprocess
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
            profile_key = AUDIO_PROFILE_TO_MUSIC.get(audio_profile, "default")
            music_path = MUSIC_MAP.get(profile_key)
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
                f"[{n}:a]volume={MUSIC_VOLUME_FRAMES},"
                f"afade=t=in:st=0:d=0.5,afade=t=out:st={fade_out_start}:d=0.8[aout]"
            )
        else:
            filter_complex = (
                f"{concat_inputs}concat=n={n}:v=1:a=0,fps=30,format=yuv420p[v];"
                f"[{n}:a]volume=0.4[n1];[{n+1}:a]volume=0.16[a1];[{n+2}:a]volume=0.08[a2];"
                f"[n1][a1][a2]amix=inputs=3:duration=longest,lowpass=f=1200,"
                f"afade=t=in:st=0:d=0.5,afade=t=out:st={fade_out_start}:d=0.8[aout]"
            )
        cmd += ["-filter_complex", filter_complex, "-map", "[v]", "-map", "[aout]"]
        cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "23", "-r", "30"]
        cmd += ["-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", out_path]
        print("Building reel:", out_path)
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
            ["ffprobe", "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=index", "-of", "csv=p=0", path],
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
        events = data.get("event") or data.get("events") or []
        for e in events:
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


def download_youtube_clip(url, out_path, max_seconds=15):
    try:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        cmd = [
            "yt-dlp",
            "-f", "best[height<=1080][ext=mp4]/best[height<=1080]/best",
            "--download-sections", f"*0-{max_seconds}",
            "--force-keyframes-at-cuts",
            "-o", out_path,
            url,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if res.returncode != 0:
            print("yt-dlp failed:", res.stderr[-400:])
            return None
        base = os.path.splitext(os.path.basename(out_path))[0]
        folder = os.path.dirname(out_path)
        for f in os.listdir(folder):
            if f.startswith(base) and f.endswith(".mp4"):
                return os.path.join(folder, f)
        return out_path if os.path.exists(out_path) else None
    except Exception as e:
        print("YouTube clip download failed:", e)
        return None


def make_vertical_clip_reel(clip_path, out_path, music_path=None, max_seconds=12):
    try:
        use_music = bool(music_path) and os.path.exists(music_path)
        has_logo = os.path.exists(LOGO_PATH)
        clip_has_audio = has_audio_stream(clip_path)

        cmd = ["ffmpeg", "-y", "-i", clip_path]
        next_idx = 1
        music_idx = None
        logo_idx = None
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
            vf += f";[{logo_idx}:v]scale=160:-1[logo];[vbase][logo]overlay=W-w-30:30:shortest=1[v]"
        else:
            vf += ";[vbase]null[v]"

        if use_music and clip_has_audio:
            vf += (
                f";[0:a]volume={ORIGINAL_AUDIO_VOLUME}[orig];"
                f"[{music_idx}:a]volume={MUSIC_VOLUME_DUCKED}[bgm];"
                "[orig][bgm]amix=inputs=2:duration=first:dropout_transition=2[a]"
            )
            map_audio = True
        elif use_music and not clip_has_audio:
            vf += f";[{music_idx}:a]volume={MUSIC_VOLUME_FRAMES}[a]"
            map_audio = True
        elif clip_has_audio:
            vf += f";[0:a]volume={ORIGINAL_AUDIO_VOLUME}[a]"
            map_audio = True
        else:
            map_audio = False

        cmd += ["-filter_complex", vf, "-map", "[v]"]
        if map_audio:
            cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "128k"]
        else:
            cmd += ["-an"]

        cmd += ["-t", str(max_seconds), "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-r", "30", "-movflags", "+faststart", out_path]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if res.returncode != 0:
            print("clip reel ffmpeg failed:", res.stderr[-400:])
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
            return None
        data = init.json()
        video_id = data.get("video_id")
        upload_url = data.get("upload_url")
        if not video_id or not upload_url:
            return None
        file_size = os.path.getsize(video_path)
        with open(video_path, "rb") as f:
            up = requests.post(
                upload_url,
                headers={"Authorization": f"OAuth {TOKEN}", "offset": "0", "file_size": str(file_size)},
                data=f, timeout=300,
            )
        print("Reel upload:", up.status_code)
        if up.status_code not in (200, 201):
            return None
        fin = requests.post(
            f"https://graph.facebook.com/v21.0/{PAGE_ID}/video_reels",
            data={
                "upload_phase": "finish", "video_id": video_id,
                "description": description, "video_state": "PUBLISHED",
                "access_token": TOKEN,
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
    global last_post_ts
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    posted.append(f"reel_{today}_{int(time.time())}")
    last_post_ts = time.time()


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
    home = m["homeTeam"]["name"]
    away = m["awayTeam"]["name"]
    score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "LIVE"
    comp = m.get("_league_name", "Football")
    status_label = match_status_label(m["status"])
    code = m.get("_league_code")
    goal_text = format_goals_line(goals, limit=3)
    reel_desc = f"🔴 LIVE: {home} {score_line} {away}\n{goal_text}\nFollow {BRAND} for live football! ⚽"
    reel_desc = ensure_hashtags(reel_desc, LEAGUE_TAGS.get(code, []))
    reel_desc += f"\n{BRAND} — {BRAND_TAGLINE}"
    frames = [make_vertical_match_frame(comp, home, away, score_line, status_label,
                                        m["homeTeam"].get("crest"), m["awayTeam"].get("crest"), goals)]
    if goals:
        frames.append(make_vertical_frame(None, "⚽ GOALS", goal_text or "", accent=GREEN))
    frames.append(make_vertical_frame(None, "Who wins this one?", f"{home} vs {away}", accent=YELLOW))
    out = "/tmp/reel_live.mp4"
    if not build_reel_video(frames, out, per_frame_sec=3, audio_profile="match"):
        return False
    result = upload_reel_to_facebook(out, reel_desc)
    if result:
        posted.append(key)
        register_reel_post()
        telegram_notify(f"🎬 <b>Live Reel posted</b>\n{home} {score_line} {away}")
        return True
    return False


def try_highlight_reel(matches=None):
    if not can_post_reel(REEL_MIN_GAP):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
    hl = get_highlight_video_url(today) or get_highlight_video_url(yesterday)
    if not hl:
        print("No highlight video available right now.")
        return False
    key = f"hl_{normalize_text(hl['title'])[:50]}_{today}"
    if key in posted:
        return False
    clip_path = "/tmp/hl_clip.mp4"
    got = download_youtube_clip(hl["url"], clip_path, max_seconds=15)
    if not got:
        return False
    low = hl["title"].lower()
    music = MUSIC_MAP.get("goal") if ("goal" in low or "highlights" in low) else MUSIC_MAP.get("matchday")
    out_path = "/tmp/reel_highlight.mp4"
    if not make_vertical_clip_reel(got, out_path, music_path=music, max_seconds=12):
        return False
    desc = f"🔥 {hl['title']}\n{hl['home']} {hl['score']} {hl['away']}\n\nWhat was the moment of the match? 👇"
    desc = ensure_hashtags(desc, ["#Highlights", "#Football"])
    desc += f"\n{BRAND} — {BRAND_TAGLINE}"
    result = upload_reel_to_facebook(out_path, desc)
    if result:
        posted.append(key)
        register_reel_post()
        telegram_notify(f"🎬 <b>Highlight Reel posted</b>\n{hl['title']}")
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
    if not photo:
        return False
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
        reel_desc = msg + f"\n{BRAND} — {BRAND_TAGLINE}"
        result = upload_reel_to_facebook(out, reel_desc)
        if result:
            posted.append(key)
            register_reel_post()
            telegram_notify(f"🎬 <b>Star Reel posted</b>\n{star}")
            return True
    images = [(photo, "star_photo.jpg"),
              (make_photo_card(f"⭐ {star}", "Global Star Spotlight", wrap_text(msg, 40, 3), bg_bytes=photo), "star_card.png")]
    if publish_with_images(msg, images[:2], source_name=BRAND, enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False


def make_comparison_card(n1, t1, g1, a1, img1, n2, t2, g2, a2, img2, league_name):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), NAVY)
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()
    draw.rectangle([0, 0, W, 14], fill=GREEN)
    draw.text((W / 2, 60), f"{league_name.upper()} • VS".strip()[:45], fill=GREEN, font=small, anchor="mm")
    draw.text((W - 40, 60), BRAND, fill=WHITE, font=small, anchor="rm")
    draw.line([(W // 2, 100), (W // 2, H - 100)], fill=(40, 68, 100), width=3)

    def paste_player(pimg, pos, size=280):
        if not pimg:
            return
        try:
            p = Image.open(io.BytesIO(pimg)).convert("RGBA")
            p.thumbnail((size, size))
            img.paste(p, pos, p)
        except Exception as e:
            print("Comp paste failed:", e)

    paste_player(img1, (80, 110))
    paste_player(img2, (W - 80 - 280, 110))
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
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"compare_{today}"
    if key in posted:
        return False
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1"])
    try:
        r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/scorers?limit=10", headers=headers, timeout=20)
        if r.status_code != 200:
            return False
        scorers = r.json().get("scorers", [])
        if len(scorers) < 2:
            return False
        s1, s2 = scorers[0], scorers[1]
        n1, t1 = s1["player"]["name"], s1["team"]["name"]
        n2, t2 = s2["player"]["name"], s2["team"]["name"]
        g1, a1 = s1.get("goals", 0), s1.get("assists", 0)
        g2, a2 = s2.get("goals", 0), s2.get("assists", 0)
        league_name = LEAGUE_NAMES.get(code, code)
        fallback = f"⚔️ {n1} vs {n2}\n\n{n1}: {g1}G {a1}A\n{n2}: {g2}G {a2}A\n\nWho's ahead? 👇"
        prompt = short_caption_prompt(
            "PLAYER COMPARISON", "Football Data",
            f"{n1} vs {n2}",
            f"{n1} ({t1}): {g1}G {a1}A. {n2} ({t2}): {g2}G {a2}A in {league_name}.",
            "Max 50 words.", code, max_words=50,
        )
        msg = ask_gemini(prompt, temperature=0.7, max_tokens=350, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#TopScorer"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(key)
            return False
        img1 = get_real_player_image_bytes(n1)
        img2 = get_real_player_image_bytes(n2)
        card = make_comparison_card(n1, t1, g1, a1, img1, n2, t2, g2, a2, img2, league_name)
        if publish_with_images(msg, [(card, "compare.png")], source_name="TheSportsDB / Wikimedia", enable_rumor_disclaimer=False):
            posted.append(key)
            return True
    except Exception as e:
        print("Player comparison failed:", e)
    return False


def try_debate():
    if not can_post(NEWS_MIN_GAP):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"debate_{today}"
    if key in posted:
        return False
    topic, question = random.choice(DEBATE_TOPICS)
    fallback = f"🗣️ {topic}\n{question}\n\nDrop your pick below 👇"
    prompt = short_caption_prompt(
        "FAN DEBATE", BRAND, topic, question,
        "Short debate hook, max 40 words.", max_words=40,
    )
    msg = ask_gemini(prompt, temperature=0.85, max_tokens=280, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#FootballDebate"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    card = make_photo_card("THEGOALPOST • DEBATE", topic, wrap_text(msg, 55, 3))
    if publish_with_images(msg, [(card, "debate.png")], source_name=BRAND, enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False


def main():
    print("=== THEGOALPOST bot starting ===")
    check_token_expiry()
    matches = fetch_all_matches(live_only=False)
    print(f"Matches fetched: {len(matches)}")
    posted_any = False

    # 1) LIVE MATCH UPDATES (highest priority)
    if try_live_match(matches):
        posted_any = True

    # 2) REELS (up to 5 per day)
    if not posted_any and try_highlight_reel(matches):
        posted_any = True
    if not posted_any and try_reel_live_match(matches):
        posted_any = True
    if not posted_any and try_global_star_spotlight():
        posted_any = True

    # 3) NEWS / CAPTIONS (every ~2 hours)
    if not posted_any and can_post(NEWS_MIN_GAP):
        for fn in (
            try_breaking_news,
            try_transfer_rumour,
            try_post_match,
            try_pre_match,
            try_interview_attitude,
            try_tactical_analysis,
            try_player_spotlight,
            try_team_performance_xg,
            try_standings,
            try_team_stadium_vibe,
            try_player_comparison,
            try_debate,
            try_weekly_roundup,
        ):
            try:
                if fn.__code__.co_argcount == 1:
                    ok = fn(matches)
                else:
                    ok = fn()
                if ok:
                    posted_any = True
                    break
            except Exception as e:
                print(f"{fn.__name__} error:", e)
                traceback.print_exc()

    # 4) Fallback insight if nothing posted and news gap allows
    if not posted_any and can_post(NEWS_MIN_GAP):
        try_generic_football_update()

    save_history()
    print("=== Done ===")


if __name__ == "__main__":
    main()
