"""
Note: all fetchers share one signature (centre, radius_km, days_back,
species_selected) so app.py calls every source identically. News is
national text, so centre/radius/species are accepted but unused here.
news.py - Norwegian news text (NRK district RSS feeds).

News items matching wildlife keywords become text rows. The place name is
extracted heuristically from the headline (word after the last " i ") and
geocoded with Nominatim; geocoded rows are mapped with precision=estimated.
Items that cannot be geocoded stay text-only (they appear in the report
table, not on the map). All rows carry the unverified flag.
"""

import json
import urllib.request
import urllib.parse
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import config
import core

# NRK feeds embed the article's own photo(s) in a media:group block.
MEDIA_NS = {"media": "http://search.yahoo.com/mrss/"}


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    return urllib.request.urlopen(req, timeout=30)


def _geocode(query):
    """Place name -> (lat, lon) via Nominatim. None when not found."""
    try:
        url = config.NEWS_GEOCODE_API.format(q=urllib.parse.quote(query))
        req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
        data = json.load(urllib.request.urlopen(req, timeout=30))
        if data:
            return float(data[0]["lat"]), float(data[0]["lon"])
    except Exception:
        pass
    return None


def og_image(url, timeout=10):
    """
    Return the article page's own og:image URL, or "" on any failure.
    Feeds and GDELT expose no image field, so this reads the photo the
    article itself carries. The image is HOTLINKED, never stored -
    copyright stays with the publisher (same principle as the licence
    column).
    """
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": config.USER_AGENT})
        html = urllib.request.urlopen(req, timeout=timeout).read(300000)
        html = html.decode("utf-8", "replace")
        # og:image attribute order differs per CMS; accept both orders.
        m = re.search(r'property=["\']og:image["\'][^>]*content=["\']([^"\']+)',
                      html)
        if not m:
            m = re.search(r'content=["\']([^"\']+)["\'][^>]*property=["\']og:image["\']',
                          html)
        return m.group(1) if m else ""
    except Exception:
        return ""


def fetch(centre=None, radius_km=None, days_back=365, species_selected=None):
    """Return standard rows for wildlife-related news near the centre."""
    rows = []
    geocoded = 0
    for feed_url in config.NEWS_FEEDS:
        try:
            root = ET.fromstring(_get(feed_url).read())
        except Exception:
            continue
        for item in root.findall(".//item"):
            title = item.findtext("title") or ""
            link = item.findtext("link") or ""
            pub = item.findtext("pubDate") or ""
            text = f"{title} {item.findtext('description') or ''}".lower()
            if not any(k in text for k in config.NEWS_KEYWORDS):
                continue
            # Second gate with word boundaries: the animal word itself must
            # appear ("helgen" must not count as "elg"), and generic items
            # ("påkjørt" alone matches any accident) are dropped. The
            # matched word also sets the species field, so news rows count
            # in the species cards like every other layer.
            m = re.search(r"\b(elg|elgen|elger|elgkull|hjort|hjorten|hjorter|"
                          r"r\u00e5dyr|raadyr|moose|deer)\b", text,
                          re.IGNORECASE)
            if not m:
                continue
            hit = m.group(0).lower()
            species = ("Elg" if hit in ("elg", "elgen", "elger", "elgkull",
                                        "moose")
                       else "Rådyr" if hit in ("rådyr", "raadyr")
                       else "Hjort")
            ts = None
            try:
                ts = parsedate_to_datetime(pub).strftime("%Y-%m-%d")
            except Exception:
                pass
            # The article's own photo (hotlinked from NRK's CDN, credited
            # via the Open link; we never copy the file). Prefer the 640px
            # variant for a light thumbnail.
            img = ""
            group = item.find("media:group", MEDIA_NS)
            if group is not None:
                for c in group.findall("media:content", MEDIA_NS):
                    if "image" in (c.get("type") or c.get("medium") or ""):
                        img = img or c.get("url", "")
                        if c.get("width") == "640":
                            img = c.get("url", "")
                            break
            # The district name (from the feed URL) stays in the source so
            # the app can group regional items under the study area.
            district = feed_url.split("/")[3]
            row = core.make_row(
                lat=None, lon=None, timestamp=ts, species=species,
                source=f"News (NRK {district})", media_type="text", media_url=img,
                detail_url=link,
                text_excerpt=title, quality="unverified",
                precision="estimated", licence="linked (copyright NRK)")
            # Heuristic place extraction: "... i <place> ..." in the headline.
            if geocoded < config.NEWS_GEOCODE_MAX:
                match = re.search(r" i ([A-ZÆØÅ][\wæøå\-]+)", title)
                if match:
                    coords = _geocode(f"{match.group(1)}, Norway")
                    time.sleep(1.1)      # Nominatim rate limit: max ~1 req/s
                    if coords:
                        row["lat"], row["lon"] = coords
                        geocoded += 1
            rows.append(row)
    # Fallback: feeds do not always expose an image per item; for the few
    # rows that lack one, read the article's own og:image (first 5 rows
    # only, hotlinked never stored).
    for r in rows[:5]:
        if not r["media_url"] and r["detail_url"]:
            r["media_url"] = og_image(r["detail_url"])
    return rows
