import os
import io
import json
import re
import random
import time
import hashlib
import difflib
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter

PAGE_ID = os.environ["FB_PAGE_ID"]
TOKEN = os.environ["FB_PAGE_ACCESS_TOKEN"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]
FOOTBALL_API_KEY = os.environ["FOOTBALL_DATA_API_KEY"]
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

# ===== THEGOALPOST EDITORIAL PALETTE =====
BG_BLACK = (8, 10, 14)
BG_CHARCOAL = (18, 22, 28)
NAVY = (10, 18, 34)
NAVY_SOFT = (16, 28, 48)
WHITE = (255, 255, 255)
GOLD = (235, 185, 45)
YELLOW = (255, 215, 70)
GREEN = GOLD
MUTED = (180, 190, 205)
RED = (225, 60, 60)

BRAND = "THEGOALPOST"
BRAND_TAGLINE = "FOOTBALL, BEYOND THE 90 MINUTES"
BRAND_FOOTER = "THEGOALPOST • FOOTBALL, BEYOND THE 90 MINUTES"
LOGO_PATH = "logo.png"

MAX_REELS_PER_DAY = 5
REEL_MIN_GAP = 1800
NEWS_MIN_GAP = 1500
LIVE_MIN_GAP = 60

MUSIC_DIR = "music"
MUSIC_VOLUME_FRAMES = 0.90
MUSIC_VOLUME_DUCKED = 0.32
ORIGINAL_AUDIO_VOLUME = 0.78

MUSIC_MAP = {
    "breaking": f"{MUSIC_DIR}/cinematic_dramatic.mp3",
    "matchday": f"{MUSIC_DIR}/football_energetic.mp3",
    "goal":     f"{MUSIC_DIR}/goal_upbeat.mp3",
    "transfer": f"{MUSIC_DIR}/transfer_suspense.mp3",
    "analysis": f"{MUSIC_DIR}/analysis_soft.mp3",
    "star":     f"{MUSIC_DIR}/star_epic.mp3",
    "default":  f"{MUSIC_DIR}/football_energetic.mp3",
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
UNDERSTAT_CODES = {"PL": "EPL", "PD": "La_liga", "BL1": "Bundesliga", "SA": "Serie_A", "FL1": "Ligue_1"}
EUROPEAN_CODES = {"CL", "EL"}

NEWS_FEEDS = [
    ("BBC Football", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("Sky Sports Football", "https://www.skysports.com/rss/12040"),
    ("Football Italia", "https://www.football-italia.net/feed"),
    ("Football España", "https://www.football-espana.net/feed"),
    ("Google News Transfers", "https://news.google.com/rss/search?q=(soccer+OR+Premier+League+OR+Champions+League)+transfer+when:2d&hl=en-GB&gl=GB&ceid=GB:en"),
    ("Google News Fabrizio Romano", "https://news.google.com/rss/search?q=Fabrizio+Romano+transfer+football+when:3d&hl=en-GB&gl=GB&ceid=GB:en"),
    ("Google News Football", "https://news.google.com/rss/search?q=(UEFA+OR+Premier+League+OR+La+Liga+OR+Serie+A+OR+Bundesliga+OR+Ligue+1+OR+soccer)+when:1d&hl=en-GB&gl=GB&ceid=GB:en"),
]
ANALYSIS_FEEDS = [("These Football Times", "https://thesefootballtimes.co/feed/")]

SOURCE_TIERS = {
    "BBC Football": 5, "Sky Sports Football": 5, "Football Italia": 3,
    "Football España": 3, "Google News Transfers": 1,
    "Google News Fabrizio Romano": 2, "Google News Football": 2,
}

TOP_CLUB_TAGS = {
    "manchester city": "#ManCity", "manchester united": "#ManUtd", "arsenal": "#Arsenal",
    "chelsea": "#Chelsea", "liverpool": "#Liverpool", "tottenham": "#Spurs",
    "real madrid": "#RealMadrid", "barcelona": "#Barca", "atletico madrid": "#Atleti",
    "bayern munich": "#Bayern", "borussia dortmund": "#BVB", "juventus": "#Juventus",
    "inter milan": "#Inter", "ac milan": "#ACMilan", "napoli": "#Napoli",
    "paris saint-germain": "#PSG", "psg": "#PSG",
}

IMPORTANCE_KW = re.compile(
    r"(official|confirmed|announced|signs|joins|unveiled|sacked|appointed|"
    r"injur|ruled out|returns|derby|title race|record|hat-trick|winner|"
    r"final|semi-final|qualified|eliminated|transfer fee|release clause)", re.I
)
RUMOR_KW = re.compile(
    r"\b(rumou?r|linked|eyeing|interest|could|may|might|target|set to|expected to|reportedly|tracking|monitoring)\b", re.I
)
STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with",
    "is", "are", "was", "were", "be", "been", "it", "this", "that", "as", "by", "from",
    "has", "have", "had", "will", "would", "can", "could", "after", "before", "about",
    "into", "over", "more", "most", "very", "just", "also", "new", "now", "today",
    "his", "her", "their", "they", "them", "he", "she", "we", "you", "your", "our",
}
GENERIC_ENTITIES = {
    "premier league", "la liga", "serie a", "bundesliga", "ligue 1", "champions league",
    "europa league", "world cup", "transfer news", "football news", "breaking news",
    "full time", "live update", "manchester", "united", "city", "real", "atletico",
    "inter", "milan", "paris", "bayern", "arsenal", "chelsea", "liverpool",
    "tottenham", "barcelona", "madrid", "juventus", "napoli", "roma",
}
BANNED_PHRASES = (
    "thrilling", "clash", "in this", "added yet", "just yet", "it's worth noting",
    "without a doubt", "picture this", "in a stunning turn", "the beautiful game", "unbelievable scenes",
)
DEBATE_TOPICS = [
    ("Who is the GOAT?", "Lionel Messi or Cristiano Ronaldo?"),
    ("Best striker in the world?", "Haaland, Mbappé or Kane?"),
    ("Best young talent?", "Lamine Yamal or Jude Bellingham?"),
    ("Best winger?", "Vinícius Jr or Salah?"),
    ("Best goalkeeper?", "Alisson, Courtois or Donnarumma?"),
    ("Best midfielder?", "Rodri, Bellingham or Valverde?"),
    ("Who wins UCL?", "Real Madrid, Man City or Bayern?"),
    ("Best transfer signing?", "Which club did the best business?"),
]

HISTORY_FILE = "history.json"
COACH_OVERRIDES = {"manchester city": "Enzo Maresca"}
GLOBAL_HASHTAGS = ["#Football", "#TheGoalPost"]

DEFAULT_STATE = {
    "posted": [], "last_index": 0, "recent_captions": [], "recent_meta": [],
    "last_news_ts": 0, "last_post_ts": 0, "last_reel_ts": 0,
    "last_news_post_ts": 0, "standings_snapshot": {}, "last_token_check": "",
}

if os.path.exists(HISTORY_FILE):
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            raw_state = json.load(f)
    except Exception:
        raw_state = {}
else:
    raw_state = {}

state = dict(DEFAULT_STATE)
if isinstance(raw_state, list):
    state["posted"] = raw_state
elif isinstance(raw_state, dict):
    state.update(raw_state)

posted = state.get("posted", [])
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
_models_cache = None

def save_history():
    global posted, recent_captions, recent_meta
    seen, clean = set(), []
    for x in posted:
        if x not in seen:
            seen.add(x)
            clean.append(x)
    posted = clean[-900:]
    recent_captions = recent_captions[-100:]
    recent_meta = recent_meta[-150:]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "posted": posted, "last_index": 0,
            "recent_captions": recent_captions, "recent_meta": recent_meta,
            "last_news_ts": last_news_ts, "last_post_ts": last_post_ts,
            "last_reel_ts": last_reel_ts, "last_news_post_ts": last_news_post_ts,
            "standings_snapshot": standings_snapshot, "last_token_check": last_token_check,
        }, f, indent=2, ensure_ascii=False)
    print(f"Saved history.json (posted={len(posted)})")

def can_post(min_gap_seconds):
    if os.environ.get("FORCE_POST", "") == "1":
        return True
    if min_gap_seconds >= 1400:
        ref_ts = last_news_post_ts
    elif min_gap_seconds >= 600:
        ref_ts = last_reel_ts
    else:
        ref_ts = last_post_ts
    if not ref_ts:
        return True
    elapsed = time.time() - float(ref_ts)
    if elapsed < min_gap_seconds:
        print(f"Throttled: {int(elapsed)}s ago (need {min_gap_seconds}s).")
        return False
    return True

def reels_posted_today():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return sum(1 for x in posted if str(x).startswith(f"reel_{today}_"))

def can_post_reel(min_gap=REEL_MIN_GAP):
    if reels_posted_today() >= MAX_REELS_PER_DAY:
        print(f"Reel cap reached: {reels_posted_today()}/{MAX_REELS_PER_DAY}.")
        return False
    if os.environ.get("FORCE_POST", "") == "1":
        return True
    if not last_reel_ts:
        return True
    elapsed = time.time() - float(last_reel_ts)
    if elapsed < min_gap:
        print(f"Reel throttled: {int(elapsed)}s ago (need {min_gap}s).")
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
        return f"{p.scheme.lower()}://{p.netloc.lower()}{p.path.rstrip('/')}"
    except Exception:
        return url.strip().lower()

def token_set(text):
    return {w for w in re.findall(r"[a-z0-9]+", normalize_text(text)) if len(w) > 2 and w not in STOPWORDS}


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


NON_FOOTBALL_RE = re.compile(
    r"\b(nfl|nba|mlb|nhl|wnba|cfl|college football|american football|super bowl|quarterback|touchdown|"
    r"basketball|baseball|hockey|cricket|rugby|tennis|golf|formula 1|formula one|f1|motogp|"
    r"boxing|ufc|mma|wrestling|darts|snooker|cycling|athletics|olympics?|wicket|innings|home run|"
    r"slam dunk|march madness|world series|stanley cup|grand slam|wimbledon|us open|"
    r"nba draft|nfl draft|super bowl|playoffs?\s+nba|playoffs?\s+nfl|mvp\s+nba|mvp\s+nfl)\b",
    re.I,
)

FOOTBALL_RE = re.compile(
    r"\b(premier league|la liga|laliga|bundesliga|serie a|ligue 1|champions league|europa league|"
    r"conference league|ucl|uel|uefa|fifa|world cup|euros?|copa america|libertadores|eredivisie|"
    r"primeira liga|fa cup|carabao cup|efl|championship|soccer|football|striker|midfielder|defender|"
    r"goalkeeper|winger|full-back|centre-back|manager|head coach|boss|transfer|signing|signs|loan|"
    r"goal|goals|scorer|penalty|derby|matchday|fixture|kick-off|kickoff|squad|club|defeat|victory|"
    r"draw|loss|win|wins|clean sheet|hat-trick|red card|yellow card|var|referee|stadium|fans|"
    r"manchester city|manchester united|arsenal|chelsea|liverpool|tottenham|spurs|real madrid|"
    r"barcelona|atletico|bayern|dortmund|juventus|inter|milan|napoli|psg|paris saint-germain|"
    r"newcastle|aston villa|everton|west ham|brighton|wolves|fulham|crystal palace|brentford|"
    r"nottingham forest|bournemouth|leeds|burnley|sunderland|wrexham|blackburn|rangers|celtic|"
    r"ajax|benfica|porto|sporting|sevilla|valencia|villarreal|real sociedad|athletic bilbao|"
    r"roma|lazio|atalanta|fiorentina|leverkusen|leipzig|frankfurt|stuttgart|marseille|lyon|monaco|lille)\b",
    re.I,
)

DEDICATED_FOOTBALL_SOURCES = {
    "BBC Football", "Sky Sports Football", "Football Italia",
    "Football España", "These Football Times",
}


def is_football_story(text, source_name=None):
    if not text:
        return False
    if NON_FOOTBALL_RE.search(text):
        return False
    if source_name in DEDICATED_FOOTBALL_SOURCES:
        return True
    return bool(FOOTBALL_RE.search(text))

def jaccard(a_set, b_set):
    if not a_set or not b_set:
        return 0.0
    return len(a_set & b_set) / len(a_set | b_set)

def is_similar_text(a, b, seq_threshold=0.78, jaccard_threshold=0.60):
    na, nb = normalize_text(a), normalize_text(b)
    if not na or not nb:
        return False
    if na == nb or (len(na) > 40 and (na in nb or nb in na)):
        return True
    sa, sb = token_set(na), token_set(nb)
    if jaccard(sa, sb) >= jaccard_threshold:
        return True
    if sa and sb and len(sa & sb) / min(len(sa), len(sb)) >= 0.78 and len(sa & sb) >= 5:
        return True
    return difflib.SequenceMatcher(None, na[:600], nb[:600]).ratio() >= seq_threshold

def story_signature(title, desc=""):
    tokens = sorted(token_set(title + " " + desc[:160]))
    return hashlib.md5(" ".join(tokens[:14]).encode("utf-8")).hexdigest()[:14]

def entity_pair_duplicate(entities_a, entities_b):
    return len({e for e in (entities_a & entities_b) if e not in GENERIC_ENTITIES}) >= 2

def ensure_hashtags(message, extra_tags=None, min_tags=3, max_tags=5):
    extra_tags = extra_tags or []
    existing = re.findall(r"#[A-Za-z0-9_]+", message or "")
    clean = re.sub(r"#[A-Za-z0-9_]+", " ", message or "")
    clean = re.sub(r"\n{3,}", "\n\n", re.sub(r" {2,}", " ", re.sub(r"[ \t]+\n", "\n", clean))).strip()
    seen, ordered = set(), []
    for tag in list(extra_tags) + existing + GLOBAL_HASHTAGS + ["#Soccer", "#FootballNews"]:
        if not tag:
            continue
        tag = "#" + re.sub(r"[^A-Za-z0-9_]", "", tag.lstrip("#"))
        if len(tag) < 2 or tag.lower() in seen:
            continue
        seen.add(tag.lower())
        ordered.append(tag)
        if len(ordered) >= max_tags:
            break
    for fb in ["#Football", "#TheGoalPost", "#Soccer"]:
        if len(ordered) >= min_tags:
            break
        if fb.lower() not in seen:
            seen.add(fb.lower())
            ordered.append(fb)
    return clean.rstrip() + "\n\n" + " ".join(ordered)

def add_rumor_disclaimer(message):
    if RUMOR_KW.search(message) and "unofficial" not in message.lower() and "not yet confirmed" not in message.lower():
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
        print("Telegram failed:", e)

def check_token_expiry():
    global last_token_check
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if last_token_check == today:
        return
    try:
        r = requests.get("https://graph.facebook.com/v21.0/debug_token",
                         params={"input_token": TOKEN, "access_token": TOKEN}, timeout=20)
        if r.status_code == 200:
            exp = r.json().get("data", {}).get("expires_at", 0)
            if exp and exp > 0:
                days = (exp - int(time.time())) / 86400
                print(f"Page token expires in {int(days)} days")
                if days < 14:
                    telegram_notify(f"⚠️ <b>FB Page token expires in {int(days)} days</b>")
    except Exception as e:
        print("Token check failed:", e)
    last_token_check = today

def get_font(size, bold=True):
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()

def load_fonts():
    return get_font(74, True), get_font(46, True), get_font(30, True), get_font(22, False)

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

def _clean_caption(text):
    if not text:
        return ""
    text = re.sub(r"^\s*(\*+\s*)?(TYPE|SOURCE|HEADLINE|DETAILS|EXTRA CONTEXT)\s*:\s*[^\n]*\n?", "", text, flags=re.I | re.M)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()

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
                n = m["name"].split("/")[-1]
                if "generateContent" not in m.get("supportedGenerationMethods", []):
                    continue
                if any(b in n for b in ("tts", "embedding", "image", "audio", "vision")):
                    continue
                if "gemini" in n and ("flash" in n or "pro" in n):
                    names.append(n)
            ordered = [n for n in names if "lite" in n] + [n for n in names if "flash" in n and "lite" not in n] + [n for n in names if "pro" in n]
            if ordered:
                _models_cache = ordered[:6]
                return _models_cache
    except Exception as e:
        print("Model fetch failed:", e)
    _models_cache = fallback
    return _models_cache

def ask_groq(prompt, temperature=0.75, max_tokens=700):
    if not GROQ_API_KEY:
        return None
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
            json={"model": "llama-3.3-70b-versatile", "messages": [{"role": "user", "content": prompt}],
                  "temperature": temperature, "max_tokens": max_tokens},
            timeout=45,
        )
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
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_KEY}",
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}},
                    timeout=45,
                )
                if r.status_code == 200:
                    cands = r.json().get("candidates") or []
                    if cands:
                        text = "".join(p.get("text", "") for p in (cands[0].get("content", {}).get("parts") or [])).strip()
                        if text:
                            return _clean_caption(text)
                    break
                if r.status_code in (429, 500, 503):
                    time.sleep(2 ** attempt)
                    continue
                break
            except Exception as e:
                last_error = str(e)
                time.sleep(2)
    res = ask_groq(prompt, temperature, max_tokens)
    if res:
        return _clean_caption(res)
    if fallback_template:
        return fallback_template
    raise RuntimeError(f"All AI failed: {last_error}")

def short_caption_prompt(kind, source, title, desc, extra_context="", league_code=None, max_words=60):
    extra_tags = LEAGUE_TAGS.get(league_code, []) if league_code else []
    tag_hint = ", ".join(extra_tags[:2] + ["#Football", "#TheGoalPost"])
    avoid = "; ".join(m.get("title", "") for m in recent_meta[-5:])
    return f"""You are the official AI football news editor for THEGOALPOST — Football, Beyond the 90 Minutes.

TYPE: {kind}
SOURCE: {source}
HEADLINE: {title}
DETAILS: {desc}
EXTRA CONTEXT: {extra_context}
RECENT POSTED (do not repeat): {avoid}

Write an accurate, engaging, original Facebook post in professional football journalism tone.

RULES:
1. Body (excluding hashtags) MUST be under {max_words} words.
2. Structure: Strong headline/hook with 1-2 emojis -> short news explanation -> important context/analysis -> fan question.
3. Use ONLY facts from DETAILS / EXTRA CONTEXT. Never fabricate quotes, fees, stats, injuries, or announcements.
4. Clearly distinguish confirmed news vs rumours ("Reports say", "Unofficial", "Rumour").
5. NEVER use: {", ".join(BANNED_PHRASES)}.
6. If scorer/assist provided, name them with minute. If NOT, do not mention scorers.
7. End with 3-5 hashtags ONLY, from: {tag_hint}.
8. Output ONLY the caption body."""

# ===== FB & MEDIA HELPERS =====

def get_recent_fb_posts(limit=40, force=False):
    global _fb_recent_cache
    if _fb_recent_cache is not None and not force:
        return _fb_recent_cache
    try:
        r = requests.get(f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed",
                         params={"fields": "id,message,created_time", "limit": limit, "access_token": TOKEN}, timeout=25)
        if r.status_code == 200:
            _fb_recent_cache = [p for p in r.json().get("data", []) if p.get("message")]
            return _fb_recent_cache
    except Exception as e:
        print("Recent FB failed:", e)
    _fb_recent_cache = []
    return []

def is_duplicate_caption(message, strict=True):
    if not message or len(normalize_text(message)) < 15:
        return False
    seq, jac = (0.76, 0.55) if strict else (0.93, 0.85)
    for old in recent_captions[-100:]:
        if is_similar_text(message, old, seq, jac):
            return True
    for post in get_recent_fb_posts(40):
        if is_similar_text(message, post.get("message", ""), seq, jac):
            return True
    return False

def upload_photo_bytes(img_bytes, filename="post.jpg"):
    mime = "image/jpeg" if filename.lower().endswith((".jpg", ".jpeg")) else "image/png"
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
        r = requests.get(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0 Safari/537.36",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        }, timeout=30)
        if r.status_code == 200 and len(r.content) > 4000:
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
    except Exception:
        return None

def photo_to_jpeg_bytes(raw, min_width=1080, max_width=2560, quality=96):
    im = open_pil_raw(raw)
    if not im:
        return None
    try:
        if im.mode in ("RGBA", "LA") or "transparency" in im.info:
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, BG_CHARCOAL)
            bg.paste(rgba, mask=rgba.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
        w, h = im.size
        if w > max_width:
            im = im.resize((max_width, max(1, int(h * max_width / w))), Image.Resampling.LANCZOS)
        elif w < min_width:
            ratio = min(min_width / float(w), 1.3)
            im = im.resize((int(w * ratio), max(1, int(h * ratio))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True, subsampling=0)
        return buf.getvalue()
    except Exception as e:
        print("JPEG convert failed:", e)
        return None

def post_first_comment(post_id, comment_text):
    if not post_id or not comment_text:
        return False
    try:
        r = requests.post(f"https://graph.facebook.com/v21.0/{post_id}/comments",
                          data={"message": comment_text, "access_token": TOKEN}, timeout=20)
        print("First comment:", r.status_code)
        return r.status_code == 200
    except Exception:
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
    if res.status_code == 200:
        post_id = res.json().get("id")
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

def _enforce_word_cap(message, max_words=95):
    lines = message.split("\n")
    tags, body_lines = "", []
    for l in lines:
        if l.strip().startswith("#"):
            tags = l.strip()
        else:
            body_lines.append(l)
    body = "\n".join(body_lines).strip()
    if len(body.split()) <= max_words:
        return message
    ps = [p for p in body.split("\n\n") if p.strip()]
    rebuilt = ps[0] + "\n\n" + ps[-1] if len(ps) >= 2 else body
    return rebuilt + ("\n\n" + tags if tags else "")

def publish_with_images(message, images, source_name=None, first_comment=None, enable_rumor_disclaimer=False):
    global last_post_ts
    message = _enforce_word_cap(message, max_words=95)
    photo_ids, first_bytes, first_name = [], None, None
    for img_bytes, fname in images:
        if not img_bytes:
            continue
        if first_bytes is None:
            first_bytes, first_name = img_bytes, fname
        pid = upload_photo_bytes(img_bytes, fname)
        if pid:
            photo_ids.append(pid)
    if enable_rumor_disclaimer:
        message = add_rumor_disclaimer(message)
    if source_name and "📸" not in message:
        message = message.rstrip() + f"\n\n📸 {source_name}"
    message = message.rstrip() + f"\n⚽ {BRAND} — Football, Beyond the 90 Minutes"

    post_id = publish_post_and_get_id(message, photo_ids if photo_ids else None)
    if not post_id and first_bytes:
        print("Fallback direct /photos publish...")
        mime = "image/jpeg" if (first_name or "").lower().endswith((".jpg", ".jpeg")) else "image/png"
        with io.BytesIO(first_bytes) as f:
            res = requests.post(
                f"https://graph.facebook.com/v21.0/{PAGE_ID}/photos",
                data={"message": message, "access_token": TOKEN},
                files={"source": (first_name or "post.jpg", f, mime)}, timeout=60,
            )
        if res.status_code == 200:
            post_id = res.json().get("id") or res.json().get("post_id")
            if post_id:
                recent_captions.append(message)
                last_post_ts = time.time()
                _fb_recent_cache = None
                if first_comment:
                    post_first_comment(post_id, first_comment)
                telegram_notify(f"✅ <b>Posted (photo fallback)</b>\n{message[:220]}")
                return True
    if post_id:
        if first_comment:
            post_first_comment(post_id, first_comment)
        telegram_notify(f"✅ <b>Posted</b>\n{message[:220]}")
        return True
    return False

# ===== DATA & ASSET FETCHERS =====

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
        html = r.text[:350000]
        for pat in [
            r'property=["\']og:image:secure_url["\']\s+content=["\']([^"\']+)["\']',
            r'property=["\']og:image(?::url)?["\']\s+content=["\']([^"\']+)["\']',
            r'content=["\']([^"\']+)["\']\s+property=["\']og:image(?::url|:secure_url)?["\']',
            r'name=["\']twitter:image(?::src)?["\']\s+content=["\']([^"\']+)["\']',
        ]:
            m = re.search(pat, html, re.I)
            if m:
                u = m.group(1).strip().replace("&amp;", "&")
                if u.startswith("http"):
                    return u
    except Exception:
        pass
    return None

def fetch_wikimedia_exact(query, limit=1):
    results = []
    if not query:
        return results
    try:
        r = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={"action": "query", "generator": "search", "gsrsearch": f'"{query}" football',
                    "gsrnamespace": 6, "gsrlimit": limit + 4, "prop": "imageinfo",
                    "iiprop": "url|size", "iiurlwidth": 1600, "format": "json"},
            headers={"User-Agent": "GoalPostBot/1.0"}, timeout=25,
        )
        if r.status_code != 200:
            return results
        for p in ((r.json().get("query") or {}).get("pages") or {}).values():
            title = (p.get("title") or "").lower()
            if query.lower() not in title and not any(w in title for w in query.lower().split() if len(w) > 3):
                continue
            infos = p.get("imageinfo") or []
            if not infos or (infos[0].get("width") and infos[0]["width"] < 600):
                continue
            hd = photo_to_jpeg_bytes(download_image_bytes(infos[0].get("thumburl") or infos[0].get("url")))
            if hd:
                results.append(hd)
                if len(results) >= limit:
                    break
    except Exception as e:
        print("Wikimedia failed:", e)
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
    except Exception:
        pass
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
    except Exception:
        pass
    images = [photo_to_jpeg_bytes(download_image_bytes(u)) for u in urls[:2]]
    images = [x for x in images if x]
    if not images:
        images.extend(fetch_wikimedia_exact(f"{team_name} stadium", limit=1))
    return images, team_info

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
        r = requests.get(f"https://www.thesportsdb.com/api/v1/json/3/searchteams.php?t={urllib.parse.quote(team_name)}", timeout=20)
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
        r = requests.get(f"https://api.football-data.org/v4/matches/{match_id}",
                         headers={"X-Auth-Token": FOOTBALL_API_KEY}, timeout=20)
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    return {}

def extract_goals_with_assists(match_obj):
    out = []
    for g in ((match_obj or {}).get("goals") or []):
        m, inj = g.get("minute"), g.get("injuryTime")
        mstr = f"{m}+{inj}'" if inj else (f"{m}'" if m is not None else "")
        sc, ast, team = g.get("scorer"), g.get("assist"), g.get("team")
        if isinstance(sc, dict): sc = sc.get("name")
        if isinstance(ast, dict): ast = ast.get("name")
        if isinstance(team, dict): team = team.get("name")
        out.append({"minute": m, "minute_str": mstr, "scorer": sc or "", "assist": ast or "",
                    "team": team or "", "type": g.get("type") or "REGULAR"})
    return out

def format_goals_line(goals, limit=4):
    parts = []
    for g in (goals or [])[:limit]:
        sc, ast = g.get("scorer"), g.get("assist")
        if not sc:
            continue
        if g.get("type") == "OWN": sc = f"{sc} (OG)"
        elif g.get("type") == "PENALTY": sc = f"{sc} (pen)"
        if ast and g.get("type") not in ("OWN",):
            parts.append(f"⚽ {g.get('minute_str','')} {sc} (A: {ast})")
        else:
            parts.append(f"⚽ {g.get('minute_str','')} {sc}")
    return " | ".join(parts)

def get_match_score(m):
    score = m.get("score", {}) or {}
    for k in ("fullTime", "regularTime", "halfTime"):
        d = score.get(k) or {}
        if d.get("home") is not None and d.get("away") is not None:
            return d.get("home"), d.get("away")
    return None, None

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
                h2h.append({"date": (m.get("utcDate") or "")[:10], "home": m["homeTeam"]["name"],
                            "away": m["awayTeam"]["name"], "home_score": hs, "away_score": as_})
    h2h.sort(key=lambda x: x["date"], reverse=True)
    return h2h[:limit]

def fetch_all_matches(live_only=False):
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    matches = []
    if live_only:
        now = datetime.now(timezone.utc)
        try:
            r = requests.get(
                "https://api.football-data.org/v4/matches", headers=headers,
                params={"competitions": ",".join(LEAGUE_CODES),
                        "dateFrom": (now - timedelta(days=2)).strftime("%Y-%m-%d"),
                        "dateTo": (now + timedelta(days=3)).strftime("%Y-%m-%d")}, timeout=20,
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
                comp = data.get("competition", {}).get("name", LEAGUE_NAMES.get(code, code))
                for m in data.get("matches", []):
                    m["_league_code"] = code
                    m["_league_name"] = comp
                    matches.append(m)
            time.sleep(0.8)
        except Exception as e:
            print(f"{code} fetch failed:", e)
    return matches

def match_status_label(s):
    return {"FINISHED": "FULL TIME", "IN_PLAY": "LIVE", "PAUSED": "HALF TIME",
            "SCHEDULED": "UPCOMING", "TIMED": "UPCOMING"}.get(s, s)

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
    for _, m, h, a in finished[:limit]:
        hs, as_ = get_match_score(m)
        if hs is None or as_ is None:
            continue
        dt = m.get("utcDate", "")[:10]
        if tl == h:
            res = "W" if hs > as_ else "D" if hs == as_ else "L"
            details.append(f"{res} {hs}-{as_} vs {m['awayTeam']['name']} ({dt})")
        else:
            res = "W" if as_ > hs else "D" if as_ == hs else "L"
            details.append(f"{res} {as_}-{hs} vs {m['homeTeam']['name']} ({dt})")
        results.append(res)
    return {"form": "".join(results) if results else "N/A", "details": details}

def get_understat_xg(league_code):
    ust = UNDERSTAT_CODES.get(league_code)
    if not ust:
        return {}
    try:
        r = requests.get(f"https://understat.com/league/{ust}", headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        m = re.search(r"var teamsData = JSON\.parse\('(.*?)'\);", r.text) if r.status_code == 200 else None
        if not m:
            return {}
        raw = re.sub(r"\\x([0-9a-fA-F]{2})", lambda x: chr(int(x.group(1), 16)), m.group(1))
        data = json.loads(raw)
        res = {}
        for _, t in data.items():
            title, hist = t.get("title", ""), t.get("history", [])
            if not hist:
                continue
            recent = hist[-5:]
            res[normalize_text(title)] = {
                "name": title,
                "xg_last5": round(sum(float(x.get("xG", 0)) for x in recent), 2),
                "xga_last5": round(sum(float(x.get("xGA", 0)) for x in recent), 2),
            }
        return res
    except Exception as e:
        print("Understat failed:", e)
        return {}

def parse_feed_date(text):
    if not text:
        return 0.0
    for fn in (lambda s: parsedate_to_datetime(s.strip()),
               lambda s: datetime.fromisoformat(s.strip().replace("Z", "+00:00"))):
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
            u = child.attrib["url"]
            if u.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) or "image" in child.attrib.get("type", ""):
                return u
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
            items = []
            for item in root.findall("./channel/item"):
                items.append((
                    (item.findtext("title") or "").strip(),
                    (item.findtext("description") or "").strip(),
                    (item.findtext("link") or "").strip(),
                    item.findtext("pubDate") or item.findtext("date") or "",
                    extract_image_from_item(item, item.findtext("description") or ""),
                ))
            for entry in root.findall("{http://www.w3.org/2005/Atom}entry"):
                link = ""
                for l in entry.findall("{http://www.w3.org/2005/Atom}link"):
                    if l.attrib.get("rel") in (None, "alternate") and l.attrib.get("href"):
                        link = l.attrib["href"]
                        break
                items.append((
                    (entry.findtext("{http://www.w3.org/2005/Atom}title") or "").strip(),
                    (entry.findtext("{http://www.w3.org/2005/Atom}summary") or "").strip(),
                    link,
                    entry.findtext("{http://www.w3.org/2005/Atom}published") or entry.findtext("{http://www.w3.org/2005/Atom}updated") or "",
                    None,
                ))
            for title, desc_raw, link, pub_raw, img in items:
                desc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", desc_raw)).strip()[:800]
                if not title or not link:
                    continue
                combined = title + " " + desc
                if not is_football_story(combined, source_name):
                    continue
                candidates.append({
                    "source": source_name, "title": title, "desc": desc,
                    "link": link, "norm_link": normalize_link(link),
                    "title_hash": hashlib.md5(normalize_text(title).encode()).hexdigest()[:12],
                    "sig": story_signature(title, desc),
                    "entities": extract_entities(combined),
                    "tokens": token_set(combined),
                    "pub_ts": parse_feed_date(pub_raw), "image": img,
                })
        except Exception as e:
            print(f"RSS failed ({source_name}):", e)
    return candidates

def get_cached_rss():
    global _rss_cache
    if _rss_cache is None:
        _rss_cache = fetch_rss_items(NEWS_FEEDS)
    return _rss_cache

def is_used_story(c):
    if f"news_{c['norm_link']}" in posted or f"title_{c['title_hash']}" in posted or f"sig_{c['sig']}" in posted:
        return True
    now = time.time()
    for meta in recent_meta[-100:]:
        if now - float(meta.get("ts", 0)) > 72 * 3600:
            continue
        if entity_pair_duplicate(c["entities"], set(meta.get("entities", []))):
            return True
        if is_similar_text(c["title"], meta.get("title", ""), 0.70, 0.45):
            return True
        if c["tokens"] and set(meta.get("tokens", [])) and jaccard(c["tokens"], set(meta.get("tokens", []))) >= 0.50:
            return True
    return False

def mark_story_used(c):
    global last_news_ts
    posted.extend([f"news_{c['norm_link']}", f"title_{c['title_hash']}", f"sig_{c['sig']}"])
    recent_meta.append({"title": c["title"], "entities": list(c["entities"]),
                        "tokens": list(c["tokens"])[:40], "ts": c.get("pub_ts") or time.time()})
    if c.get("pub_ts", 0) > last_news_ts:
        last_news_ts = c["pub_ts"]

def filter_fresh_and_clustered(candidates):
    now = time.time()
    recent = [c for c in candidates if c.get("pub_ts", 0) and now - c["pub_ts"] <= 48 * 3600]
    if not recent:
        recent = [c for c in candidates if c.get("pub_ts", 0) and now - c["pub_ts"] <= 7 * 86400] or candidates
    fresh = [c for c in recent if not is_used_story(c)]
    fresh.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c.get("desc", ""))), reverse=True)
    clustered = []
    for c in fresh:
        if not any(entity_pair_duplicate(c["entities"], k["entities"])
                   or is_similar_text(c["title"], k["title"], 0.65, 0.40)
                   or c["sig"] == k["sig"] for k in clustered):
            clustered.append(c)
    return clustered

def group_story_clusters(items):
    clusters = []
    for c in items:
        for cl in clusters:
            rep = cl[0]
            if entity_pair_duplicate(c["entities"], rep["entities"]) or is_similar_text(c["title"], rep["title"], 0.65, 0.40) or c["sig"] == rep["sig"]:
                cl.append(c)
                break
        else:
            clusters.append([c])
    return clusters

def select_top_trending_news():
    now = time.time()
    items = [
        c for c in get_cached_rss()
        if is_football_story(c.get("title", "") + " " + c.get("desc", ""), c.get("source"))
    ]
    fresh = [c for c in items if c.get("pub_ts", 0) and now - c["pub_ts"] <= 24 * 3600 and not is_used_story(c)]
    if not fresh:
        fresh = [c for c in items if c.get("pub_ts", 0) and now - c["pub_ts"] <= 48 * 3600 and not is_used_story(c)]
    if not fresh:
        fresh = [c for c in items if not is_used_story(c)]
    if not fresh:
        return None
    scored = []
    for cl in group_story_clusters(fresh):
        ds = len({c["source"] for c in cl})
        mt = max(SOURCE_TIERS.get(c["source"], 2) for c in cl)
        rep = max(cl, key=lambda c: (SOURCE_TIERS.get(c["source"], 2), c.get("pub_ts", 0), bool(c.get("image"))))
        imp = len(IMPORTANCE_KW.findall(rep.get("title", "") + " " + rep.get("desc", "")))
        age_h = max(0.0, (now - float(rep.get("pub_ts") or now)) / 3600.0)
        score = mt * 10 + ds * 8 + min(imp, 5) * 2 + max(0.0, 10.0 - min(age_h, 10.0)) + (3 if rep.get("image") else 0)
        scored.append((score, rep, cl, mt, ds))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1], scored[0][2], scored[0][3], scored[0][4], scored[0][0]

# ===== THEGOALPOST PREMIUM EDITORIAL GRAPHIC ENGINE =====

def paste_watermark(img, max_size=112, margin=34):
    """Places the original THEGOALPOST crown logo at TOP-RIGHT ONLY."""
    if not os.path.exists(LOGO_PATH):
        print("Logo missing:", LOGO_PATH)
        return img
    try:
        logo = Image.open(LOGO_PATH).convert("RGBA")
        logo.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        x = img.size[0] - logo.width - margin
        y = margin
        img.paste(logo, (x, y), logo)
    except Exception as e:
        print("Watermark failed:", e)
    return img


def to_png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def draw_editorial_bg(W=1080, H=1350):
    """Premium dark navy/charcoal cinematic background with subtle editorial texture."""
    img = Image.new("RGB", (W, H), BG_BLACK)
    draw = ImageDraw.Draw(img, "RGBA")

    # Cinematic vertical gradient (deep navy -> charcoal -> black)
    for y in range(H):
        t = y / float(H)
        r = int(8 + 14 * (1 - t))
        g = int(12 + 18 * (1 - t))
        b = int(22 + 28 * (1 - t))
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    # Subtle diagonal editorial light beams
    for x in range(-H, W + H, 180):
        draw.line([(x, 0), (x + H, H)], fill=(235, 185, 45, 14), width=2)

    # Very subtle pitch geometry
    draw.rectangle([24, 24, W - 24, H - 24], outline=(255, 255, 255, 16), width=2)
    draw.ellipse([W // 2 - 180, H // 2 - 180, W // 2 + 180, H // 2 + 180], outline=(235, 185, 45, 18), width=2)

    # Left-side dark vignette for typography contrast
    for x in range(int(W * 0.68)):
        alpha = int(220 * (1 - x / float(W * 0.68)))
        draw.line([(x, 0), (x, H)], fill=(6, 8, 14, alpha))

    return img, draw


def _has_alpha(im):
    return im and (im.mode in ("RGBA", "LA") or "transparency" in im.info)


def composite_player_dominant(img, player_rgba, box=(400, 210, 1060, 1230)):
    """Puts a REAL player cutout/photo as the dominant hero on the right side."""
    if not player_rgba:
        return img
    try:
        p = player_rgba.copy()
        if _has_alpha(p):
            p = p.convert("RGBA")
            p.thumbnail((box[2] - box[0], box[3] - box[1]), Image.Resampling.LANCZOS)
            px = box[2] - p.width
            py = box[3] - p.height

            # Subtle golden rim glow behind player
            glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
            gd = ImageDraw.Draw(glow)
            gd.ellipse([px - 30, py + 120, px + p.width + 30, py + p.height + 40],
                       fill=(235, 185, 45, 42))
            glow = glow.filter(ImageFilter.GaussianBlur(40))
            img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")

            # Soft shadow under player
            sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
            sd = ImageDraw.Draw(sh)
            sd.ellipse([px + 20, box[3] - 70, px + p.width - 20, box[3] + 25],
                       fill=(0, 0, 0, 190))
            sh = sh.filter(ImageFilter.GaussianBlur(25))
            img = Image.alpha_composite(img.convert("RGBA"), sh).convert("RGB")

            img.paste(p, (px, py), p)
            return img
        else:
            # Real photograph without transparency: fit cinematically on right
            p = p.convert("RGB")
            target_w = box[2] - box[0]
            target_h = box[3] - box[1]
            fitted = ImageOps.fit(p, (target_w, target_h), method=Image.Resampling.LANCZOS)
            # Feather left edge to blend into typography area
            mask = Image.new("L", (target_w, target_h), 255)
            md = ImageDraw.Draw(mask)
            for x in range(160):
                md.line([(x, 0), (x, target_h)], fill=int(255 * (x / 160.0)))
            img.paste(fitted, (box[0], box[1]), mask)
            return img
    except Exception as e:
        print("Player composite failed:", e)
        return img


def composite_scene_photo(img, photo_bytes, box=(390, 190, 1060, 1220)):
    """Fallback hero visual: real article/team photo blended into right panel so no empty space."""
    if not photo_bytes:
        return img
    try:
        im = open_pil_raw(photo_bytes)
        if not im:
            return img
        im = im.convert("RGB")
        tw, th = box[2] - box[0], box[3] - box[1]
        fitted = ImageOps.fit(im, (tw, th), method=Image.Resampling.LANCZOS)
        # Dark cinematic overlay
        overlay = Image.new("RGBA", (tw, th), (6, 8, 14, 110))
        fitted = Image.alpha_composite(fitted.convert("RGBA"), overlay).convert("RGB")
        # Feather left/top edges
        mask = Image.new("L", (tw, th), 255)
        md = ImageDraw.Draw(mask)
        for x in range(170):
            md.line([(x, 0), (x, th)], fill=int(255 * (x / 170.0)))
        for y in range(90):
            md.line([(0, y), (tw, y)], fill=int(255 * (y / 90.0)))
        img.paste(fitted, (box[0], box[1]), mask)
        return img
    except Exception as e:
        print("Scene photo composite failed:", e)
        return img


def draw_category_label(draw, category, x=56, y=58):
    """Small golden-yellow category badge at TOP-LEFT."""
    font = get_font(26, True)
    text = (category or "BREAKING NEWS").upper()[:32]
    tw = int(draw.textlength(text, font=font))
    draw.rectangle([x, y, x + tw + 32, y + 44], fill=GOLD)
    draw.text((x + 16, y + 8), text, fill=BG_BLACK, font=font)


def draw_headline_multicolor(draw, text, x, y, max_w=590, size=74, max_lines=4,
                             highlight_terms=None):
    """Oversized bold uppercase headline. White main + golden-yellow highlighted keywords."""
    font = get_font(size, True)
    raw = re.sub(r"\s+", " ", (text or "FOOTBALL NEWS").strip().upper())
    words = raw.split() or ["FOOTBALL NEWS"]

    highlight_terms = [h.lower() for h in (highlight_terms or [])]
    gold_terms = {
        "BREAKING", "CONFIRMED", "OFFICIAL", "TRANSFER", "SIGN", "SIGNS", "SIGNING",
        "JOINS", "DEAL", "LOAN", "BID", "FEE", "WIN", "WINS", "LOSS", "DRAW", "VS",
        "GOAL", "GOALS", "FT", "LIVE", "FULL-TIME", "PREVIEW", "REPORT", "INJURY",
        "SACKED", "APPOINTED", "RETURN", "EXIT", "DEADLINE", "RECORD", "HAT-TRICK",
        "REAL", "MADRID", "BARCELONA", "ARSENAL", "CHELSEA", "LIVERPOOL", "MANCHESTER",
        "UNITED", "CITY", "BAYERN", "JUVENTUS", "INTER", "MILAN", "NAPOLI", "PSG",
        "TOTTENHAM", "DORTMUND", "ATLETICO",
    }

    # Fit text into max_lines without cutting important words
    if len(" ".join(words)) > 120:
        words = words[:18]

    lines, cur = [], []

    def line_width(ws):
        return draw.textlength(" ".join(ws), font=font) if ws else 0

    for w in words:
        if cur and line_width(cur + [w]) > max_w:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)

    if cur:
        lines.append(cur)

    # If too many lines, shrink font
    if len(lines) > max_lines:
        size = max(46, int(size * 0.82))
        font = get_font(size, True)
        lines, cur = [], []
        for w in words:
            if cur and line_width(cur + [w]) > max_w:
                lines.append(cur)
                cur = [w]
            else:
                cur.append(w)
        if cur:
            lines.append(cur)
        lines = lines[:max_lines]

    cy = y
    line_h = int(size * 1.14)

    for ws in lines:
        cx = x
        for w in ws:
            clean = re.sub(r"[^A-Z0-9]", "", w)
            is_gold = (
                w in gold_terms
                or any(g and g in clean.lower() for g in highlight_terms)
            )
            color = YELLOW if is_gold else WHITE
            draw.text((cx + 4, cy + 4), w, font=font, fill=(0, 0, 0, 220))
            draw.text((cx, cy), w, font=font, fill=color)
            cx += int(draw.textlength(w + " ", font=font))
        cy += line_h

    return cy


def draw_supporting_text(draw, text, x=56, y=720, max_w=540, size=30, max_lines=4):
    """Clean readable editorial explanation."""
    font = get_font(size, False)
    lines = wrap_text((text or "").strip(), max_chars=38 if max_w < 620 else 60, max_lines=max_lines)
    cy = y
    for ln in lines:
        draw.text((x + 2, cy + 2), ln, fill=(0, 0, 0, 180), font=font)
        draw.text((x, cy), ln, fill=(235, 238, 245), font=font)
        cy += int(size * 1.38)
    return cy


def draw_bottom_footer(img, draw, source="", W=1080, H=1350):
    """Thin gold divider + tagline + source attribution. NO brand name text (logo is top-right only)."""
    div_y = H - 96
    draw.rectangle([56, div_y, W - 56, div_y + 3], fill=GOLD)

    tag_font = get_font(22, True)
    src_font = get_font(21, False)

    draw.text((56, div_y + 26), BRAND_TAGLINE, fill=(225, 230, 240), font=tag_font)
    src_line = f"SOURCE: {source.upper()}" if source else "THEGOALPOST REPORT"
    draw.text((W - 56, div_y + 26), src_line[:42], fill=(190, 198, 212), font=src_font, anchor="ra")


def extract_visual_subject(title, desc=""):
    """Find real player photo (cutout/render/thumb) and club crest from article text."""
    text = f"{title} {desc[:300]}"
    ents = sorted(extract_entities(text), key=len, reverse=True)

    # 1) Try real player cutout via TheSportsDB / Wikimedia
    player_img, player_name = None, None
    for e in ents[:8]:
        if e in GENERIC_ENTITIES or len(e) < 4:
            continue
        # Skip obvious non-player phrases
        if any(stop in e for stop in ("premier league", "champions league", "transfer news", "paper talk")):
            continue
        im, pinfo = get_real_player_photo(e)
        if im:
            player_img = im
            player_name = (pinfo.get("strPlayer") if pinfo else e) or e
            break

    # 2) Try well-known player names from title directly
    if not player_img:
        for club_name in TOP_CLUB_TAGS:
            if club_name in normalize_text(text):
                pass
        # Fallback: search first capitalized 2-word person-like entity
        for e in ents[:5]:
            if len(e.split()) in (2, 3) and e not in GENERIC_ENTITIES:
                im, pinfo = get_real_player_photo(e)
                if im:
                    player_img = im
                    player_name = (pinfo.get("strPlayer") if pinfo else e) or e
                    break

    # 3) Club crest for secondary identity
    club_crest, club_name = None, None
    low_text = normalize_text(text)
    for club in TOP_CLUB_TAGS:
        if club in low_text:
            club_name = club
            try:
                _, tinfo = get_real_team_images(club)
                if tinfo and tinfo.get("strTeamBadge"):
                    club_crest = sportsdb_hd(tinfo["strTeamBadge"])
            except Exception:
                pass
            break

    return player_img, player_name, club_crest, club_name


def make_editorial_news_graphic(category, title, subtitle, source="THEGOALPOST",
                                player_img=None, club_crest=None,
                                scene_photo_bytes=None, bg_bytes=None):
    """
    1080x1350 4:5 premium editorial card:
    - Top-right: crown logo ONLY (no brand text)
    - Top-left: yellow category label
    - Hero: real player cutout / real photo + oversized white/gold headline
    - Supporting: short explanation
    - Bottom: gold divider + tagline + source
    """
    W, H = 1080, 1350
    img, draw = draw_editorial_bg(W, H)

    # Hero visual layer (behind typography vignette)
    hero_added = False
    if player_img:
        img = composite_player_dominant(img, player_img, box=(390, 215, 1060, 1235))
        hero_added = True
    elif scene_photo_bytes:
        img = composite_scene_photo(img, scene_photo_bytes, box=(370, 210, 1060, 1230))
        hero_added = True
    elif bg_bytes:
        img = composite_scene_photo(img, bg_bytes, box=(370, 210, 1060, 1230))
        hero_added = True

    # Re-create draw after compositing
    draw = ImageDraw.Draw(img, "RGBA")

    # Additional dark left gradient so headline is always crisp
    for x in range(610):
        alpha = int(185 * (1 - x / 610.0))
        draw.line([(x, 0), (x, H)], fill=(6, 8, 14, alpha))

    # Top-left category badge
    draw_category_label(draw, category, x=56, y=62)

    # Optional subtle club crest if no player cutout
    if not hero_added and club_crest:
        try:
            c = Image.open(io.BytesIO(download_image_bytes(club_crest))).convert("RGBA")
            c.thumbnail((360, 360), Image.Resampling.LANCZOS)
            img.paste(c, (W - c.width - 70, 420), c)
            draw = ImageDraw.Draw(img, "RGBA")
        except Exception:
            pass

    # Headline width: narrower when hero photo occupies right side
    max_w = 560 if hero_added else 950
    head_size = 76 if hero_added else 86
    ents = [e.upper() for e in list(extract_entities(title))[:5]]
    # Also highlight club token if detected
    low = normalize_text(title + " " + subtitle)
    for club, tag in TOP_CLUB_TAGS.items():
        if club in low:
            ents.append(club.upper())

    end_y = draw_headline_multicolor(
        draw, title, x=56, y=150, max_w=max_w, size=head_size, max_lines=4,
        highlight_terms=ents,
    )

    # Short gold accent line under headline
    acc_y = min(max(end_y + 20, 560), 850)
    draw.rectangle([56, acc_y, 220, acc_y + 6], fill=GOLD)

    # Supporting explanation
    supp_y = acc_y + 34
    # Keep explanation compact so bottom footer isn't crowded
    draw_supporting_text(
        draw, subtitle, x=56, y=supp_y,
        max_w=545 if hero_added else 920, size=29, max_lines=4,
    )

    # Bottom footer (tagline + source, NO brand text)
    draw_bottom_footer(img, draw, source=source, W=W, H=H)

    # Top-right crown logo ONLY
    img = paste_watermark(img, max_size=118, margin=34)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, optimize=True, subsampling=0)
    return buf.getvalue()

def draw_stadium_bg(W=1080, H=1350):
    """Dark navy stadium atmosphere with floodlights, faint pitch lines and cinematic vignette."""
    img = Image.new("RGB", (W, H), (6, 10, 20))
    draw = ImageDraw.Draw(img, "RGBA")

    # Deep navy to black vertical gradient
    for y in range(H):
        t = y / float(H)
        r = int(8 + 8 * (1 - t))
        g = int(14 + 12 * (1 - t))
        b = int(28 + 26 * (1 - t))
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    # Stadium floodlight cones from top corners
    for cx, cy, rad in ((-80, -40, 520), (W + 80, -40, 520)):
        for i in range(14):
            alpha = max(2, 18 - i)
            draw.ellipse([cx - rad + i * 18, cy - 40 + i * 12, cx + rad - i * 18, cy + 320 - i * 10],
                         outline=(235, 185, 45, alpha), width=2)

    # Faint pitch center circle & halfway line
    r = 250
    draw.ellipse([W // 2 - r, 640 - r, W // 2 + r, 640 + r], outline=(255, 255, 255, 16), width=2)
    draw.line([(W // 2, 0), (W // 2, H)], fill=(255, 255, 255, 10), width=2)
    draw.rectangle([40, 40, W - 40, H - 40], outline=(235, 185, 45, 24), width=2)

    # Subtle bottom dark fade for footer readability
    for y in range(H - 260, H):
        t = (y - (H - 260)) / 260.0
        draw.line([(0, y), (W, y)], fill=(4, 6, 12, int(200 * t)))

    return img, draw


def fit_club_name(draw, name, font, max_w):
    """Split club name into up to 2 clean lines fitting max_w."""
    words = re.sub(r"\s+", " ", (name or "").strip().upper()).split()
    if not words:
        return [""]
    full = " ".join(words)
    if draw.textlength(full, font=font) <= max_w or len(words) == 1:
        return [full]
    best = None
    for i in range(1, len(words)):
        l1 = " ".join(words[:i])
        l2 = " ".join(words[i:])
        w = max(draw.textlength(l1, font=font), draw.textlength(l2, font=font))
        if best is None or w < best[0]:
            best = (w, [l1, l2])
    return best[1] if best else [full]


def make_pre_match_graphic(comp, home, away, home_crest, away_crest, subtitle="", source="FOOTBALL DATA"):
    """Strict 1080x1350 4:5 premium pre-match preview per THEGOALPOST layout rules."""
    W, H = 1080, 1350
    img, draw = draw_stadium_bg(W, H)

    # 1. TOP SECTION: competition label top-left (yellow box, black text)
    comp_text = (comp or "PREMIER LEAGUE").upper()[:28]
    c_font = get_font(26, True)
    cw = int(draw.textlength(comp_text, font=c_font))
    draw.rectangle([60, 56, 60 + cw + 36, 108], fill=GOLD)
    draw.text((78, 66), comp_text, fill=BG_BLACK, font=c_font)

    # 2. MAIN HEADLINE: both complete club names, bold uppercase white, VS in gold
    home_up = (home or "HOME").upper()
    away_up = (away or "AWAY").upper()
    head_font = get_font(66, True)
    max_head_w = 950

    # Try single line first
    line_full = f"{home_up} VS {away_up}"
    if draw.textlength(line_full, font=head_font) <= max_head_w:
        head_lines = [(home_up, WHITE), (" VS ", GOLD), (away_up, WHITE)]
        y_head = 185
        cx = (W - draw.textlength(line_full, font=head_font)) / 2
        for txt, col in head_lines:
            draw.text((cx + 3, y_head + 3), txt, font=head_font, fill=(0, 0, 0, 200))
            draw.text((cx, y_head), txt, font=head_font, fill=col)
            cx += draw.textlength(txt, font=head_font)
        head_bottom = y_head + 78
    else:
        # Two lines: HOME VS / AWAY or HOME / VS AWAY — fit cleanly
        h_font = get_font(60, True)
        l1 = f"{home_up} VS"
        l2 = away_up
        if draw.textlength(l1, font=h_font) > max_head_w or draw.textlength(l2, font=h_font) > max_head_w:
            head_lines_2 = fit_club_name(draw, home_up, get_font(48, True), 900) + ["VS"] + fit_club_name(draw, away_up, get_font(48, True), 900)
            f_use = get_font(48, True)
            yy = 165
            for ln in head_lines_2:
                col = GOLD if ln == "VS" else WHITE
                draw.text((W // 2 + 3, yy + 3), ln, font=f_use, fill=(0, 0, 0, 200), anchor="ma")
                draw.text((W // 2, yy), ln, font=f_use, fill=col, anchor="ma")
                yy += 58
            head_bottom = yy
        else:
            yy = 170
            for ln, col in ((home_up + " VS", WHITE), (away_up, WHITE)):
                # highlight VS gold in line 1
                if " VS" in ln:
                    part_a = ln[:-3]
                    draw.text((W // 2 + 3, yy + 3), part_a, font=h_font, fill=(0, 0, 0, 200), anchor="ma")
                    draw.text((W // 2, yy), part_a, font=h_font, fill=WHITE, anchor="ma")
                    w_a = draw.textlength(part_a + " ", font=h_font)
                    draw.text((W // 2 + 3 + w_a / 2, yy + 3), "VS", font=h_font, fill=(0, 0, 0, 200), anchor="ma")
                    draw.text((W // 2 + w_a / 2, yy), "VS", font=h_font, fill=GOLD, anchor="ma")
                else:
                    draw.text((W // 2 + 3, yy + 3), ln, font=h_font, fill=(0, 0, 0, 200), anchor="ma")
                    draw.text((W // 2, yy), ln, font=h_font, fill=col, anchor="ma")
                yy += 70
            head_bottom = yy

    # 3. PRE-MATCH PREVIEW LABEL immediately BELOW headline, centered, gold box with black text & side lines
    y_badge = head_bottom + 26
    badge_font = get_font(26, True)
    badge_txt = "PRE-MATCH PREVIEW"
    bw = int(draw.textlength(badge_txt, font=badge_font)) + 44
    bx1 = W // 2 - bw // 2
    bx2 = W // 2 + bw // 2
    draw.rectangle([bx1, y_badge, bx2, y_badge + 48], fill=GOLD)
    draw.text((W // 2, y_badge + 24), badge_txt, fill=BG_BLACK, font=badge_font, anchor="mm")
    # Thin gold lines on both sides
    draw.line([(60, y_badge + 24), (bx1 - 18, y_badge + 24)], fill=GOLD, width=3)
    draw.line([(bx2 + 18, y_badge + 24), (W - 60, y_badge + 24)], fill=GOLD, width=3)

    # 4. CLUB LOGOS: left & right equal size, large VS between
    logo_y = max(y_badge + 110, 520)
    logo_size = 210
    left_cx, right_cx = 250, W - 250
    center_y = logo_y + logo_size // 2

    def paste_logo_centered(url, cx, cy, box_size=210):
        if url:
            try:
                r = requests.get(url, timeout=15)
                r.raise_for_status()
                c = Image.open(io.BytesIO(r.content)).convert("RGBA")
                c.thumbnail((box_size, box_size), Image.Resampling.LANCZOS)
                img.paste(c, (cx - c.width // 2, cy - c.height // 2), c)
                return
            except Exception:
                pass
        # Placeholder emblem if crest missing
        d = ImageDraw.Draw(img, "RGBA")
        r0 = box_size // 2 - 12
        d.ellipse([cx - r0, cy - r0, cx + r0, cy + r0], fill=(16, 24, 40, 220), outline=GOLD, width=4)
        initials = (home if cx < W // 2 else away)[:3].upper()
        d.text((cx, cy), initials, fill=GOLD, font=get_font(54, True), anchor="mm")

    paste_logo_centered(home_crest, left_cx, center_y, logo_size)
    paste_logo_centered(away_crest, right_cx, center_y, logo_size)

    draw = ImageDraw.Draw(img, "RGBA")
    vs_font = get_font(96, True)
    draw.text((W // 2 + 4, center_y + 4), "VS", font=vs_font, fill=(0, 0, 0, 220), anchor="mm")
    draw.text((W // 2, center_y), "VS", font=vs_font, fill=GOLD, anchor="mm")

    # 5. CLUB NAMES directly underneath respective logos (~25% lower than logo centreline)
    name_y = center_y + int(logo_size * 0.62) + 34
    name_font = get_font(34, True)
    for team_name, cx in ((home_up, left_cx), (away_up, right_cx)):
        lines = fit_club_name(draw, team_name, name_font, 360)
        yy = name_y
        for ln in lines[:2]:
            draw.text((cx + 2, yy + 2), ln, font=name_font, fill=(0, 0, 0, 210), anchor="ma")
            draw.text((cx, yy), ln, font=name_font, fill=WHITE, anchor="ma")
            yy += 42

    # Optional subtle kickoff/form info below club names (no overlap)
    if subtitle:
        sub_text = re.sub(r"\s+", " ", subtitle).strip().upper()[:80]
        sub_font = get_font(24, False)
        draw.text((W // 2, name_y + 120), sub_text, fill=MUTED, font=sub_font, anchor="mm")

    # 7. FOOTER: thin gold divider + tagline + source (NO brand text)
    div_y = H - 110
    draw.rectangle([60, div_y, W - 60, div_y + 3], fill=GOLD)
    draw.text((60, div_y + 28), BRAND_TAGLINE, fill=(230, 234, 242), font=get_font(22, True))
    draw.text((W - 60, div_y + 28), f"SOURCE: {(source or 'FOOTBALL DATA').upper()}"[:38],
              fill=(185, 195, 210), font=get_font(20, False), anchor="ra")

    # Top-right crown logo ONLY
    img = paste_watermark(img, max_size=112, margin=46)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, optimize=True, subsampling=0)
    return buf.getvalue()


def make_editorial_match_graphic(comp, home, away, score_line, status_label,
                                 home_crest, away_crest, subtitle="", goals=None,
                                 minute_text="", source="FOOTBALL DATA"):
    W, H = 1080, 1350
    img, draw = draw_editorial_bg(W, H)

    # Top-left category/competition
    cat = f"{comp} • {status_label}"
    draw_category_label(draw, cat, x=56, y=62)

    # Headline
    title = f"{home} {score_line} {away}" if score_line != "VS" else f"{home} VS {away}"
    draw_headline_multicolor(draw, title, x=56, y=145, max_w=960, size=62, max_lines=2,
                             highlight_terms=[home.upper(), away.upper()])

    # Crests
    def paste_crest(url, pos, size=200):
        if not url:
            return
        try:
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            c = Image.open(io.BytesIO(r.content)).convert("RGBA")
            c.thumbnail((size, size), Image.Resampling.LANCZOS)
            img.paste(c, pos, c)
        except Exception:
            pass

    paste_crest(home_crest, (120, 330), 210)
    paste_crest(away_crest, (W - 330, 330), 210)

    # Big score in gold/white
    draw = ImageDraw.Draw(img, "RGBA")
    draw.text((W // 2, 430), score_line, fill=WHITE, font=get_font(128, True), anchor="mm")
    draw.text((220, 585), home.upper()[:16], fill=WHITE, font=get_font(36, True), anchor="mm")
    draw.text((W - 220, 585), away.upper()[:16], fill=WHITE, font=get_font(36, True), anchor="mm")
    status_txt = (status_label + (f" • {minute_text}" if minute_text else "")).upper()
    draw.text((W // 2, 585), status_txt, fill=GOLD, font=get_font(32, True), anchor="mm")

    # Goals & assists panel
    gl = format_goals_line(goals or [], limit=5)
    y = 680
    if gl:
        draw.rectangle([56, y - 26, W - 56, y + 220], fill=(12, 16, 24, 215),
                       outline=(235, 185, 45, 110), width=2)
        draw.text((80, y - 8), "GOALS & ASSISTS", fill=GOLD, font=get_font(24, True))
        gy = y + 46
        for ln in wrap_text(gl, 64, 3):
            draw.text((80, gy), ln, fill=WHITE, font=get_font(30, True))
            gy += 48

    if subtitle:
        draw.text((W // 2, 1000), subtitle.upper()[:56], fill=MUTED, font=get_font(28, True), anchor="mm")

    draw_bottom_footer(img, draw, source=source, W=W, H=H)
    img = paste_watermark(img, max_size=118, margin=34)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, optimize=True, subsampling=0)
    return buf.getvalue()


def make_editorial_debate_graphic(topic, question, img1_b, img2_b, n1="", n2="",
                                  source="THEGOALPOST"):
    W, H = 1080, 1350
    img, draw = draw_editorial_bg(W, H)
    draw_category_label(draw, "FAN DEBATE", x=56, y=62)

    draw_headline_multicolor(draw, topic, x=56, y=150, max_w=950, size=70, max_lines=3,
                             highlight_terms=[n1.upper(), n2.upper()])

    # Two player portraits
    def paste_side(b, pos, name):
        if not b:
            return
        im = open_pil_raw(b)
        if not im:
            return
        if _has_alpha(im):
            im = im.convert("RGBA")
            im.thumbnail((390, 560), Image.Resampling.LANCZOS)
            img.paste(im, pos, im)
        else:
            im = ImageOps.fit(im.convert("RGB"), (380, 540), method=Image.Resampling.LANCZOS)
            mask = Image.new("L", (380, 540), 255)
            md = ImageDraw.Draw(mask)
            for yy in range(90):
                md.line([(0, yy), (380, yy)], fill=int(255 * (yy / 90.0)))
            img.paste(im, pos, mask)

    paste_side(img1_b, (50, 460), n1)
    paste_side(img2_b, (W - 430, 460), n2)

    draw = ImageDraw.Draw(img, "RGBA")
    draw.text((W // 2, 700), "VS", fill=GOLD, font=get_font(104, True), anchor="mm")
    if n1:
        draw.text((240, 1015), n1.upper()[:15], fill=WHITE, font=get_font(32, True), anchor="mm")
    if n2:
        draw.text((W - 240, 1015), n2.upper()[:15], fill=WHITE, font=get_font(32, True), anchor="mm")

    if question:
        draw_supporting_text(draw, question.upper(), x=56, y=1085, max_w=960, size=28, max_lines=2)

    draw_bottom_footer(img, draw, source=source, W=W, H=H)
    img = paste_watermark(img, max_size=118, margin=34)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, optimize=True, subsampling=0)
    return buf.getvalue()


def make_editorial_player_graphic(player_name, team_name, league_name, goals, assists,
                                  photo_img=None, source="THE SPORTS DB"):
    W, H = 1080, 1350
    img, draw = draw_editorial_bg(W, H)

    if photo_img:
        img = composite_player_dominant(img, photo_img, box=(380, 190, 1060, 1240))

    draw = ImageDraw.Draw(img, "RGBA")
    for x in range(600):
        alpha = int(175 * (1 - x / 600.0))
        draw.line([(x, 0), (x, H)], fill=(6, 8, 14, alpha))

    draw_category_label(draw, f"{league_name} • PLAYER SPOTLIGHT", x=56, y=62)

    draw_headline_multicolor(draw, player_name, x=56, y=165, max_w=550, size=80, max_lines=3,
                             highlight_terms=[player_name.split()[-1].upper()])

    draw.text((56, 540), f"CLUB: {team_name.upper()}"[:32], fill=MUTED, font=get_font(30, True))

    # Stats box
    draw.rectangle([56, 610, 470, 770], fill=(12, 16, 24, 225), outline=GOLD, width=3)
    draw.text((80, 640), f"⚽ GOALS: {goals}", fill=WHITE, font=get_font(36, True))
    draw.text((80, 700), f"🎯 ASSISTS: {assists}", fill=GOLD, font=get_font(36, True))

    draw_supporting_text(
        draw,
        f"{player_name} continues to deliver standout performances in the {league_name} for {team_name}.",
        x=56, y=820, max_w=540, size=29, max_lines=4,
    )

    draw_bottom_footer(img, draw, source=source, W=W, H=H)
    img = paste_watermark(img, max_size=118, margin=34)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, optimize=True, subsampling=0)
    return buf.getvalue()


def make_editorial_table_graphic(league_name, rows, source="FOOTBALL DATA"):
    W, H = 1080, 1350
    img, draw = draw_editorial_bg(W, H)
    draw_category_label(draw, f"{league_name} STANDINGS", x=56, y=62)
    draw_headline_multicolor(draw, f"{league_name} TABLE", x=56, y=145, max_w=950, size=68,
                             max_lines=2, highlight_terms=[league_name.split()[0].upper()])

    y = 330
    draw.rectangle([56, y - 30, W - 56, y + 360], fill=(12, 16, 24, 225),
                   outline=(235, 185, 45, 100), width=2)
    for i, r in enumerate(rows[:6], start=1):
        draw.text((92, y), f"#{i}", fill=GOLD, font=get_font(36, True))
        draw.text((190, y), r["team"][:20].upper(), fill=WHITE, font=get_font(36, True))
        draw.text((W - 96, y), f"{r['pts']} PTS", fill=GOLD, font=get_font(36, True), anchor="ra")
        y += 56

    draw_bottom_footer(img, draw, source=source, W=W, H=H)
    img = paste_watermark(img, max_size=118, margin=34)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95, optimize=True, subsampling=0)
    return buf.getvalue()


def make_vertical_editorial_frame(title, subtitle="", photo_bytes=None):
    """9:16 (1080x1920) Reel frame matching the same brand system."""
    W, H = 1080, 1920
    img, draw = draw_editorial_bg(W, H)
    if photo_bytes:
        img = composite_scene_photo(img, photo_bytes, box=(260, 260, 1050, 1600))
    draw = ImageDraw.Draw(img, "RGBA")

    draw_category_label(draw, "THEGOALPOST REEL", x=56, y=70)
    draw_headline_multicolor(draw, title, x=56, y=620, max_w=940, size=88, max_lines=4)

    if subtitle:
        draw.rectangle([56, 1320, W - 56, 1490], fill=(12, 16, 24, 225), outline=GOLD, width=3)
        for i, ln in enumerate(wrap_text(subtitle.upper(), 30, 2)):
            draw.text((W // 2, 1375 + i * 52), ln, fill=WHITE, font=get_font(40, True), anchor="mm")

    # Footer
    div_y = H - 130
    draw.rectangle([56, div_y, W - 56, div_y + 3], fill=GOLD)
    draw.text((56, div_y + 32), BRAND_TAGLINE, fill=(225, 230, 240), font=get_font(26, True))
    draw.text((W - 56, div_y + 32), "⚽ FOLLOW FOR MORE", fill=GOLD, font=get_font(26, True), anchor="ra")

    img = paste_watermark(img, max_size=124, margin=38)
    return to_png_bytes(img)


def get_article_images(chosen, entity_queries=None):
    """Builds the 1080x1350 premium editorial card from a verified news story."""
    title = (chosen.get("title") or "").strip()
    desc = (chosen.get("desc") or "").strip()

    rss_raw = download_image_bytes(chosen.get("image"))
    og_url = fetch_og_image(chosen.get("link")) if chosen.get("link") else None
    og_raw = download_image_bytes(og_url) if og_url else None
    scene_raw = og_raw if og_raw and len(og_raw) > len(rss_raw or b"") else rss_raw

    player_img, player_name, club_crest, club_name = extract_visual_subject(title, desc)

    # If headline had no detected player name, try entity_queries
    if not player_img and entity_queries:
        for q in entity_queries[:2]:
            im, _ = get_real_player_photo(q)
            if im:
                player_img = im
                player_name = q
                break

    low = (title + " " + desc).lower()
    if any(k in low for k in ("transfer", "sign", "signs", "loan", "bid", "deal", "joins", "fee")):
        category = "TRANSFER NEWS"
    elif any(k in low for k in ("injury", "injur", "ruled out", "sidelined", "fitness")):
        category = "INJURY NEWS"
    elif any(k in low for k in ("official", "confirmed", "announced", "sacked", "appointed")):
        category = "BREAKING NEWS"
    else:
        category = "BREAKING NEWS"

    support = desc[:170] if desc else f"Latest confirmed development from {chosen.get('source', 'football sources')}."
    graphic = make_editorial_news_graphic(
        category=category,
        title=title,
        subtitle=support,
        source=chosen.get("source", "THEGOALPOST"),
        player_img=player_img,
        club_crest=club_crest,
        scene_photo_bytes=scene_raw,
    )
    credits = chosen.get("source", "RSS")
    if player_img:
        credits += " / TheSportsDB"
    return [(graphic, "editorial_news.jpg")], credits



# ===== REAL MATCH MOMENT REELS =====

def has_audio_stream(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                            "stream=index", "-of", "csv=p=0", path], capture_output=True, text=True, timeout=30)
        return bool(r.stdout.strip())
    except Exception:
        return False

def get_highlight_video_url(date_str):
    try:
        r = requests.get(f"https://www.thesportsdb.com/api/v1/json/3/eventshighlights.php?d={date_str}", timeout=20)
        if r.status_code != 200:
            return None
        for e in ((r.json().get("event") or r.json().get("events") or [])):
            vid = e.get("strVideo")
            if vid and ("youtube.com" in vid or "youtu.be" in vid):
                return {"url": vid, "title": e.get("strEvent") or e.get("strFilename") or "Football Highlights",
                        "home": e.get("strHomeTeam", ""), "away": e.get("strAwayTeam", ""),
                        "score": f'{e.get("intHomeScore","?")}-{e.get("intAwayScore","?")}'}
    except Exception:
        pass
    return None

def get_scorebat_highlights():
    try:
        r = requests.get("https://www.scorebat.com/video-api/v3/", headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0 Safari/537.36",
            "Accept": "application/json", "Referer": "https://www.scorebat.com/"}, timeout=25)
        if r.status_code != 200:
            return []
        out = []
        for item in (r.json().get("response") or []):
            for v in (item.get("videos") or []):
                emb = v.get("embed", "")
                mp4 = re.search(r'https?://[^"\'\s<>]+\.mp4[^"\'\s<>]*', emb)
                m3u8 = re.search(r'https?://[^"\'\s<>]+\.m3u8[^"\'\s<>]*', emb)
                src = re.search(r'src=["\']([^"\']+)["\']', emb)
                out.append({"title": item.get("title", ""), "date": item.get("date", ""),
                            "mp4": mp4.group(0) if mp4 else (m3u8.group(0) if m3u8 else None),
                            "src": src.group(1) if src else None})
        return out
    except Exception as e:
        print("ScoreBat failed:", e)
        return []

def download_direct_mp4(url, out_path):
    try:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.scorebat.com/"}
        if ".m3u8" in url:
            cmd = ["ffmpeg", "-y", "-headers", "Referer: https://www.scorebat.com/\r\n", "-i", url, "-t", "15", "-c", "copy", out_path]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            return out_path if res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 40000 else None
        r = requests.get(url, headers=headers, timeout=60, stream=True)
        if r.status_code != 200:
            return None
        with open(out_path, "wb") as f:
            for chunk in r.iter_content(65536):
                if chunk: f.write(chunk)
        return out_path if os.path.getsize(out_path) > 40000 else None
    except Exception:
        return None

def download_youtube_clip_robust(url, out_path, max_seconds=15):
    for client in ("android_vr,web_safari,ios", "android,web", "tv"):
        try:
            res = subprocess.run([
                "yt-dlp", "-f", "best[height<=1080][ext=mp4]/best[height<=1080]/best",
                "--download-sections", "*8-23", "--force-keyframes-at-cuts", "--no-playlist",
                "--extractor-args", f"youtube:player_client={client}", "-o", out_path, url
            ], capture_output=True, text=True, timeout=180)
            if res.returncode == 0:
                base, folder = os.path.splitext(os.path.basename(out_path))[0], os.path.dirname(out_path)
                for f in os.listdir(folder):
                    if f.startswith(base) and f.endswith(".mp4"):
                        return os.path.join(folder, f)
        except Exception:
            pass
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
            music_idx, next_idx = next_idx, next_idx + 1
        if has_logo:
            cmd += ["-loop", "1", "-i", LOGO_PATH]
            logo_idx, next_idx = next_idx, next_idx + 1
        vf = "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30[vbase]"
        vf += f";[{logo_idx}:v]scale=160:-1,format=rgba[logo];[vbase][logo]overlay=W-w-30:30:shortest=1[v]" if has_logo else ";[vbase]null[v]"
        map_audio = False
        if use_music and clip_has_audio:
            vf += f";[0:a]volume={ORIGINAL_AUDIO_VOLUME}[orig];[{music_idx}:a]volume={MUSIC_VOLUME_DUCKED}[bgm];[orig][bgm]amix=inputs=2:duration=first:dropout_transition=2[a]"
            map_audio = True
        elif use_music:
            vf += f";[{music_idx}:a]volume={MUSIC_VOLUME_FRAMES}[a]"
            map_audio = True
        elif clip_has_audio:
            vf += f";[0:a]volume={ORIGINAL_AUDIO_VOLUME}[a]"
            map_audio = True
        cmd += ["-filter_complex", vf, "-map", "[v]"]
        cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2"] if map_audio else ["-an"]
        cmd += ["-t", str(max_seconds), "-c:v", "libx264", "-preset", "fast", "-crf", "22", "-r", "30", "-movflags", "+faststart", out_path]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        return res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 10000
    except Exception as e:
        print("clip reel failed:", e)
        return False

def upload_reel_to_facebook(video_path, description):
    try:
        init = requests.post(f"https://graph.facebook.com/v21.0/{PAGE_ID}/video_reels",
                             data={"upload_phase": "start", "access_token": TOKEN}, timeout=60)
        if init.status_code != 200:
            print("Reel init failed:", init.text[:250])
            return None
        data = init.json()
        vid, url = data.get("video_id"), data.get("upload_url")
        if not vid or not url:
            return None
        with open(video_path, "rb") as f:
            up = requests.post(url, headers={"Authorization": f"OAuth {TOKEN}", "offset": "0",
                                             "file_size": str(os.path.getsize(video_path))}, data=f, timeout=300)
        print("Reel upload:", up.status_code)
        if up.status_code not in (200, 201):
            return None
        fin = requests.post(f"https://graph.facebook.com/v21.0/{PAGE_ID}/video_reels",
                            data={"upload_phase": "finish", "video_id": vid,
                                  "description": description, "video_state": "PUBLISHED", "access_token": TOKEN}, timeout=60)
        print("Reel finish:", fin.status_code)
        return fin.json() if fin.status_code == 200 else None
    except Exception as e:
        print("Reel upload exception:", e)
        return None

def register_reel_post():
    global last_post_ts, last_reel_ts
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    posted.append(f"reel_{today}_{int(time.time())}")
    last_post_ts = last_reel_ts = time.time()

def try_real_moment_reel(matches=None):
    if not can_post_reel(REEL_MIN_GAP):
        return False
    clip_path = "/tmp/real_clip.mp4"
    got, title, home, away, score = None, "Football Highlights", "", "", ""
    for item in get_scorebat_highlights()[:10]:
        if item.get("mp4"):
            got = download_direct_mp4(item["mp4"], clip_path)
            if got:
                title = item.get("title") or title
                break
        if item.get("src"):
            got = download_youtube_clip_robust(item["src"], clip_path, 15)
            if got:
                title = item.get("title") or title
                break
    if not got:
        for d_back in range(0, 4):
            d = (datetime.now(timezone.utc) - timedelta(days=d_back)).strftime("%Y-%m-%d")
            hl = get_highlight_video_url(d)
            if hl:
                title, home, away, score = hl["title"], hl["home"], hl["away"], hl["score"]
                got = download_youtube_clip_robust(hl["url"], clip_path, 15)
                if got:
                    break
    if not got:
        print("No real match clip available — skipping reel.")
        return False
    key = f"realreel_{normalize_text(title)[:55]}_{datetime.now(timezone.utc).strftime('%Y-%m-%d_%H')}"
    if key in posted:
        return False
    low = title.lower()
    music = MUSIC_MAP["goal"] if ("goal" in low or "highlights" in low) else MUSIC_MAP["matchday"]
    out_path = "/tmp/reel_real_moment.mp4"
    if not make_vertical_clip_reel(got, out_path, music_path=music, max_seconds=12):
        return False
    desc = f"🔥 {title}\n" + (f"{home} {score} {away}\n" if home and away else "") + "\nWhat was the moment of the match? 👇"
    desc = ensure_hashtags(desc, ["#Highlights", "#Football"]) + f"\n{BRAND} — Football, Beyond the 90 Minutes"
    if upload_reel_to_facebook(out_path, desc):
        posted.append(key)
        register_reel_post()
        telegram_notify(f"🎬 <b>Real Match Reel posted</b>\n{title}")
        return True
    return False

# ===== POST GENERATORS =====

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
        prompt = short_caption_prompt("LIVE MATCH UPDATE", "Football Data",
                                      f"LIVE: {home} {score_line} {away} | {comp}",
                                      f"Status: {status_label}. Minute: {minute_text or 'live'}. Score: {score_line}. Goals: {goals_line}.",
                                      "Mention exact scorers/assists. Max 40 words.", code, max_words=40)
        msg = ensure_hashtags(ask_gemini(prompt, 0.65, 350, fallback), LEAGUE_TAGS.get(code, []))
        if is_duplicate_caption(msg, strict=False):
            posted.append(state_key)
            continue
        graphic = make_editorial_match_graphic(comp, home, away, score_line, status_label,
                                               m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
                                               "LIVE MATCH UPDATE", goals=goals, minute_text=minute_text)
        if publish_with_images(msg, [(graphic, "live_score.jpg")], source_name="Football Data"):
            posted.append(state_key)
            return True
        return False
    return False

def try_post_match(matches):
    if not can_post(LIVE_MIN_GAP):
        return False
    now = datetime.now(timezone.utc)
    finished = []
    for m in matches:
        if m.get("status") != "FINISHED" or not m.get("utcDate"):
            continue
        dt = datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00"))
        key = f"post_{m['id']}"
        if now - timedelta(hours=18) <= dt <= now and key not in posted:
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
    extra = f"Goals: {goals_line or 'None'}. Form: {home} {get_local_team_form(matches, home, code)['form']} | {away} {get_local_team_form(matches, away, code)['form']}."
    fallback = f"🏁 FT: {home} {score_line} {away}\n{goals_line}\n\nWhat did you make of the match? 👇"
    prompt = short_caption_prompt("POST-MATCH SUMMARY", "Football Data",
                                  f"FT: {home} {score_line} {away} | {comp}",
                                  f"Full time. Scorers/Assists: {goals_line or 'None'}.", extra, code, max_words=75)
    msg = ensure_hashtags(ask_gemini(prompt, 0.7, 500, fallback), LEAGUE_TAGS.get(code, []) + ["#PostMatch"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    graphic = make_editorial_match_graphic(comp, home, away, score_line, "FULL TIME",
                                           m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
                                           "Post-Match Summary", goals=goals)
    if publish_with_images(msg, [(graphic, "post_match.jpg")], source_name="Football Data"):
        posted.append(key)
        return True
    return False

def try_pre_match(matches):
    if not can_post(LIVE_MIN_GAP):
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
    prompt = short_caption_prompt("PRE-MATCH PREVIEW", "Football Data",
                                  f"PREVIEW: {home} vs {away} | {comp}",
                                  f"Kickoff within 2 hours. Form: {home} {get_local_team_form(matches, home, code)['form']}, {away} {get_local_team_form(matches, away, code)['form']}.",
                                  "Add 1 bold score prediction. Max 65 words.", code, max_words=65)
    msg = ensure_hashtags(ask_gemini(prompt, 0.7, 450, fallback), LEAGUE_TAGS.get(code, []) + ["#MatchPreview"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
        graphic = make_pre_match_graphic(
        comp, home, away,
        m["homeTeam"].get("crest"), m["awayTeam"].get("crest"),
        subtitle=f"Kickoff: {m.get('utcDate','')[:16].replace('T',' ')} UTC",
        source="FOOTBALL DATA",
    )
    if publish_with_images(msg, [(graphic, "pre_match.jpg")], source_name="Football Data"):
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
    chosen, cluster, max_tier, ds, _ = selected
    print(f"TRENDING #1: {chosen['title']} | {chosen['source']} | tier={max_tier} | sources={ds}")
    fallback = f"🚨 BREAKING: {chosen['title']}\n\n{chosen['desc'][:150]}"
    prompt = short_caption_prompt("BREAKING FOOTBALL NEWS", chosen["source"], chosen["title"], chosen["desc"],
                                  f"Verified across {ds} source(s). Use ONLY facts above. Max 60 words.", max_words=60)
    msg = ensure_hashtags(ask_gemini(prompt, 0.6, 380, fallback), news_extra_tags(chosen, max_tier, ds))
    if is_duplicate_caption(msg, strict=False):
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ {BRAND} — Football, Beyond the 90 Minutes"
    if publish_with_images(msg, images[:3], source_name=credit, first_comment=first_comment):
        for c in cluster:
            mark_story_used(c)
        return True
    return False

def news_extra_tags(rep, max_tier, ds):
    text = (rep.get("title", "") + " " + rep.get("desc", "")).lower()
    tags = []
    for k, v in {"premier league": "PL", "la liga": "PD", "serie a": "SA", "bundesliga": "BL1",
                 "ligue 1": "FL1", "champions league": "CL", "europa league": "EL"}.items():
        if k in text and v in LEAGUE_TAGS:
            tags.append(LEAGUE_TAGS[v][0])
            break
    for club, tag in TOP_CLUB_TAGS.items():
        if club in text and tag not in tags:
            tags.append(tag)
        if len(tags) >= 3:
            break
    if re.search(r"(transfer|sign|loan|deal|bid|joins|unveil)", text, re.I): tags.append("#TransferNews")
    if re.search(r"(injur|ruled out|doubt)", text, re.I): tags.append("#InjuryNews")
    tags += ["#Football", "#TheGoalPost"] if (max_tier >= 4 or ds >= 2) else ["#Football"]
    return list(dict.fromkeys(tags))[:5]

def try_transfer_rumour():
    if not can_post(NEWS_MIN_GAP):
        return False
    fresh = filter_fresh_and_clustered(get_cached_rss())
    kw = re.compile(r"(transfer|sign|loan|deal|here we go|official|bid|contract|unveil|target|move|joins|agree|fee|rumou?r)", re.I)
    matched = [c for c in fresh if kw.search(c["title"] + " " + c["desc"])]
    if not matched:
        return False
    chosen = matched[0]
    fallback = f"🔄 TRANSFER: {chosen['title']}\n\n{chosen['desc'][:160]}"
    prompt = short_caption_prompt("TRANSFER NEWS / RUMOUR", chosen["source"], chosen["title"], chosen["desc"],
                                  "Label official vs rumour clearly. Max 60 words.", max_words=60)
    msg = ensure_hashtags(ask_gemini(prompt, 0.7, 400, fallback), ["#TransferNews"])
    if is_duplicate_caption(msg, strict=True):
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ {BRAND} — Football, Beyond the 90 Minutes"
    if publish_with_images(msg, images[:3], source_name=credit, first_comment=first_comment, enable_rumor_disclaimer=True):
        mark_story_used(chosen)
        return True
    return False

def try_interview_attitude():
    if not can_post(NEWS_MIN_GAP):
        return False
    fresh = filter_fresh_and_clustered(get_cached_rss())
    kw = re.compile(r"(interview|says|admits|reveals|boss|coach|manager|mentality|quotes|confident|insists|praises)", re.I)
    matched = [c for c in fresh if kw.search(c["title"] + " " + c["desc"])]
    if not matched:
        return False
    chosen = matched[0]
    fallback = f"🎙️ {chosen['title']}\n\n{chosen['desc'][:160]}"
    prompt = short_caption_prompt("INTERVIEW / GAME ATTITUDE", chosen["source"], chosen["title"], chosen["desc"],
                                  "Focus on quotes/mentality. Max 60 words.", max_words=60)
    msg = ensure_hashtags(ask_gemini(prompt, 0.7, 400, fallback))
    if is_duplicate_caption(msg, strict=True):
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
    chosen = fresh[0]
    fallback = f"📋 TACTICS: {chosen['title']}\n\n{chosen['desc'][:160]}"
    prompt = short_caption_prompt("TACTICAL ANALYSIS", chosen["source"], chosen["title"], chosen["desc"],
                                  "Explain formation/pressing briefly. Max 60 words.", max_words=60)
    msg = ensure_hashtags(ask_gemini(prompt, 0.7, 400, fallback), ["#Tactics"])
    if is_duplicate_caption(msg, strict=True):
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
        r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/scorers?limit=10",
                         headers={"X-Auth-Token": FOOTBALL_API_KEY}, timeout=20)
        if r.status_code != 200:
            return False
        for s in (r.json().get("scorers") or []):
            p_name = s["player"]["name"]
            key = f"player_{code}_{normalize_text(p_name)}_{s.get('goals')}_{s.get('assists')}"
            if key in posted:
                continue
            team_name, goals, assists = s["team"]["name"], s.get("goals", 0), s.get("assists", 0)
            league_name = LEAGUE_NAMES.get(code, code)
            fallback = f"🎯 {p_name} ({team_name})\n⚽ {goals} goals • 🎯 {assists} assists\n\nBest form in {league_name}? 👇"
            prompt = short_caption_prompt("PLAYER SPOTLIGHT", "Football Data",
                                          f"{p_name} — {goals}G {assists}A",
                                          f"{p_name} ({team_name}): {goals} goals, {assists} assists in {league_name}.",
                                          "Max 50 words.", code, max_words=50)
            msg = ensure_hashtags(ask_gemini(prompt, 0.7, 350, fallback), LEAGUE_TAGS.get(code, []) + ["#TopScorer"])
            if is_duplicate_caption(msg, strict=True):
                posted.append(key)
                return False
            photo_img, _ = get_real_player_photo(p_name)
            card = make_editorial_player_graphic(p_name, team_name, league_name, goals, assists, photo_img)
            if publish_with_images(msg, [(card, "player_spotlight.jpg")], source_name="Football Data / TheSportsDB"):
                posted.append(key)
                return True
            break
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
    fallback = f"📊 {league_name} xG\n🔥 {top['name']} ({top['xg_last5']})\n📉 {low['name']} ({low['xg_last5']})"
    prompt = short_caption_prompt("TEAM xG INSIGHT", "Understat", f"{league_name} xG Leaders",
                                  f"Best: {top['name']} xG {top['xg_last5']}. Struggling: {low['name']} xG {low['xg_last5']}.",
                                  "Max 45 words.", code, max_words=45)
    msg = ensure_hashtags(ask_gemini(prompt, 0.7, 300, fallback), LEAGUE_TAGS.get(code, []) + ["#xG"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    p_img, _, _ = extract_visual_subject(top["name"], "")
    card = make_editorial_news_graphic("TACTICAL ANALYSIS", f"{league_name} xG Leaders",
                                       f"Top: {top['name']} ({top['xg_last5']}) • Struggling: {low['name']} ({low['xg_last5']})",
                                       "Understat", player_img=p_img)
    if publish_with_images(msg, [(card, "xg_card.jpg")], source_name="Understat"):
        posted.append(key)
        return True
    return False

def try_standings():
    global standings_snapshot
    if not can_post(NEWS_MIN_GAP):
        return False
    codes = ["CL", "PL", "PD", "BL1", "SA", "FL1", "DED", "PPL"]
    code = codes[datetime.now(timezone.utc).timetuple().tm_yday % len(codes)]
    table_key = f"table_{code}_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if table_key in posted:
        return False
    try:
        r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/standings",
                         headers={"X-Auth-Token": FOOTBALL_API_KEY}, timeout=20)
        if r.status_code != 200:
            return False
        total = next((st.get("table", []) for st in r.json().get("standings", []) if st.get("type") == "TOTAL"), [])
        if not total:
            return False
        rows = [{"team": row["team"]["name"], "pts": row["points"]} for row in total[:6]]
        league_name = LEAGUE_NAMES.get(code, code)
        fallback = f"📊 {league_name} table\n🥇 {rows[0]['team']}\n🥈 {rows[1]['team'] if len(rows)>1 else ''}\n\nCan they hold on? 👇"
        prompt = short_caption_prompt("STANDINGS UPDATE", "Football Data",
                                      f"{league_name} standings: {rows[0]['team']} top",
                                      f"Top 2: {rows[0]['team']}, {rows[1]['team'] if len(rows)>1 else ''}.",
                                      "Max 40 words.", code, max_words=40)
        msg = ensure_hashtags(ask_gemini(prompt, 0.7, 280, fallback), LEAGUE_TAGS.get(code, []) + ["#LeagueTable"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(table_key)
            return False
        card = make_editorial_table_graphic(league_name, rows)
        if publish_with_images(msg, [(card, "standings.jpg")], source_name="Football Data"):
            posted.append(table_key)
            standings_snapshot[code] = [r["team"] for r in rows]
            return True
    except Exception as e:
        print("Standings failed:", e)
    return False

def try_player_comparison():
    if not can_post(NEWS_MIN_GAP):
        return False
    key = f"compare_{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"
    if key in posted:
        return False
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1"])
    try:
        r = requests.get(f"https://api.football-data.org/v4/competitions/{code}/scorers?limit=10",
                         headers={"X-Auth-Token": FOOTBALL_API_KEY}, timeout=20)
        scorers = r.json().get("scorers", []) if r.status_code == 200 else []
        if len(scorers) < 2:
            return False
        s1, s2 = scorers[0], scorers[1]
        n1, t1, g1, a1 = s1["player"]["name"], s1["team"]["name"], s1.get("goals", 0), s1.get("assists", 0)
        n2, t2, g2, a2 = s2["player"]["name"], s2["team"]["name"], s2.get("goals", 0), s2.get("assists", 0)
        league = LEAGUE_NAMES.get(code, code)
        fallback = f"⚔️ {n1} vs {n2}\n\n{n1}: {g1}G {a1}A | {n2}: {g2}G {a2}A\n\nWho's ahead? 👇"
        prompt = short_caption_prompt("PLAYER COMPARISON", "Football Data", f"{n1} vs {n2}",
                                      f"{n1} ({t1}): {g1}G {a1}A. {n2} ({t2}): {g2}G {a2}A in {league}.",
                                      "Max 50 words.", code, max_words=50)
        msg = ensure_hashtags(ask_gemini(prompt, 0.7, 350, fallback), LEAGUE_TAGS.get(code, []) + ["#TopScorer"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(key)
            return False
        card = make_editorial_debate_graphic(f"{n1} vs {n2}", f"{g1}G {a1}A vs {g2}G {a2}A in {league}",
                                             get_real_player_image_bytes(n1), get_real_player_image_bytes(n2), n1, n2)
        if publish_with_images(msg, [(card, "compare.jpg")], source_name="Football Data / TheSportsDB"):
            posted.append(key)
            return True
    except Exception as e:
        print("Comparison failed:", e)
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
    msg = ensure_hashtags(ask_gemini(prompt, 0.85, 280, fallback), ["#FootballDebate"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    parts = re.split(r"\bor\b|,|vs", question, flags=re.I)
    imgs = []
    names = []
    for p in parts[:2]:
        p_clean = p.strip(" ?!.")
        names.append(p_clean)
        imgs.append(get_real_player_image_bytes(p_clean) if len(p_clean) > 2 else None)
    card = make_editorial_debate_graphic(topic, question, imgs[0], imgs[1] if len(imgs) > 1 else None,
                                         names[0] if names else "", names[1] if len(names) > 1 else "")
    if publish_with_images(msg, [(card, "debate.jpg")], source_name=BRAND):
        posted.append(key)
        return True
    return False

def try_weekly_roundup():
    if datetime.now(timezone.utc).weekday() != 6 or not can_post(NEWS_MIN_GAP):
        return False
    week_key = f"weekly_{datetime.now(timezone.utc).strftime('%Y-W%W')}"
    if week_key in posted:
        return False
    titles_text = "; ".join([m.get("title", "") for m in recent_meta[-10:] if m.get("title")][-8:]) or "Top European league clashes and transfers."
    prompt = f"Write a SHORT Sunday WEEK IN REVIEW caption (max 75 words). Topics: {titles_text}. Hook + highlights + fan question + hashtags. Output ONLY caption."
    fallback = "🗓️ WEEK IN REVIEW\n\nBig league battles, transfer buzz, title races heating up.\n\nYour highlight of the week? 👇"
    msg = ensure_hashtags(ask_gemini(prompt, 0.8, 450, fallback), ["#WeeklyRoundup", "#TheGoalPost", "#Football"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(week_key)
        return False
    card = make_editorial_news_graphic("WEEK IN REVIEW", "Weekly Football Recap", titles_text[:150], BRAND)
    if publish_with_images(msg, [(card, "weekly.jpg")], source_name=BRAND):
        posted.append(week_key)
        return True
    return False

def main():
    global last_news_post_ts
    print("=== THEGOALPOST bot starting ===")
    check_token_expiry()
    matches = fetch_all_matches(live_only=True)
    print(f"Matches fetched: {len(matches)}")
    match_posted = False

    try:
        if try_live_match(matches):
            print("Live match update posted.")
            match_posted = True
    except Exception as e:
        print("Live match error:", e)

    if not match_posted:
        try:
            if try_post_match(matches):
                print("Post-match summary posted.")
                match_posted = True
                last_news_post_ts = time.time()
        except Exception as e:
            print("Post-match error:", e)

    if not match_posted:
        try:
            if try_pre_match(matches):
                print("Pre-match preview posted.")
                match_posted = True
                last_news_post_ts = time.time()
        except Exception as e:
            print("Pre-match error:", e)

    if not match_posted:
        try:
            if try_real_moment_reel(matches):
                print("Real match moment reel posted.")
        except Exception as e:
            print("Real reel error:", e)

    if not match_posted and can_post(NEWS_MIN_GAP):
        for fn in (try_breaking_news, try_transfer_rumour, try_interview_attitude,
                   try_tactical_analysis, try_player_spotlight, try_team_performance_xg,
                   try_standings, try_player_comparison, try_debate, try_weekly_roundup):
            try:
                if fn():
                    last_news_post_ts = time.time()
                    print(f"✅ News posted by {fn.__name__}")
                    break
            except Exception as e:
                print(f"{fn.__name__} error:", e)

    save_history()
    print("=== Done ===")

if __name__ == "__main__":
    main()
