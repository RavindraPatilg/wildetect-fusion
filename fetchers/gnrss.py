"""
gnrss.py - Recent Norwegian news via Google News RSS (free, no key).

Third news source beside the NRK district feeds (real-time local) and the
GDELT archive search (rolling 90-day index). Google News RSS has no hard
rate limit and indexes the local papers GDELT often misses, so it makes
the news layer resilient: if one source is quiet or throttled, the others
still fill the tables. Area-first like GDELT: the study stretch's place
names are preferred, with a nationwide fallback.
"""

import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import html as html_module
from email.utils import parsedate_to_datetime

import config
import core
from fetchers import news   # og_image: shared news-photo helper

GNRSS = "https://news.google.com/rss/search"


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout)


def _resolve_redirect(url):
    """Google News links are redirects; decode one hop to the real
    publisher URL so 'Open' lands on the article itself (and og:image
    can be read from the actual newspaper page). ONLY the explicit
    data-n-au target is trusted - generic hrefs on Google's page point
    at Google's own assets, not the article. Best effort: if the target
    cannot be found, the Google link is kept (it still opens in a
    browser)."""
    if "news.google.com" not in url:
        return url
    try:
        html = _get(url, timeout=10).read(200000).decode("utf-8", "replace")
        m = re.search(r'data-n-au="([^"]+)"', html)
        if m:
            real = html_module.unescape(m.group(1))
            if "google" not in real:
                return real
    except Exception:
        pass
    return url   # unresolved: the Google link still opens in a browser


def fetch(centre=None, radius_km=None, days_back=90, species_selected=None,
          places=None):
    """
    Search Google News for the selected species within the look-back window.
    centre/radius_km: study-stretch centre dict and radius; area-matched
    items naming a known place are geocoded and mapped when inside the
    radius, so stretch-relevant news reaches the near table and the map.
    places: study-area place words; the area query runs first and the
    nationwide query only runs when the area query finds nothing.
    """
    # Google News RSS accepts when:Nd windows reaching back many years
    # (verified live: when:10y returns items from 2017), so this layer
    # follows the app's full look-back; GDELT keeps its own clamp.
    days_back = min(days_back or 90, 1825)
    # Same species-word mapping as the other news fetchers.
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

    window = f"when:{days_back}d"
    base = "(" + " OR ".join(sorted(words)) + ")"
    queries = []
    if places:
        queries.append(f"{base} ({' OR '.join(places)}) {window}")
    queries.append(f"{base} {window}")

    rows, seen = [], set()
    for i, q in enumerate(queries):
        params = urllib.parse.urlencode(
            {"q": q, "hl": "no", "gl": "NO", "ceid": "NO:no"})
        try:
            root = ET.fromstring(_get(f"{GNRSS}?{params}").read())
        except Exception:
            continue          # one query failing must not kill the other
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = item.findtext("link") or ""
            if not title or not link or link in seen:
                continue
            # Word-boundary relevance gate, identical to news.py: the
            # animal word must appear as a real word in the headline.
            if not re.search(r"\b(elg|elgen|elger|elgkull|hjort|hjorten|"
                             r"hjorter|rådyr|raadyr|moose|deer)\b",
                             title, re.IGNORECASE):
                continue
            # The gate passes recipe/food hits ("hjort" = venison in a
            # recipe headline); drop those explicitly.
            if "oppskrift" in title.lower():
                continue
            seen.add(link)
            species = next((no for w, no in core.SPECIES_WORDS
                            if w in title.lower()), "")
            ts = None
            try:
                ts = parsedate_to_datetime(
                    item.findtext("pubDate") or "").strftime("%Y-%m-%d")
            except Exception:
                pass
            # Google appends the publisher name as " - Publisher"; the
            # <source> element holds it cleanly.
            outlet = (item.findtext("source") or "").strip() or "Google News"
            rows.append(core.make_row(
                lat=None, lon=None, timestamp=ts, species=species,
                source=f"Google News ({outlet})", media_type="text",
                media_url="", detail_url=link, text_excerpt=title[:200],
                quality="unverified",
                precision=("area keyword match (place in query, not geocoded)"
                           if i == 0 and places else
                           "estimated (place name in text, not geocoded)"),
                licence="linked (copyright publisher)"))
        if rows:
            break
        if i < len(queries) - 1:
            time.sleep(1)     # be polite to the free endpoint

    rows = rows[:75]   # generous cap so area rows survive wide species searches
    # Pin area rows to the map when a known place word appears in the
    # headline and geocodes inside the study radius (Nominatim, capped,
    # 1 req/s). Such rows join the geolocated data on the map and in the
    # "near" table; everything else stays text-only in the national table.
    if centre and radius_km:
        geo_cache, geo_calls = {}, 0
        for r in rows:
            if not r["precision"].startswith("area keyword match"):
                continue
            place = next((p for p in (places or [])
                          if p.lower() in r["text_excerpt"].lower()), None)
            if not place:
                continue
            if place not in geo_cache and geo_calls < config.NEWS_GEOCODE_MAX:
                geo_cache[place] = news._geocode(f"{place}, Norway")
                geo_calls += 1
                time.sleep(1)     # Nominatim politeness
            coords = geo_cache.get(place)
            if coords and core.haversine_km(
                    coords[0], coords[1], centre["lat"], centre["lon"]
            ) <= radius_km:
                r["lat"], r["lon"] = coords
                r["precision"] = "geocoded from place name (estimated)"
    # Photos: if the redirect resolved to the real publisher page, read
    # that page's og:image (first 5 rows, hotlinked, never stored).
    # Unresolved Google links are left as-is and get no photo - we must
    # never show Google's own thumbnail as the publisher's image.
    for r in rows[:5]:
        r["detail_url"] = _resolve_redirect(r["detail_url"])
        if "news.google.com" not in r["detail_url"]:
            r["media_url"] = news.og_image(r["detail_url"])
    return rows