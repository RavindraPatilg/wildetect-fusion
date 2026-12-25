"""
config.py - The single place to edit settings.

Everything that might change (study stretches, species, API addresses,
keywords) lives here, so no other file needs to be touched for adjustments.
"""

# User-Agent: all APIs require a polite identification string.
USER_AGENT = "WILDETECT-prototype research contact: ravindra.patil@hvl.no"

# --- Study stretches -------------------------------------------------------
# Each stretch is just: centre point, radius, note.
# Add or edit a stretch here; the app picks it up automatically.
STUDY_STRETCHES = {
    "E6 Oppdal (EV6 S63D1, official pilot stretch)": {
        "lat": 62.905, "lon": 9.590, "radius_km": 25,
        # Place words used by the GDELT area-first news search (the news
        # text has no coordinates, so area relevance comes from these).
        "news_places": ["Oppdal", "Trøndelag", "Dovrefjell", "Gauldal"],
        # NRK district feeds that cover this stretch (regional news group).
        "nrk_districts": ["trondelag"],
        # Local outlets whose coverage area IS the study area (domain ->
        # place). Their stories count as study-area news even when the
        # headline omits the place name.
        "outlet_places": {"opp.no": "Oppdal"},
        "note": "Variable-sign pilot stretch (m5730-m8230). "
                "Centre approximate, to be confirmed with NPRA.",
    },
    "Vestland - Førde area (placeholder)": {
        "lat": 61.450, "lon": 5.850, "radius_km": 15,
        "news_places": ["Førde", "Vestland", "Sunnfjord", "Sogn"],
        "nrk_districts": ["vestland", "sognogfjordane"],
        "outlet_places": {"firda.no": "Førde", "firdaposten.no": "Førde"},
        "note": "Placeholder candidate until partners confirm the study stretch.",
    },
}
DEFAULT_STRETCH = "E6 Oppdal (EV6 S63D1, official pilot stretch)"

# --- Species ----------------------------------------------------------------
# Norwegian name -> scientific name + GBIF species key (used by GBIF API).
SPECIES = {
    "Elg":   {"scientific": "Alces alces",       "gbif_key": 2440940},
    "Hjort": {"scientific": "Cervus elaphus",    "gbif_key": 2440958},
    "Rådyr": {"scientific": "Capreolus capreolus", "gbif_key": 5220126},
}
DEFAULT_SPECIES = ["Elg", "Hjort"]

# --- Fetcher settings -------------------------------------------------------
FALLVILT_API = "https://www.hjorteviltregisteret.no/api/v0/fallvilt"
FALLVILT_PAGE_SIZE = 1000
FALLVILT_MAX_PAGES = 2      # prototype samples the newest available pages;
                            # increase for full historical coverage.

GBIF_API = "https://api.gbif.org/v1/occurrence/search"
GBIF_LIMIT = 300

INATURALIST_API = "https://api.inaturalist.org/v1/observations"
INATURALIST_LIMIT = 100

MET_API = ("https://api.met.no/weatherapi/locationforecast/2.0/"
           "compact?lat={lat:.4f}&lon={lon:.4f}")

NEWS_FEEDS = [
    "https://www.nrk.no/sognogfjordane/siste.rss",
    "https://www.nrk.no/trondelag/siste.rss",
    "https://www.nrk.no/vestland/siste.rss",
    "https://www.nrk.no/hordaland/siste.rss",
    "https://www.nrk.no/nordland/siste.rss",
    "https://www.nrk.no/troms/siste.rss",
    "https://www.nrk.no/oslo/siste.rss",
    "https://www.nrk.no/ostafjells/siste.rss",
]
# A news item is kept only if its text contains one of these words.
NEWS_KEYWORDS = ["elg", "hjort", "rådyr", "vilt", "påkjørt", "påkøyr",
                 "moose", "deer"]
NEWS_GEOCODE_MAX = 5        # max geocoding calls per refresh (rate limits)
NEWS_GEOCODE_API = ("https://nominatim.openstreetmap.org/search"
                    "?q={q}&format=json&limit=1")

# A social post is kept only if it mentions an animal word AND one of
# these COLLISION/SIGHTING context words (substring match, Norwegian and
# English). This drops music/band/product posts that merely use an animal
# name (e.g. a metal band called Hjort) while keeping genuine sighting,
# warning and road-collision reports. Edit this list to widen or narrow.
SOCIAL_REQUIRE = ["påkjørt", "påkøyr", "kollidert", "kollisjon", "pådrag",
                  "vilt", "skadd", "skadeskutt", "skutt", "felle", "felling",
                  "felt", "jakt", "jeger", "observert", "observasjon",
                  "sett", "spottet", "spotted", "sighting", "fotografert",
                  "fotografe", "photo", "foto", "video", "græsser",
                  "grazing", "beite", "spor", "kalv", "brakke", "krysset",
                  "krysser", "vei", "bil", "bilist", "stengt", "stenger",
                  "varslet", "politiet", "vegvesen", "trafikk", "hage",
                  "haven", "pass", "advar", "saw", "seen", "road", "car",
                  "traffic", "warning", "hunt", "hunter", "tracks",
                  "crossing", "crossed", "encounter", "wildlife", "hit "]
# Commercial / creative markers: posts containing these are adverts,
# puzzles, shops, music etc. - not sighting reports. Dropped before keeping.
SOCIAL_EXCLUDE = ["puslespil", "puzzle", "puzzleso", "gratis online",
                  "til salg", "tilbud", "butikk", "shop", "nettbutikk",
                  "rabatt", "kampanje", "for sale", "webshop",
                  "album", "stream", "spotify", "mixtape", "konsert",
                  "festival", "lyrics", "bandcamp", "premiere"]
MASTODON_API = "https://mastodon.social/api/v1/timelines/tag/{tag}?limit=40"
# More tags = wider net: each tag contributes its latest ~40 posts, and the
# relevance gates in social.py filter them (animal word + collision/
# sighting context). Hunting and wildlife tags are where sightings surface.
MASTODON_TAGS = ["elg", "hjort", "raadyr", "fallvilt"]

# --- Cache lifetimes (seconds) ---------------------------------------------
CACHE_TTL = {
    "fallvilt": 24 * 3600,
    "species": 24 * 3600,
    "photos": 24 * 3600,
    "news": 30 * 60,
    "social": 30 * 60,
    "weather": 3600,
    "gdelt": 3600,  # GDELT rate-limits hard; cache the archive search for 1 h
    "gnrss": 30 * 60,  # Google News RSS is generous; refresh every 30 min
}
