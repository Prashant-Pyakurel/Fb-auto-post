import os
import requests

PAGE_ID = os.environ["FB_PAGE_ID"]
TOKEN = os.environ["FB_PAGE_ACCESS_TOKEN"]

message = "Test post from The Goal Post automation! ⚽"

url = f"https://graph.facebook.com/v21.0/{PAGE_ID}/feed"
res = requests.post(url, data={"message": message, "access_token": TOKEN})

print("Status:", res.status_code)
print("Response:", res.text)
