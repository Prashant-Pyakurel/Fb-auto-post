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

# Optional free upgrades - code works without them
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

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
    "CL": ["#UCL"],
    "EL": ["#UEL"],
    "PL": ["#PremierLeague"],
    "PD": ["#LaLiga"],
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

HISTORY_FILE = "history.json"

COACH_OVERRIDES = {"manchester city": "Enzo Maresca"}

GLOBAL_HASHTAGS = ["#Football", "#TheGoalPost"]

RUMOR_KW = re.compile(
    r"\b(rumou?r|linked|eyeing|interest|could|may|might|target|set to|expected to|reportedly|tracking|monitoring)\b",
    re.I,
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

DEFAULT_STATE = {
    "posted": [],
    "last_index": 0,
    "recent_captions": [],
    "recent_meta": [],
    "last_news_ts": 0,
    "last_post_ts": 0,
    "standings_snapshot": {},
    "last_token_check": "",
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

_fb_recent_cache = None
_rss_cache = None
_standings_cache = {}
_coach_cache = {}


def save_history():
    global posted, last_index, recent_captions, recent_meta, last_news_ts, last_post_ts, standings_snapshot, last_token_check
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
        json.dump({
            "posted": posted,
            "last_index": last_index,
            "recent_captions": recent_captions,
            "recent_meta": recent_meta,
            "last_news_ts": last_news_ts,
            "last_post_ts": last_post_ts,
            "standings_snapshot": standings_snapshot,
            "last_token_check": last_token_check,
        }, f, indent=2, ensure_ascii=False)
    print(f"Saved history.json (posted={len(posted)})")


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


def ensure_hashtags(message, extra_tags=None, min_tags=3, max_tags=5):
    extra_tags = extra_tags or []
    existing = re.findall(r"#[A-Za-z0-9_]+", message)

    # Strip all existing hashtags so we can strictly enforce max 5
    clean = re.sub(r"#[A-Za-z0-9_]+", " ", message)
    clean = re.sub(r"[ \t]+\n", "\n", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean)
    clean = re.sub(r" {2,}", " ", clean).strip()

    seen = set()
    ordered = []

    # Priority: league/topic tags -> AI tags -> brand/global tags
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

    # Ensure at least 3 important tags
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
            params={"input_token": TOKEN, "access_token": TOKEN},
            timeout=20,
        )
        if r.status_code == 200:
            data = r.json().get("data", {})
            exp = data.get("expires_at", 0)
            if exp and exp > 0:
                days_left = (exp - int(time.time())) / 86400
                print(f"Page token expires in {int(days_left)} days")
                if days_left < 14:
                    telegram_notify(f"⚠️ <b>FB Page token expires in {int(days_left)} days</b>\nRegenerate and update FB_PAGE_ACCESS_TOKEN secret.")
    except Exception as e:
        print("Token check failed:", e)
    last_token_check = today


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
        r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_KEY}", timeout=20)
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
                return _models_cache
    except Exception as e:
        print("Model list fetch failed:", e)
    _models_cache = fallback
    return _models_cache


def ask_groq(prompt, temperature=0.75, max_tokens=1024):
    if not GROQ_API_KEY:
        return None
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature,
                "max_tokens": max_tokens,
            },
            timeout=45,
        )
        print("Groq status:", r.status_code)
        if r.status_code == 200:
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print("Groq failed:", e)
    return None


def ask_gemini(prompt, temperature=0.75, max_tokens=1024, fallback_template=None):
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

    groq_result = ask_groq(prompt, temperature, max_tokens)
    if groq_result:
        print("Used Groq fallback")
        return groq_result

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
    if not message or len(normalize_text(message)) < 20:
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
            files={"source": (filename, f, mime)},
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
        r = requests.get(url, headers=headers, timeout=30)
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
            bg = Image.new("RGB", rgba.size, (15, 23, 42))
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


def post_first_comment(post_id, comment_text):
    if not post_id or not comment_text:
        return False
    try:
        r = requests.post(
            f"https://graph.facebook.com/v21.0/{post_id}/comments",
            data={"message": comment_text, "access_token": TOKEN},
            timeout=20,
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
    res = requests.post(
        f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed",
        data=payload,
        timeout=30,
    )
    print("Publish status:", res.status_code)
    print("Publish response:", res.text[:300])
    if res.status_code == 200:
        try:
            post_id = res.json().get("id")
        except Exception:
            post_id = None
        recent_captions.append(message)
        last_post_ts = time.time()
        _fb_recent_cache = None
        return post_id
    return None


def publish_post(message, photo_ids=None):
    return publish_post_and_get_id(message, photo_ids) is not None


def publish_with_images(message, images, source_name=None, first_comment=None, enable_rumor_disclaimer=True):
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
        message = message.rstrip() + f"\n\n📸 Source: {source_name}"

    post_id = publish_post_and_get_id(message, photo_ids if photo_ids else None)
    if post_id:
        if first_comment:
            post_first_comment(post_id, first_comment)
        telegram_notify(f"✅ <b>Posted</b>\n{message[:250]}")
        return True
    return False


# ---------- REAL PHOTO SOURCES (HD) ----------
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


def fetch_wikimedia_photos(query, limit=2):
    results = []
    if not query:
        return results
    try:
        api = "https://commons.wikimedia.org/w/api.php"
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"{query} football",
            "gsrnamespace": 6,
            "gsrlimit": limit + 4,
            "prop": "imageinfo",
            "iiprop": "url|size|extmetadata",
            "iiurlwidth": 1920,
            "format": "json",
        }
        r = requests.get(api, params=params, headers={"User-Agent": "GoalPostBot/1.0"}, timeout=25)
        if r.status_code != 200:
            return results
        pages = (r.json().get("query") or {}).get("pages") or {}
        for p in pages.values():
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
        print("Wikimedia fetch failed:", e)
    return results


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
    wm = fetch_wikimedia_photos(player_name, limit=1)
    return wm[0] if wm else None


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
                        urls.append(sportsdb_hd(u))
    except Exception as e:
        print("TheSportsDB team fetch failed:", e)
    images = []
    for u in urls[:3]:
        raw = download_image_bytes(u)
        hd = photo_to_jpeg_bytes(raw)
        if hd:
            images.append(hd)
    if len(images) < 2:
        images.extend(fetch_wikimedia_photos(f"{team_name} stadium", limit=2))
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


# ---------- COACH / MANAGER VERIFICATION ----------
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
    try:
        items = get_cached_rss()
        team_tokens = token_set(team_name)
        kw = re.compile(r"(appoint|new coach|new manager|head coach|manager|boss)", re.I)
        for c in sorted(items, key=lambda x: x.get("pub_ts", 0), reverse=True)[:80]:
            text = c["title"] + " " + c["desc"]
            if not (team_tokens & token_set(text)):
                continue
            if kw.search(text):
                m = re.search(r"(?:coach|manager|boss)\s+([A-Z][a-zA-Z'\-]+(?:\s+[A-Z][a-zA-Z'\-]+)*)", c["title"], re.I)
                if m:
                    name = m.group(1).strip()
                    if name and len(name) < 40:
                        _coach_cache[norm_team] = name
                        return name
    except Exception as e:
        print("Coach RSS lookup failed:", e)
    _coach_cache[norm_team] = ""
    return ""


def find_manager_news_snippet(team_names):
    items = get_cached_rss()
    team_tokens = set()
    for t in team_names:
        team_tokens |= token_set(t)
    if not team_tokens:
        return ""
    kw = re.compile(r"(appoint|manager|coach|boss|press conference|team news|injur|doubt|preview|ahead of|lineup|squad|interview|confident|warning)", re.I)
    for c in sorted(items, key=lambda x: x.get("pub_ts", 0), reverse=True):
        text = c["title"] + " " + c["desc"]
        if not (team_tokens & token_set(text)):
            continue
        if kw.search(text):
            return f"{c['source']}: {c['title']} — {c['desc'][:320]}"
    return ""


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


def make_photo_card(top_label, title, body_lines, bg_bytes=None):
    W, H = 1200, 630
    if bg_bytes:
        try:
            bg = Image.open(io.BytesIO(bg_bytes)).convert("RGB")
            img = ImageOps.fit(bg, (W, H), method=Image.Resampling.LANCZOS)
            overlay = Image.new("RGBA", (W, H), (0, 0, 0, 160))
            img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        except Exception:
            img = Image.new("RGB", (W, H), (18, 24, 38))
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
    draw.text((20, H - 30), "Photos: TheSportsDB / Wikimedia / RSS Source", fill=(170, 180, 190), font=tiny, anchor="lm")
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
    draw.text((70, H - 45), "Photo: RSS / TheSportsDB / Wikimedia", fill=(140, 160, 180), font=tiny, anchor="lm")
    return to_png_bytes(img)


def make_table_graphic(league_name, rows, arrows=None):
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
        team_text = r["team"][:22]
        if arrows:
            arrow = arrows.get(r["team"], "")
            color = {"↑": (120, 230, 130), "↓": (255, 120, 120), "→": (160, 190, 200)}.get(arrow, (160, 190, 200))
            draw.text((150, y), team_text, fill=(255, 255, 255), font=tiny, anchor="lm")
            draw.text((xs[1] + 230, y), arrow, fill=color, font=tiny, anchor="mm")
        else:
            draw.text((150, y), team_text, fill=(255, 255, 255), font=tiny, anchor="lm")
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
    draw.text((60, 510), "Photo: TheSportsDB / Wikimedia", fill=(140, 160, 180), font=tiny, anchor="lm")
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


def make_h2h_graphic(home, away, h2h_list, league_name=""):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (15, 32, 39))
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()
    draw.text((W / 2, 60), f"{league_name.upper() if league_name else 'HEAD TO HEAD'}".strip()[:45], fill=(120, 220, 180), font=small, anchor="mm")
    draw.text((W / 2, 130), f"{home} vs {away}", fill=(255, 255, 255), font=med, anchor="mm")
    draw.text((W / 2, 190), "Recent meetings", fill=(160, 200, 180), font=tiny, anchor="mm")
    y = 250
    if h2h_list:
        for m in h2h_list[:5]:
            line = f"{m['date']}   {m['home']}  {m['home_score']}-{m['away_score']}  {m['away']}"
            draw.text((W / 2, y), line[:74], fill=(230, 235, 245), font=small, anchor="mm")
            y += 62
    else:
        draw.text((W / 2, y), "No previous meetings in current data", fill=(180, 190, 200), font=small, anchor="mm")
    draw.text((20, H - 30), "The Goal Post • Head-to-Head", fill=(170, 180, 190), font=tiny, anchor="lm")
    return to_png_bytes(img)


def make_xg_bar_graphic(league_name, home, away, hx_data, ax_data):
    W, H = 1200, 630
    img = Image.new("RGB", (W, H), (15, 32, 39))
    draw = ImageDraw.Draw(img)
    big, med, small, tiny = load_fonts()
    draw.text((W / 2, 60), f"{league_name.upper()} • xG — LAST 5".strip()[:45], fill=(120, 220, 180), font=small, anchor="mm")
    draw.text((W / 2, 130), f"{home} vs {away}", fill=(255, 255, 255), font=med, anchor="mm")

    hx = hx_data.get("xg_list", []) if hx_data else []
    ax = ax_data.get("xg_list", []) if ax_data else []
    n = max(len(hx), len(ax), 5)
    left = 220
    right = W - 220
    top = 220
    bottom = H - 130
    bar_area = (right - left) / float(max(n, 1))
    max_xg = max(hx + ax + [1]) if (hx or ax) else 1
    hx_color = (120, 220, 180)
    ax_color = (250, 200, 100)

    for i in range(n):
        x_center = left + bar_area * (i + 0.5)
        if i < len(hx):
            hval = hx[i]
            hh = (bottom - top) * (hval / max_xg)
            draw.rectangle([x_center - 40, bottom - hh, x_center - 6, bottom], fill=hx_color)
            draw.text((x_center - 23, bottom - hh - 18), f"{hval}", fill=(255, 255, 255), font=tiny, anchor="mm")
        if i < len(ax):
            aval = ax[i]
            ah = (bottom - top) * (aval / max_xg)
            draw.rectangle([x_center + 6, bottom - ah, x_center + 40, bottom], fill=ax_color)
            draw.text((x_center + 23, bottom - ah - 18), f"{aval}", fill=(255, 255, 255), font=tiny, anchor="mm")
        draw.text((x_center, bottom + 20), f"#{i+1}", fill=(160, 190, 200), font=tiny, anchor="mm")

    draw.rectangle([left, 200, left + 16, 216], fill=hx_color)
    draw.text((left + 24, 208), home[:24], fill=(230, 235, 245), font=tiny, anchor="lm")
    draw.rectangle([left + 300, 200, left + 316, 216], fill=ax_color)
    draw.text((left + 324, 208), away[:24], fill=(230, 235, 245), font=tiny, anchor="lm")

    draw.text((20, H - 30), "The Goal Post • Understat xG (last 5 matches)", fill=(170, 180, 190), font=tiny, anchor="lm")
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
                    "home": m["homeTeam"]["name"],
                    "away": m["awayTeam"]["name"],
                    "home_score": hs,
                    "away_score": as_,
                })
    h2h.sort(key=lambda x: x["date"], reverse=True)
    return h2h[:limit]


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
    results, details = [], []
    gf = ga = 0
    for _, m, h, a in finished[:limit]:
        hs, as_ = get_match_score(m)
        if hs is None or as_ is None:
            continue
        dt = m.get("utcDate", "")[:10]
        if team_lower == h:
            gf += hs; ga += as_
            res = "W" if hs > as_ else "D" if hs == as_ else "L"
            details.append(f"{res} {hs}-{as_} vs {m['awayTeam']['name']} ({dt})")
        else:
            gf += as_; ga += hs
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
            return f"Position {idx + 1} ({row['points']} pts, P{row['playedGames']} W{row['won']} D{row['draw']} L{row['lost']})"
    return ""


def get_team_upcoming_fixtures(matches, team_name, code, limit=3):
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
                "name": title,
                "xg_last5": round(xg, 2),
                "xga_last5": round(xga, 2),
                "form_pts_last5": pts,
                "xg_list": [round(float(x.get("xG", 0)), 2) for x in recent],
                "xga_list": [round(float(x.get("xGA", 0)), 2) for x in recent],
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
                pub_raw = entry.findtext("{http://www.w3.org/2005/Atom}published") or entry.findtext("{http://www.w3.org/2005/Atom}updated") or ""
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
        if not (team_tokens & token_set(text)):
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


def news_style_prompt(kind, source, title, desc, extra_context="", league_code=None):
    extra_tags = LEAGUE_TAGS.get(league_code, []) if league_code else []
    tag_hint = ", ".join(extra_tags[:2] + ["#Football", "#TheGoalPost"])
    avoid = "; ".join(m.get("title", "") for m in recent_meta[-6:])
    return f"""You are a senior football news editor writing a viral Facebook post for "The Goal Post".

TYPE: {kind}
SOURCE: {source}
HEADLINE: {title}
DETAILS: {desc}
EXTRA CONTEXT: {extra_context}
RECENT POSTED TOPICS (do not repeat): {avoid}

Write a LONG, proper news-style Facebook caption in English (120-200 words).
Structure:
1. Bold hook headline with 1-2 emojis.
2. 2-3 short paragraphs: what happened, club/league context, tactical/game attitude/impact, what it means for fans/table/next fixtures.
3. Engaging question for comments ("What do you think? 👇").
4. End with 3-5 important, relevant hashtags ONLY ({tag_hint}).

STRICT RULES:
- Rewrite in your own words. Never copy source sentences verbatim.
- Only use facts from headline/details/context.
- Do NOT invent quotes, fees, injuries, lineups, or stats.
- Use ONLY the coach/manager names provided in EXTRA CONTEXT. If no verified coach name is provided for a team, write "the manager" or "the coach" without naming anyone.
- NEVER use historical memory to name a coach (for example: do NOT say Pep Guardiola is Manchester City coach unless explicitly stated in EXTRA CONTEXT).
- Output ONLY the post caption."""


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

    if entity_queries:
        for q in entity_queries[:2]:
            wm = fetch_wikimedia_photos(q, limit=1)
            if wm:
                images.append((wm[0], "wikimedia_photo.jpg"))
                credits.append("Wikimedia Commons")

    if not images:
        card = make_news_card(chosen["source"], chosen["title"], wrap_text(chosen["desc"], 56, 3), bg_bytes=raw_article, label="FOOTBALL NEWS")
        images.append((card, "news_card.png"))
        credits.append("The Goal Post")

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
        if not can_post(60):
            return False

        home = m["homeTeam"]["name"]
        away = m["awayTeam"]["name"]
        score_line = f"{hs} - {as_}" if hs is not None and as_ is not None else "LIVE"
        status_label = match_status_label(m["status"])
        comp = m.get("_league_name", "Football")
        code = m.get("_league_code")
        home_coach = get_current_coach(home)
        away_coach = get_current_coach(away)
        coach_text = f"Verified coaches: {home} — {home_coach or 'unknown'}; {away} — {away_coach or 'unknown'}."
        print(f"Live change: {home} {score_line} {away} [{status_label}]")

        fallback = f"🔴 LIVE: {home} {score_line} {away}\n\n{comp} • {status_label}\n\nFollow The Goal Post for live football updates! ⚽"

        prompt = news_style_prompt(
            "LIVE MATCH UPDATE", "Football Data",
            f"LIVE: {home} {score_line} {away} | {comp}",
            f"Live match {home} vs {away}, status {status_label}, score {score_line}.",
            extra_context=coach_text + " Keep it short live update style (80-130 words), 2-3 emojis, 3-5 important hashtags only.",
            league_code=code,
        )
        msg = ask_gemini(prompt, temperature=0.7, max_tokens=600, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []))

        if is_duplicate_caption(msg, strict=False):
            posted.append(state_key)
            return False

        images = []
        credits = ["The Goal Post"]
        images.append((make_match_graphic(comp, home, away, score_line, status_label, m["homeTeam"].get("crest"), m["awayTeam"].get("crest"), "LIVE MATCH UPDATE"), "live_score.png"))
        ev = get_real_match_event_photo(home, away)
        if ev:
            images.append((ev, "live_event.jpg"))
            credits.append("TheSportsDB")
        team_imgs, _ = get_real_team_images(home)
        if team_imgs:
            images.append((team_imgs[0], "live_stadium.jpg"))
            credits.append("TheSportsDB")
        scorers = get_match_scorers(m)
        if scorers:
            sc_img = get_real_player_image_bytes(scorers[-1])
            if sc_img:
                images.append((sc_img, "live_scorer.jpg"))
                credits.append("TheSportsDB / Wikimedia")

        if publish_with_images(msg, images[:4], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
            posted.append(state_key)
            return True
        return False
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
    home_coach = get_current_coach(home)
    away_coach = get_current_coach(away)

    extra = (
        f"Verified coaches: {home} — {home_coach or 'unknown'}; {away} — {away_coach or 'unknown'}. "
        f"{home} form {home_form['form']} (GF {home_form['gf']}, GA {home_form['ga']}); "
        f"{away} form {away_form['form']} (GF {away_form['gf']}, GA {away_form['ga']})."
    )
    if hx or ax:
        extra += f" Last5 xG: {home} {hx['xg_last5'] if hx else 'N/A'}, {away} {ax['xg_last5'] if ax else 'N/A'}."
    if home_standing or away_standing:
        extra += f" Standings: {home} {home_standing or 'N/A'}; {away} {away_standing or 'N/A'}."
    if home_upcoming or away_upcoming:
        extra += f" Upcoming: {home}: {home_upcoming or 'N/A'}; {away}: {away_upcoming or 'N/A'}."

    reaction = find_match_news_snippet([home, away], re.compile(r"(react|says|said|admits|boss|manager|coach|interview|full-time|report|praises|blast)", re.I))
    extra += f" Reaction: {reaction or 'Focus on tactical review and game attitude.'}"

    fallback = f"🏁 FULL TIME: {home} {score_line} {away}\n\n{comp}\n\n{home} form: {home_form['form']} | {away} form: {away_form['form']}\n\nWhat did you think of the match? 👇"

    prompt = news_style_prompt(
        "POST-MATCH SUMMARY, TACTICAL ANALYSIS, STANDINGS & UPCOMING FIXTURES",
        "Football Data / RSS",
        f"FULL TIME: {home} {score_line} {away} | {comp}",
        f"Match finished {home} {score_line} {away}.",
        extra, code,
    )
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1200, fallback_template=fallback)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#PostMatch"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False

    images = []
    credits = ["The Goal Post"]
    images.append((make_match_graphic(comp, home, away, score_line, "FULL TIME", m["homeTeam"].get("crest"), m["awayTeam"].get("crest"), "Post-Match Summary, Standings & Next Fixtures"), "post_score.png"))
    ev = get_real_match_event_photo(home, away)
    if ev:
        images.append((ev, "post_event.jpg"))
        credits.append("TheSportsDB")
    team_imgs, _ = get_real_team_images(home)
    if team_imgs:
        images.append((team_imgs[0], "post_stadium.jpg"))
        credits.append("TheSportsDB")
    scorers = get_match_scorers(m)
    if scorers:
        sc_img = get_real_player_image_bytes(scorers[-1])
        if sc_img:
            images.append((sc_img, "post_scorer.jpg"))
            credits.append("TheSportsDB / Wikimedia")
    h2h = get_h2h_matches(matches, home, away, limit=5)
    if h2h:
        images.append((make_h2h_graphic(home, away, h2h, comp), "post_h2h.png"))
        credits.append("The Goal Post")

    if publish_with_images(msg, images[:4], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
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
    home_coach = get_current_coach(home)
    away_coach = get_current_coach(away)

    extra = (
        f"Kickoff UTC: {kickoff}. "
        f"Verified coaches: {home} — {home_coach or 'unknown'}; {away} — {away_coach or 'unknown'}. "
        f"{home} last5: {'; '.join(home_form['details']) or 'N/A'} (Form {home_form['form']}, GF {home_form['gf']}, GA {home_form['ga']}). "
        f"{away} last5: {'; '.join(away_form['details']) or 'N/A'} (Form {away_form['form']}, GF {away_form['gf']}, GA {away_form['ga']})."
    )
    if hx or ax:
        extra += f" Last5 xG: {home} {hx['xg_last5'] if hx else 'N/A'}, {away} {ax['xg_last5'] if ax else 'N/A'}."

    team_news = find_match_news_snippet(
        [home, away],
        re.compile(r"(press conference|team news|injur|doubt|boss|manager|coach|says|admits|preview|ahead of|lineup|squad|interview|confident|warning)", re.I),
    )
    extra += f" Team news/press conference snippet: {team_news or 'Infer tactical preview from form and xG.'}"

    fallback = f"⚽ PREVIEW: {home} vs {away}\n\n{comp}\nKickoff: {kickoff}\n\n{home} form: {home_form['form']} | {away} form: {away_form['form']}\n\nWho do you think will win? 👇"

    prompt = news_style_prompt(
        "PRE-MATCH ANALYSIS, PREDICTION, TEAM NEWS & LAST 5 MATCH STATUS",
        "Football Data / RSS",
        f"PREVIEW: {home} vs {away} | {comp}",
        f"Upcoming match {home} vs {away} within 2 hours of kickoff.",
        extra + " Include a bold score prediction, favourite, tactical game attitude/pressing style.",
        code,
    )
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1200, fallback_template=fallback)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#MatchPreview"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False

    images = []
    credits = ["The Goal Post"]
    images.append((make_match_graphic(comp, home, away, "VS", "PRE-MATCH ANALYSIS", m["homeTeam"].get("crest"), m["awayTeam"].get("crest"), "Preview, Prediction & Last 5 Form"), "pre_match.png"))
    team_imgs, _ = get_real_team_images(home)
    if team_imgs:
        images.append((team_imgs[0], "pre_stadium.jpg"))
        credits.append("TheSportsDB")
    ev = get_real_match_event_photo(home, away)
    if ev:
        images.append((ev, "pre_event.jpg"))
        credits.append("TheSportsDB")
    h2h = get_h2h_matches(matches, home, away, limit=5)
    if h2h:
        images.append((make_h2h_graphic(home, away, h2h, comp), "pre_h2h.png"))
        credits.append("The Goal Post")

    if publish_with_images(msg, images[:4], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False


def try_breaking_news():
    if not can_post(1800):
        return False
    fresh = filter_fresh_and_clustered(get_cached_rss())
    if not fresh:
        return False
    fresh.sort(key=lambda c: (round(c.get("pub_ts", 0) / 1800), bool(c.get("image")), len(c.get("desc", ""))), reverse=True)
    chosen = fresh[0]
    fallback = f"📰 {chosen['title']}\n\n{chosen['desc'][:280]}"
    prompt = news_style_prompt("BREAKING FOOTBALL NEWS", chosen["source"], chosen["title"], chosen["desc"])
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1100, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ Follow The Goal Post for daily football news!"
    if publish_with_images(msg, images[:4], source_name=credit, first_comment=first_comment):
        mark_story_used(chosen)
        return True
    return False


def try_transfer_rumour():
    if not can_post(1800):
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
    fallback = f"🔄 TRANSFER UPDATE: {chosen['title']}\n\n{chosen['desc'][:260]}"
    prompt = news_style_prompt(
        "TRANSFER NEWS & RUMOUR UPDATE",
        chosen["source"],
        chosen["title"],
        chosen["desc"],
        "Label official vs rumour. Explain club project and style fit.",
    )
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1100, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#TransferNews"])
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ Follow The Goal Post for daily transfer updates!"
    if publish_with_images(msg, images[:4], source_name=credit, first_comment=first_comment, enable_rumor_disclaimer=True):
        mark_story_used(chosen)
        return True
    return False


def try_interview_attitude():
    if not can_post(1800):
        return False
    fresh = filter_fresh_and_clustered(get_cached_rss())
    if not fresh:
        return False
    kw = re.compile(
        r"(interview|says|admits|reveals|boss|coach|manager|mentality|attitude|quotes|confident|warning|insists|demands|praises)",
        re.I,
    )
    matched = [c for c in fresh if kw.search(c["title"] + " " + c["desc"])]
    if not matched:
        return False
    matched.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c["desc"])), reverse=True)
    chosen = matched[0]
    fallback = f"🎙️ {chosen['title']}\n\n{chosen['desc'][:260]}"
    prompt = news_style_prompt(
        "INTERVIEW, COACH & PLAYER GAME ATTITUDE",
        chosen["source"],
        chosen["title"],
        chosen["desc"],
        "Focus on quotes, mentality, pressure, and game attitude. Use only names present in source details.",
    )
    msg = ask_gemini(prompt, temperature=0.75, max_tokens=1100, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ Follow The Goal Post for daily football interviews!"
    if publish_with_images(msg, images[:4], source_name=credit, first_comment=first_comment):
        mark_story_used(chosen)
        return True
    return False


def try_tactical_analysis():
    if not can_post(1800):
        return False
    fresh = filter_fresh_and_clustered(fetch_rss_items(ANALYSIS_FEEDS))
    if not fresh:
        return False
    fresh.sort(key=lambda c: (c.get("pub_ts", 0), bool(c.get("image")), len(c.get("desc", ""))), reverse=True)
    chosen = fresh[0]
    fallback = f"📋 TACTICAL ANALYSIS: {chosen['title']}\n\n{chosen['desc'][:260]}"
    prompt = news_style_prompt(
        "TACTICAL ANALYSIS & FOOTBALL INSIGHT",
        chosen["source"],
        chosen["title"],
        chosen["desc"],
        "Explain formation, pressing, build-up, game attitude.",
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=1100, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#Tactics"])
    if is_duplicate_caption(msg, strict=True):
        mark_story_used(chosen)
        return False
    images, credit = get_article_images(chosen, list(chosen["entities"])[:2])
    first_comment = f"📰 Source: {chosen['source']}\n🔗 {chosen['link']}\n⚽ Follow The Goal Post for daily tactical insights!"
    if publish_with_images(msg, images[:4], source_name=credit, first_comment=first_comment):
        mark_story_used(chosen)
        return True
    return False


def try_player_spotlight():
    if not can_post(1800):
        return False
    headers = {"X-Auth-Token": FOOTBALL_API_KEY}
    code = random.choice(["PL", "PD", "BL1", "SA", "FL1", "CL"])
    try:
        r = requests.get(
            f"https://api.football-data.org/v4/competitions/{code}/scorers?limit=10",
            headers=headers,
            timeout=20,
        )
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
        coach = get_current_coach(team_name)
        fallback = f"🎯 PLAYER SPOTLIGHT: {p_name} ({team_name})\n\n{goals} goals • {assists} assists in {league_name}\n\nWhat do you think of his form? 👇"
        prompt = news_style_prompt(
            "PLAYER PERFORMANCE SPOTLIGHT",
            "Football Data",
            f"{p_name} — {goals} Goals & {assists} Assists | {league_name}",
            f"Top scorer {p_name} for {team_name} with {goals} goals and {assists} assists.",
            f"Club verified coach: {team_name} — {coach or 'unknown'}. Discuss form, style, attitude, importance to team.",
            code,
        )
        msg = ask_gemini(prompt, temperature=0.75, max_tokens=1024, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#TopScorer"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(key)
            return False

        images = []
        credits = ["The Goal Post"]
        real_b = get_real_player_image_bytes(p_name)
        if real_b:
            images.append((real_b, "player_real.jpg"))
            credits.append("TheSportsDB / Wikimedia")
        wm = fetch_wikimedia_photos(p_name, limit=1)
        if wm:
            images.append((wm[0], "player_wiki.jpg"))
            credits.append("Wikimedia Commons")
        photo_img, _ = get_real_player_photo(p_name)
        images.append((make_player_graphic(p_name, team_name, league_name, goals, assists, photo_img), "player_card.png"))
        if publish_with_images(msg, images[:4], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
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
    top, low = teams[0], teams[-1]
    league_name = LEAGUE_NAMES.get(code, code)
    fallback = f"📊 {league_name} xG Insight\n\n🔥 Best recent xG: {top['name']} ({top['xg_last5']})\n📉 Struggling xG: {low['name']} ({low['xg_last5']})\n\nWho will bounce back? 👇"
    prompt = news_style_prompt(
        "TEAM PERFORMANCE & xG INSIGHT",
        "Understat",
        f"{league_name} xG Performance: {top['name']} Flying, {low['name']} Struggling",
        f"Best xG: {top['name']} ({top['xg_last5']}). Struggling: {low['name']} ({low['xg_last5']}).",
        "Explain attacking/defensive attitude.",
        code,
    )
    msg = ask_gemini(prompt, temperature=0.7, max_tokens=1024, fallback_template=fallback)
    msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#xG"])
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False

    images = []
    credits = ["The Goal Post"]
    team_imgs, _ = get_real_team_images(top["name"])
    if team_imgs:
        images.append((team_imgs[0], "xg_team.jpg"))
        credits.append("TheSportsDB")
    bg = team_imgs[0] if team_imgs else None
    images.append((make_photo_card(f"{league_name} • xG PERFORMANCE", "xG Leaders & Strugglers", wrap_text(msg, 55, 4), bg_bytes=bg), "xg_card.png"))
    if publish_with_images(msg, images[:3], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False


def try_standings():
    global standings_snapshot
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
            for i, r in enumerate(rows):
                old_i = old_pos.get(r["team"])
                if old_i is None:
                    arrows[r["team"]] = "→"
                elif i < old_i:
                    arrows[r["team"]] = "↑"
                elif i > old_i:
                    arrows[r["team"]] = "↓"
                else:
                    arrows[r["team"]] = "→"

        table_summary = "; ".join(f"{i+1}. {r['team']} {r['pts']}pts" for i, r in enumerate(rows))
        fallback = f"📊 {league_name} Standings\n\n🥇 {top_team} lead the table\n🥈 {second} chase behind\n\nCan they hold on? 👇"
        prompt = news_style_prompt(
            "LEAGUE TABLE & TITLE RACE UPDATE",
            "Football Data",
            f"{league_name} Standings: {top_team} on Top",
            f"Top 6: {table_summary}",
            f"Leader {top_team}, second {second}.",
            code,
        )
        msg = ask_gemini(prompt, temperature=0.7, max_tokens=1024, fallback_template=fallback)
        msg = ensure_hashtags(msg, LEAGUE_TAGS.get(code, []) + ["#LeagueTable"])
        if is_duplicate_caption(msg, strict=True):
            posted.append(table_key)
            return False

        images = []
        credits = ["The Goal Post"]
        images.append((make_table_graphic(league_name, rows, arrows=arrows if arrows else None), "table.png"))
        team_imgs, _ = get_real_team_images(top_team)
        if team_imgs:
            images.append((team_imgs[0], "table_team.jpg"))
            credits.append("TheSportsDB")
        if publish_with_images(msg, images[:3], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
            posted.append(table_key)
            standings_snapshot[code] = [r["team"] for r in rows]
            return True
    except Exception as e:
        print("Standings failed:", e)
    return False


def try_team_stadium_vibe():
    if not can_post(1800):
        return False
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    key = f"vibe_{today}"
    if key in posted:
        return False
    teams = [
        "Real Madrid", "Barcelona", "Manchester City", "Arsenal",
        "Bayern Munich", "Liverpool", "Inter Milan", "Paris Saint-Germain",
    ]
    team_name = random.choice(teams)
    team_images, team_info = get_real_team_images(team_name)
    stadium = (team_info or {}).get("strStadium") or "home stadium"
    coach = get_current_coach(team_name)
    fallback = f"🏟️ {team_name} at {stadium}\n\nOne of the most electric atmospheres in football! ⚽\n\nWhat is your favourite stadium? 👇"
    prompt = news_style_prompt(
        "STADIUM ATMOSPHERE & TEAM ATTITUDE",
        "The Goal Post",
        f"{team_name} — Stadium Vibe at {stadium}",
        f"Atmosphere and game attitude of {team_name} at {stadium}.",
        f"Verified coach: {coach or 'unknown'}. Capture crowd energy and home advantage.",
    )
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=1024, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False

    images = []
    credits = ["The Goal Post"]
    for i, img_b in enumerate(team_images[:3]):
        images.append((img_b, f"team_real_{i}.jpg"))
        credits.append("TheSportsDB")
    wm = fetch_wikimedia_photos(f"{team_name} fans", limit=1)
    if wm:
        images.append((wm[0], "team_fans.jpg"))
        credits.append("Wikimedia Commons")
    bg = team_images[0] if team_images else (wm[0] if wm else None)
    images.append((make_photo_card(f"{team_name.upper()} • STADIUM VIBE", f"{team_name} Atmosphere", wrap_text(msg, 55, 4), bg_bytes=bg), "team_vibe.png"))
    if publish_with_images(msg, images[:4], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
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
    prompt = (
        "Create a LONG, FUNNY, CRAZY football Facebook caption (120-180 words). "
        "Hook headline, 2-3 funny paragraphs, question to fans, 3-5 relevant hashtags only. Output ONLY caption."
    )
    fallback = (
        "🤯 CRAZY FOOTBALL FACT OF THE DAY!\n\n"
        "Football never stops surprising us — from impossible comebacks to last-second winners. "
        "That is why we love the beautiful game! ⚽🔥\n\n"
        "What is the craziest football moment you have ever seen? 👇"
    )
    msg = ask_gemini(prompt, temperature=0.95, max_tokens=900, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#ViralFootball"])
    if is_duplicate_caption(msg, strict=True):
        return False

    images = []
    credits = ["Wikimedia Commons"]
    wm = fetch_wikimedia_photos("football stadium crowd fans", limit=2)
    for i, b in enumerate(wm):
        images.append((b, f"real_crowd_{i}.jpg"))
    bg = wm[0] if wm else None
    images.append((make_photo_card("CRAZY FOOTBALL", "Viral Football Moment", wrap_text(msg, 55, 4), bg_bytes=bg), "crazy_card.png"))
    if publish_with_images(msg, images[:4], source_name=" / ".join(sorted(set(credits))), enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False


def try_weekly_roundup():
    """Sunday weekly recap generated from history.json."""
    if datetime.now(timezone.utc).weekday() != 6:
        return False
    week_key = f"weekly_{datetime.now(timezone.utc).strftime('%Y-W%W')}"
    if week_key in posted:
        return False
    if not can_post(3600):
        return False

    recent_titles = [m.get("title", "") for m in recent_meta[-15:] if m.get("title")]
    titles_text = "; ".join(recent_titles[-10:]) if recent_titles else "Top European league clashes, transfers, and tactical insights."

    prompt = (
        f"You are a football news editor writing a Sunday WEEK IN REVIEW Facebook post for The Goal Post.\n"
        f"Recent topics posted this week: {titles_text}\n\n"
        f"Write a 130-190 word weekly recap covering top talking points, title race momentum, standout performers, and what to watch next.\n"
        f"Include 2-3 emojis, a comment question, and 3-5 important hashtags (#TheGoalPost #Football #WeeklyRoundup).\n"
        f"Only use the topics provided above; do not invent specific scores or names not in the list. Output ONLY caption."
    )
    fallback = (
        "🗓️ WEEK IN REVIEW — THE GOAL POST\n\n"
        "Another action-packed week of football! From big league battles to transfer buzz, "
        "the title races are heating up across Europe. ⚽🔥\n\n"
        "What was your highlight of the week? 👇"
    )
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=1000, fallback_template=fallback)
    msg = ensure_hashtags(msg, ["#WeeklyRoundup", "#TheGoalPost", "#Football"])

    if is_duplicate_caption(msg, strict=True):
        posted.append(week_key)
        return False

    wm = fetch_wikimedia_photos("football stadium fans match", limit=1)
    bg = wm[0] if wm else None
    card = make_photo_card("THE GOAL POST • WEEK IN REVIEW", "Weekly Football Recap", wrap_text(msg, 55, 4), bg_bytes=bg)
    if publish_with_images(msg, [(card, "weekly_roundup.png")], source_name="The Goal Post / Wikimedia", enable_rumor_disclaimer=False):
        posted.append(week_key)
        return True
    return False


def try_generic_football_update():
    now = datetime.now(timezone.utc)
    slot = now.hour // 6
    key = f"update_{now.strftime('%Y-%m-%d')}_{slot}"
    if key in posted:
        return False
    fallback = (
        "⚽ DAILY FOOTBALL INSIGHT\n\n"
        "Tactics and mentality decide the biggest matches. Pressing high, controlling tempo, and staying calm under pressure are what separate champions from contenders. 🏆\n\n"
        "What tactical trend do you love most right now? 👇"
    )
    prompt = news_style_prompt(
        "DAILY FOOTBALL INSIGHT",
        "The Goal Post",
        "Daily Football Tactical Insight & Game Attitude",
        "Write a daily football news-style insight about tactics, mentality, or title race momentum.",
    )
    msg = ask_gemini(prompt, temperature=0.8, max_tokens=900, fallback_template=fallback)
    msg = ensure_hashtags(msg)
    if is_duplicate_caption(msg, strict=True):
        posted.append(key)
        return False
    wm = fetch_wikimedia_photos("football stadium crowd", limit=1)
    bg = wm[0] if wm else None
    card = make_photo_card("THE GOAL POST • DAILY INSIGHT", "Football Tactical Insight", wrap_text(msg, 55, 4), bg_bytes=bg)
    if publish_with_images(msg, [(card, "daily_insight.png")], source_name="The Goal Post / Wikimedia", enable_rumor_disclaimer=False):
        posted.append(key)
        return True
    return False


def main():
    global last_index
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    print("The Goal Post bot v11.1 - Max 5 important hashtags + HD real photos + Groq/Telegram + match lifecycle")
    print("Event:", event_name)

    check_token_expiry()

    is_dispatch = event_name == "repository_dispatch"
    matches = fetch_all_matches(live_only=is_dispatch)

    # 1. Live match update
    if try_live_match(matches):
        save_history()
        print("Posted: LIVE match update")
        return

    # 2. Post-match summary + standings + upcoming fixtures + H2H
    if try_post_match(matches):
        save_history()
        print("Posted: Post-match summary with standings & fixtures")
        return

    # 3. Pre-match analysis only within 2 hours before kickoff
    if try_pre_match(matches):
        save_history()
        print("Posted: Pre-match analysis (within 2h before kickoff)")
        return

    # 4. Sunday weekly recap
    if try_weekly_roundup():
        save_history()
        print("Posted: Weekly roundup")
        return

    # 5. General content rotation (non-match hours/days)
    GENERAL_GAP = 9000  # ~2.5 hours between general posts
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
