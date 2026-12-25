"""
social.py - Public social-media text via Mastodon hashtag timelines.

Public posts tagged #elg / #hjort / #raadyr are fetched without login.
Posts rarely carry coordinates, so these rows stay text-only: they appear
in the app's text-report table (flagged unverified), not on the map.
Personal data is minimised: we keep the post link, not the person.
Signature matches the other fetchers for uniformity; centre, radius and
species are unused because posts are filtered by keywords instead.
"""

import json
import os
import re
import urllib.request

import config
import core

# Animal word must appear as a real WORD (not only inside a hashtag) and
# must not be part of another word ("helgen" != "elg"). Norwegian and
# English inflections included.
_ANIMAL_RE = re.compile(
    r"(?<!#)\b(elg|elgen|elger|elgkull|hjort|hjorten|hjorter|"
    r"rådyr|raadyr|moose|deer|fallvilt|påkjørt|påkøyr|jeger)\b",
    re.IGNORECASE)


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    return json.load(urllib.request.urlopen(req, timeout=30))


def _relevant(text):
    """The three relevance gates for one post's text:
      1. an animal word must appear (word-boundary regex above);
      2. a collision/sighting context word must appear too
         (config.SOCIAL_REQUIRE) - bands, shops and games also use animal
         names (e.g. a metal band called Hjort advertising an album);
      3. commercial/music markers must NOT appear (config.SOCIAL_EXCLUDE).
    Applied to live posts AND to cached rows, so filter updates also
    clean the persistence cache over time.
    """
    text = text or ""
    if not _ANIMAL_RE.search(text):
        return False
    low = text.lower()
    if not any(c in low for c in config.SOCIAL_REQUIRE):
        return False
    if any(m in low for m in config.SOCIAL_EXCLUDE):
        return False
    return True


def fetch(centre=None, radius_km=None, days_back=None, species_selected=None):
    """Return standard text rows from Mastodon hashtag timelines."""
    rows = []
    ok = 0
    for tag in config.MASTODON_TAGS:
        try:
            posts = _get(config.MASTODON_API.format(tag=tag))
        except Exception:
            continue          # one tag failing must not kill the others
        ok += 1
        for post in posts:
            text = re.sub(r"<[^>]+>", " ",
                          post.get("content", "")).strip()
            text = re.sub(r"\s+", " ", text)
            text = text.replace("# ", "#")   # rejoin tag from HTML stripping
            text = text[:200]
            if not _relevant(text):
                continue
            # Photo attached to the post (public timeline, shown with credit)
            media = post.get("media_attachments") or []
            img = ""
            media_type = "text"
            for m in media:
                if m.get("type") == "image":
                    img = m.get("preview_url") or m.get("url", "")
                    media_type = "photo"
                    break
            # A few public posts carry their own location tag; those rare
            # posts can be mapped (still flagged unverified).
            loc = post.get("location") or {}
            lat = loc.get("latitude")
            lon = loc.get("longitude")
            precision = ("exact (self-reported)" if lat is not None
                         else "none (text only)")
            rows.append(core.make_row(
                lat=lat, lon=lon,
                timestamp=(post.get("created_at") or "")[:10] or None,
                species="", source=f"Mastodon #{tag}", media_type=media_type,
                media_url=img or post.get("url", ""), text_excerpt=text,
                quality="unverified", precision=precision,
                licence="public post (linked)",
                detail_url=post.get("url", "")))
    # --- Persistence cache (demo reliability) ---------------------------
    # Hashtag timelines only show the latest ~40 posts, so older relevant
    # posts rotate out between refreshes. We keep every post we have ever
    # seen in a local cache file and merge it in, re-applying the current
    # relevance gates so the cache is cleaned as the filters improve. The
    # app's own filters (time window, species) still apply on top.
    cache_path = os.path.join(os.path.dirname(__file__), "..",
                              "cache_social.json")
    try:
        cached = json.load(open(cache_path)) if os.path.exists(cache_path) else []
        cached = [r for r in cached
                  if _relevant(r.get("text_excerpt", ""))
                  and r.get("detail_url")]
        seen = {r["detail_url"] for r in cached}
        for r in rows:
            if r["detail_url"] and r["detail_url"] not in seen:
                cached.append(r)
        json.dump(cached, open(cache_path, "w"))
        rows = cached
    except Exception:
        pass  # cache problems must never break the live fetch
    # Honest failure: if every tag failed AND there is no cached history,
    # raise so the app can say so - an empty layer must never look like
    # "no posts exist".
    if ok == 0 and not rows:
        raise RuntimeError("Mastodon is unreachable right now")
    return rows