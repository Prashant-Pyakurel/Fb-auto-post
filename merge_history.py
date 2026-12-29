import json
import os
import re
import sys

local_path = "/tmp/local_history.json"
remote_path = "history.json"
backup_path = "/tmp/history.json.bak"

POSTED_CAP = 500
CAPTION_CAP = 200
META_CAP = 300

# Strips trailing " - BBC Sport", " - Goal.com", " - Yahoo Sports", etc.
# from RSS-derived titles so near-duplicates collapse.
_SOURCE_SUFFIX_RE = re.compile(
    r"\s*[-|–—]\s*(?:BBC(?:\s+Sport|\s+Football)?|Goal\.com|Yahoo\s+Sports|"
    r"Canes\s+Warning|These\s+Football\s+Times|The\s+Guardian|Sky\s+Sports|"
    r"ESPN|Reuters|The\s+Athletic|talkSPORT|90min|Mirror|Daily\s+Mail|"
    r"The\s+Sun|Metro|CBS\s+Sports|Football\s+Italia)\s*$",
    flags=re.IGNORECASE,
)


def load(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"WARN: failed to parse {path}: {e}", file=sys.stderr)
        return {}
    if isinstance(data, list):
        return {"posted": data}
    if isinstance(data, dict):
        return data
    return {}


def _key(x):
    """Hashable key for union; preserves str/int/float/bool distinctions."""
    if isinstance(x, (str, int, float, bool)) or x is None:
        return (type(x).__name__, x)
    try:
        return ("json", json.dumps(x, sort_keys=True, ensure_ascii=False))
    except Exception:
        return ("repr", repr(x))


def union(a, b):
    """Order-preserving dedup, local first then remote."""
    seen = set()
    out = []
    for x in list(a) + list(b):
        k = _key(x)
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out


def normalize_title(t):
    if not t:
        return ""
    t = _SOURCE_SUFFIX_RE.sub("", t)
    t = t.lower()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def dedup_meta(entries):
    """
    Deduplicate recent_meta by normalized title (strips source suffixes,
    lowercases, drops punctuation). For ties on title, keep the newer ts,
    then the longer title.

    NOTE: this deliberately does NOT do entity-overlap dedup. Articles with
    different titles about the same transfer saga (e.g. the Amad Diallo
    cluster) are genuinely distinct items — the caller's downstream logic
    can decide whether to skip based on shared entities. Entity-fingerprint
    dedup is tempting but over-merges gossip columns and generic
    "Manchester United" roundups; add it here later only with an alias map
    and a high overlap threshold.
    """
    by_title = {}
    for m in entries:
        if not isinstance(m, dict):
            continue
        nt = normalize_title(m.get("title", ""))
        if not nt:
            # No usable title -> keep as-is (dedup via full-object repr).
            key = ("__raw__", json.dumps(m, sort_keys=True, ensure_ascii=False))
        else:
            key = ("__title__", nt)

        prev = by_title.get(key)
        if prev is None:
            by_title[key] = m
            continue

        # Prefer newer; tiebreak on longer original title.
        if (m.get("ts") or 0) > (prev.get("ts") or 0):
            by_title[key] = m
        elif (m.get("ts") or 0) == (prev.get("ts") or 0) and \
                len(m.get("title", "")) > len(prev.get("title", "")):
            by_title[key] = m

    kept = list(by_title.values())
    # Ascending by ts so callers that slice [-CAP:] keep the newest.
    kept.sort(key=lambda x: (x.get("ts") or 0))
    return kept


local = load(local_path)
remote = load(remote_path)

merged_posted = union(local.get("posted") or [], remote.get("posted") or [])
merged_posted = merged_posted[-POSTED_CAP:]

merged_captions = union(
    local.get("recent_captions") or [],
    remote.get("recent_captions") or [],
)
merged_captions = merged_captions[-CAPTION_CAP:]

merged_meta = dedup_meta(
    list(local.get("recent_meta") or []) + list(remote.get("recent_meta") or [])
)
merged_meta = merged_meta[-META_CAP:]

merged = {
    "posted": merged_posted,
    "last_index": max(
        int(local.get("last_index") or 0),
        int(remote.get("last_index") or 0),
    ),
    "recent_captions": merged_captions,
    "recent_meta": merged_meta,
    "last_news_ts": max(
        float(local.get("last_news_ts") or 0),
        float(remote.get("last_news_ts") or 0),
    ),
    "last_post_ts": max(
        float(local.get("last_post_ts") or 0),
        float(remote.get("last_post_ts") or 0),
    ),
    "standings_snapshot": {
        **(remote.get("standings_snapshot") or {}),
        **(local.get("standings_snapshot") or {}),
    },
    # ISO date strings; lexical max == chronological max iff format stays
    # 'YYYY-MM-DD'. If the format ever changes, parse before comparing.
    "last_token_check": max(
        str(local.get("last_token_check") or ""),
        str(remote.get("last_token_check") or ""),
    ),
}

# Backup the existing file before overwriting (best-effort).
if os.path.exists(remote_path):
    try:
        with open(remote_path, "rb") as src, open(backup_path, "wb") as dst:
            dst.write(src.read())
    except Exception as e:
        print(f"WARN: backup to {backup_path} failed: {e}", file=sys.stderr)

# Atomic write: temp file + fsync + os.replace.
tmp_path = remote_path + ".tmp"
with open(tmp_path, "w", encoding="utf-8") as f:
    json.dump(merged, f, indent=2, ensure_ascii=False)
    f.flush()
    os.fsync(f.fileno())
os.replace(tmp_path, remote_path)

print(
    f"Merged history.json — posted={len(merged['posted'])}, "
    f"captions={len(merged['recent_captions'])}, "
    f"meta={len(merged['recent_meta'])}"
)
