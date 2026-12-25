import os
import requests

PAGE_ID = os.environ["FB_PAGE_ID"]
TOKEN = os.environ["FB_PAGE_ACCESS_TOKEN"]
GEMINI_KEY = os.environ["GEMINI_API_KEY"]

prompt = (
    "Write a short, exciting Facebook post about football/soccer. "
    "Include 2-3 emojis and 2 hashtags. Keep it under 220 characters. "
    "Return ONLY the post text, no quotes or extra explanation."
)

gemini_url = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"gemini-2.0-flash:generateContent?key={GEMINI_KEY}"
)

ai_res = requests.post(
    gemini_url,
    json={"contents": [{"parts": [{"text": prompt}]}]}
)
ai_res.raise_for_status()
message = ai_res.json()["candidates"][0]["content"]["parts"][0]["text"].strip()

print("AI message:", message)

fb_url = f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed"
fb_res = requests.post(fb_url, data={"message": message, "access_token": TOKEN})

print("Status:", fb_res.status_code)
print("Response:", fb_res.text)
