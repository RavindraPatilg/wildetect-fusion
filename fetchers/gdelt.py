"""
gdelt.py - News search via the GDELT DOC 2.0 API (free, no key).

Martin's input: the NRK feeds only give ~20 latest items. GDELT searches
the global news archive by keyword, so sliding the look-back back in time
actually reveals more news. Returns the same common-table rows as every
other fetcher (text-only, geocoding left to the app's existing logic).
"""

import hashlib
import json
import os
import urllib.parse
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import config
import core
from fetchers import news   # og_image: shared news-photo helper

GDELT_DOC = "https://api.gdeltproject.org/api/v2/doc/doc"
# Disk cache per query (same reliability pattern as the Mastodon
# persistence cache): survives app restarts, so frequent refreshing can
# never hammer GDELT back into throttling us. Keyed by query hash because
# the area search and the national fallback are different queries.


def _cache_file(query):
    key = hashlib.sha1(query.encode("utf-8")).hexdigest()[:10]
    return os.path.join(os.path.dirname(__file__), "..",
                        f"cache_gdelt_{key}.json")


def _load_disk(query, max_age=None):
    """Return the cached JSON response for this query, or None."""
    path = _cache_file(query)
    try:
        if os.path.exists(path):
            age = time.time() - os.path.getmtime(path)
            if max_age is None or age < max_age:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
    except Exception:
        pass
    return None


def _save_disk(query, data):
    try:
        with open(_cache_file(query), "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass  # cache problems must never break the live fetch


# Cool-down memory: when GDELT throttles us, record the time and STOP
# touching the API completely for a while. Retrying against an active
# throttle only extends the block, so during a cool-down the app answers
# from disk cache alone and tries again once, after the pause.
BACKOFF_FILE = os.path.join(os.path.dirname(__file__), "..",
                            "cache_gdelt_backoff.json")
BACKOFF_SEC = 10 * 60


def _backoff_remaining():
    """Seconds left in the cool-down (0 when none)."""
    try:
        with open(BACKOFF_FILE) as f:
            return max(0, int(json.load(f).get("until", 0) - time.time()))
    except Exception:
        return 0


def _set_backoff():
    try:
        with open(BACKOFF_FILE, "w") as f:
            json.dump({"until": time.time() + BACKOFF_SEC}, f)
    except Exception:
        pass


def _live(query, start_dt, end_dt):
    """One live DOC 2.0 artlist call with one backoff retry. Raises on
    total failure so the app's cache never stores a throttled result."""
    for attempt in range(2):
        try:
            params = urllib.parse.urlencode({
                "query": query, "mode": "artlist", "maxrecords": "75",
                "format": "json",
                "startdatetime": start_dt, "enddatetime": end_dt,
            })
            req = urllib.request.Request(
                f"{GDELT_DOC}?{params}",
                headers={"User-Agent": config.USER_AGENT})
            return json.load(urllib.request.urlopen(req, timeout=15))
        except Exception:
            if attempt == 1:
                raise
            time.sleep(6 * (attempt + 1))


def fetch(centre=None, radius_km=None, days_back=90, species_selected=None,
          places=None):
    """
    Search news mentioning the selected species within the look-back window.
    species_selected: list of Norwegian names; we map them to search terms.
    places: place words for the study area. GDELT cannot filter by radius,
    so we search species AND area first (e.g. "Oppdal OR Trøndelag"); if
    that yields nothing we fall back to the nationwide search, so the
    layer never goes silent.
    """
    # GDELT DOC 2.0 only searches a rolling ~90-day window; wider look-backs
    # come back empty, so clamp (the app slider stops at 365 and custom
    # periods at 1825 - Google News covers that depth instead).
    days_back = min(days_back or 90, 90)
    words = set()
    for sp in (species_selected or []):
        low = sp.lower()
        if low.startswith("elg"):
            words.update(["elg", "moose"])
        elif low.startswith("hjort"):
            words.update(["hjort", "deer"])
        elif low.startswith("rådyr"):
            words.update(["rådyr"])
    if not words:
        words.update(["elg", "hjort", "rådyr"])

    now = datetime.now(timezone.utc)
    start_dt = (now - timedelta(days=days_back)).strftime("%Y%m%d000000")
    end_dt = now.strftime("%Y%m%d235959")
    base = "(" + " OR ".join(sorted(words)) + ")"
    # Query 1 (area-first): species restricted to the study area's place
    # names. Query 2 (fallback): nationwide. urlencode builds each URL
    # cleanly (it also encodes ':').
    queries = []
    if places:
        queries.append(f"{base} ({' OR '.join(places)}) sourcelang:norwegian")
    queries.append(f"{base} sourcelang:norwegian")

    ttl = config.CACHE_TTL.get("gdelt", 3600)
    data, area_match, last_error = None, False, None
    for i, query in enumerate(queries):
        # 1) A fresh disk cache answers WITHOUT contacting GDELT at all.
        #    Unlike st.cache_data it survives app restarts, so the API is
        #    asked at most once per hour per query. Only a cache with
        #    actual articles counts; an empty one must not block the
        #    national fallback.
        cached = _load_disk(query, max_age=ttl)
        if cached is not None and cached.get("articles"):
            data, area_match = cached, (i == 0 and bool(places))
            break
        # 2) Live fetch - but never during a cool-down: against an active
        #    throttle, every extra request extends the block, so the app
        #    waits it out using the disk cache instead.
        if _backoff_remaining() > 0:
            stale = _load_disk(query)
            if stale is not None and stale.get("articles"):
                data, area_match = stale, (i == 0 and bool(places))
                break
        else:
            # GDELT sometimes answers a throttle with HTTP 200 + plain
            # text; that fails json.load and takes the same retry path.
            # An area-query failure must NOT kill the national fallback,
            # so failures are swallowed here and only re-raised when every
            # query has failed.
            try:
                fresh = _live(query, start_dt, end_dt)
                _save_disk(query, fresh)
                if fresh.get("articles"):
                    data, area_match = fresh, (i == 0 and bool(places))
                    break
                data = data or fresh   # valid but empty; keep as last resort
            except Exception as exc:
                last_error = exc
                _set_backoff()
                # 3) Stale-but-real beats empty: reuse the last good search
                #    so the layer never blanks out mid-demo.
                stale = _load_disk(query)
                if stale is not None and stale.get("articles"):
                    data, area_match = stale, (i == 0 and bool(places))
                    break
        if i < len(queries) - 1:
            time.sleep(6)   # GDELT courtesy limit: ~1 request per 5 s
    if data is None:
        mins = max(1, round(_backoff_remaining() / 60) + 1)
        raise RuntimeError(
            f"GDELT is throttling this connection; the app stopped asking "
            f"and retries automatically in about {mins} min") from last_error

    rows = []   # defined before parsing so failure paths return safely
    for art in data.get("articles", []):
        title = art.get("title", "")
        # The first species word found in the title becomes the row's
        # species label (shared map in core.py, used by gnrss.py too).
        species = next((no for w, no in core.SPECIES_WORDS
                        if w in title.lower()), "")
        if not species:
            continue
        date = str(art.get("seendate", ""))[:8]
        ts = datetime.strptime(date, "%Y%m%d").strftime("%Y-%m-%d") if len(date) == 8 else None
        rows.append(core.make_row(
            lat=None, lon=None, timestamp=ts, species=species,
            source=f"GDELT news ({art.get('domain','')})",
            media_type="text", media_url="",
            detail_url=art.get("url", ""),
            text_excerpt=title[:200], quality="unverified",
            precision=("area keyword match (place in query, not geocoded)"
                       if area_match else
                       "estimated (place name in text, not geocoded)"),
            licence="linked (copyright publisher)"))
    # Martin's ask: show the photo each article carries. GDELT exposes no
    # image field, so read the article page's og:image (first 5 rows,
    # hotlinked with credit; never stored - copyright stays with the
    # publisher).
    for r in rows[:5]:
        if r["detail_url"]:
            r["media_url"] = news.og_image(r["detail_url"])
    return rows
