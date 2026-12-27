import json
import os

local_path = "/tmp/local_history.json"
remote_path = "history.json"


def load(path):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


local = load(local_path)
remote = load(remote_path)

if isinstance(local, list):
    local = {"posted": local}
if isinstance(remote, list):
    remote = {"posted": remote}
if not isinstance(local, dict):
    local = {}
if not isinstance(remote, dict):
    remote = {}


def union(a, b):
    seen = set()
    out = []
    for x in list(a) + list(b):
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


merged = {
    "posted": union(local.get("posted", []), remote.get("posted", [])),
    "last_index": local.get("last_index", remote.get("last_index", 0)),
    "recent_captions": union(local.get("recent_captions", []), remote.get("recent_captions", [])),
    "recent_meta": [],
    "last_news_ts": max(local.get("last_news_ts", 0) or 0, remote.get("last_news_ts", 0) or 0),
    "last_post_ts": max(local.get("last_post_ts", 0) or 0, remote.get("last_post_ts", 0) or 0),
    "standings_snapshot": local.get("standings_snapshot") or remote.get("standings_snapshot") or {},
    "last_token_check": max(local.get("last_token_check") or "", remote.get("last_token_check") or ""),
}

seen_titles = set()
for m in list(local.get("recent_meta", [])) + list(remote.get("recent_meta", [])):
    t = m.get("title", "")
    if t and t not in seen_titles:
        seen_titles.add(t)
        merged["recent_meta"].append(m)

with open("history.json", "w", encoding="utf-8") as f:
    json.dump(merged, f, indent=2, ensure_ascii=False)

print("Merged history.json entries:", len(merged["posted"]))
