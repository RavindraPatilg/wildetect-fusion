"""
test_fetchers.py - quick check of every fetcher (no Streamlit).
Run:  python test_fetchers.py
Each line prints one data source and how many rows it returned.
"""
import os

import config
from fetchers import (fallvilt, species_obs, photos, weather, news, social,
                      gdelt, gnrss)

centre = config.STUDY_STRETCHES[config.DEFAULT_STRETCH]
sp = config.DEFAULT_SPECIES
places = centre.get("news_places", [])

print("fallvilt :", len(fallvilt.fetch(centre, centre["radius_km"], 365, sp)), "rows")
print("species  :", len(species_obs.fetch(centre, centre["radius_km"], 365, sp)), "rows")
print("photos   :", len(photos.fetch(centre, centre["radius_km"], 365, sp)), "rows")
w = weather.fetch_forecast(centre["lat"], centre["lon"])
print("weather  :", len(w["series"]), "steps, current",
      w["current"].get("air_temperature"), "C")
print("news     :", len(news.fetch(None, None, 60, None)), "rows")
print("gnrss    :", len(gnrss.fetch(centre, centre["radius_km"], 365, sp, places)),
      "rows")
try:
    print("gdelt    :", len(gdelt.fetch(centre, centre["radius_km"], 90, sp, places)),
          "rows")
except Exception as e:
    print("gdelt    : throttled right now -", e)
try:
    print("social   :", len(social.fetch()), "rows")
except Exception as e:
    print("social   : unreachable right now -", e)
print("frost    :", "key present (weather join runs inside the app)"
      if os.path.exists(".frost_key") else "no .frost_key - join skipped")