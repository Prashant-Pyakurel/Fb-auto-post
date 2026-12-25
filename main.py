import os
import io
import json
import requests
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont

PAGE_ID = os.environ["FB_PAGE_ID"]
TOKEN = os.environ["FB_PAGE_ACCESS_TOKEN"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]
FOOTBALL_API_KEY = os.environ["FOOTBALL_DATA_API_KEY"]

LEAGUE_CODES = ["PL", "PD", "BL1", "SA", "FL1"]
HISTORY_FILE = "history.json"

# 1. Load already-posted match states
if os.path.exists(HISTORY_FILE):
    with open(HISTORY_FILE, "r") as f:
        posted = json.load(f)
else:
    posted = []

# 2. Fetch matches for Top 5 leagues
url = "https://api.football-data.org/v4/matches"
headers = {"X-Auth-Token": FOOTBALL_API_KEY}
params = {"competitions": ",".join(LEAGUE_CODES)}

res = requests.get(url, headers=headers, params=params, timeout=30)
res.raise_for_status()
matches = res.json().get("matches", [])

if not matches:
    print("No matches available today.")
    raise SystemExit(0)

# 3. Prioritize live > upcoming today > finished
def priority(m):
    s = m.get("status", "")
    if s in ("LIVE", "IN_PLAY", "PAUSED"):
        return 3
    if s in ("SCHEDULED", "TIMED"):
        return 2
    if s == "FINISHED":
        return 1
    return 0

matches.sort(key=priority, reverse=True)

chosen = None
key = None
for m in matches:
    ft = m.get("score", {}).get("fullTime", {})
    state_key = f"{m['id']}_{m['status']}_{ft.get('home')}_{ft.get('away')}"
    if state_key not in posted:
        chosen = m
        key = state_key
        break

if not chosen:
    print("No new match updates to post.")
    raise SystemExit(0)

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
print(f"Selected: {home} {score_line} {away} ({competition}) [{status}]")

# 4. Ask Gemini to write the Facebook caption
prompt = f"""
Write a short, exciting Facebook post for football fans.
League: {competition}
Match: {home} vs {away}
Status: {status}
Score: {score_line}
Kickoff (UTC): {utc_date}
Include 2-3 emojis and 2 hashtags. Keep under 220 characters.
Return ONLY the post text.
"""

gemini_url = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"gemini-2.0-flash:generateContent?key={GEMINI_KEY}"
)
ai_res = requests.post(
    gemini_url,
    json={"contents": [{"parts": [{"text": prompt}]}]},
    timeout=30,
)
ai_res.raise_for_status()
message = ai_res.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
print("AI message:", message)

# 5. Generate a clean match graphic with Pillow
W, H = 1200, 630
img = Image.new("RGB", (W, H), (15, 32, 39))
draw = ImageDraw.Draw(img)

try:
    font_big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 64)
    font_med = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44)
    font_small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 32)
except Exception:
    font_big = font_med = font_small = ImageFont.load_default()

draw.text((W/2, 70), competition.upper(), fill=(180, 220, 200), font=font_small, anchor="mm")
draw.text((W/2, 315), score_line, fill=(255, 255, 255), font=font_big, anchor="mm")
draw.text((300, 430), home[:18], fill=(255, 255, 255), font=font_med, anchor="mm")
draw.text((900, 430), away[:18], fill=(255, 255, 255), font=font_med, anchor="mm")
draw.text((W/2, 540), status, fill=(150, 200, 180), font=font_small, anchor="mm")

def paste_crest(crest_url, pos, size=170):
    if not crest_url:
        return
    try:
        r = requests.get(crest_url, timeout=15)
        r.raise_for_status()
        crest = Image.open(io.BytesIO(r.content)).convert("RGBA")
        crest.thumbnail((size, size))
        img.paste(crest, pos, crest)
    except Exception as e:
        print("Crest load failed:", e)

paste_crest(home_crest, (150, 160))
paste_crest(away_crest, (W - 150 - 170, 160))

img.save("match_post.png")
print("Generated match_post.png")

# 6. Upload image to Facebook (unpublished)
with open("match_post.png", "rb") as f:
    photo_res = requests.post(
        f"https://graph.facebook.com/v21.0/{PAGE_ID}/photos",
        data={"published": "false", "access_token": TOKEN},
        files={"source": ("match_post.png", f, "image/png")},
        timeout=60,
    )

print("Photo upload:", photo_res.status_code, photo_res.text)
photo_id = None
if photo_res.status_code == 200:
    photo_id = photo_res.json().get("id")

# 7. Publish post with image attached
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

# 8. Save to history so it doesn't repeat
if fb_res.status_code == 200:
    posted.append(key)
    posted = posted[-100:]
    with open(HISTORY_FILE, "w") as f:
        json.dump(posted, f, indent=2)
    print("Saved history.")
