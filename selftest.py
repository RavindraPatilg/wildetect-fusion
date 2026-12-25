"""selftest.py - run the FULL app pipeline exactly as app.py does, for both
study stretches, and print every output the app would show."""
import time
import warnings
warnings.filterwarnings("ignore")

import pandas as pd
import config, core
from fetchers import fallvilt, species_obs, photos, weather, news, social, gdelt, gnrss

SPEC = ["Elg", "Hjort"]          # like the user's current selection
DAYS = 90

for stretch_name, centre in config.STUDY_STRETCHES.items():
    radius = centre["radius_km"]
    print("=" * 70)
    print(f"STRETCH: {stretch_name} | radius {radius} km | look-back {DAYS} d")
    print(f"  area news places: {centre.get('news_places')}")
    parts = {}
    t0 = time.time()
    parts["Roadkill (fallvilt)"] = fallvilt.fetch(centre, radius, DAYS, SPEC)
    parts["Species (GBIF)"] = species_obs.fetch(centre, radius, DAYS, SPEC)
    parts["Photos (iNaturalist)"] = photos.fetch(centre, radius, DAYS, SPEC)
    parts["News (NRK)"] = news.fetch(None, None, DAYS, None)
    parts["News (Google)"] = gnrss.fetch(centre, radius, DAYS, SPEC,
                                         centre.get("news_places", []))
    try:
        parts["News (GDELT)"] = gdelt.fetch(None, None, DAYS, SPEC,
                                            centre.get("news_places", []))
    except Exception as e:
        parts["News (GDELT)"] = []
        print(f"  GDELT: RATE-LIMITED ({e}) -> app shows the caption")
    try:
        social_rows = social.fetch()
    except Exception as e:
        social_rows = []
        print(f"  layer {'Social (Mastodon)':24s}: unreachable ({e})")
    print(f"  fetch wall time: {time.time()-t0:.0f}s")
    for name, rows in parts.items():
        print(f"  layer {name:24s}: {len(rows):3d} rows")
    print(f"  layer {'Social (Mastodon)':24s}: {len(social_rows):3d} rows (table only)")

    df = core.apply_filters(
        core.to_dataframe([r for p in parts.values() for r in p]),
        centre, radius, DAYS, SPEC)
    df = core.link_duplicates(df)
    df = core.flag_duplicate_coverage(df)
    sp = df["species"].fillna("unspecified").value_counts()
    print("  METRICS: " + ", ".join(f"{k}={v}" for k, v in sp.items())
          + f" | Total={len(df)}")

    mapped = df[df["lat"].notna()]
    print(f"  MAP: {len(mapped)} points plotted inside the radius circle")

    # weather join (Frost key present in this workspace)
    import os
    if os.path.exists(".frost_key"):
        from fetchers import frost_weather
        df, winfo = frost_weather.join_weather(df, max_calls=10)
        print(f"  WEATHER JOIN: {winfo['rows_joined']} row(s) enriched, "
              f"{winfo['calls']} station lookups")

    # text tables exactly as app.py builds them
    social_df = core.apply_filters(core.to_dataframe(social_rows),
                                   centre, radius, DAYS, SPEC)
    text_rows = [r for r in df.to_dict("records") if r["media_type"] == "text"]
    text_rows += [r for r in social_df.to_dict("records")
                  if r["media_type"] == "text"]
    districts = tuple(centre.get("nrk_districts", []))
    places = tuple(p.lower() for p in centre.get("news_places", []))
    outlets = tuple(centre.get("outlet_places", {}).keys())

    def in_area(r):
        if any(p in r["text_excerpt"].lower() for p in places):
            return True
        if r["lat"] is not None and not pd.isna(r["lat"]):
            d = core.haversine_km(centre["lat"], centre["lon"],
                                  r["lat"], r["lon"])
            if d is not None and d <= radius:
                return True
        if any(dist in r["source"] for dist in districts):
            return True
        return any(outlet in r["source"] for outlet in outlets)

    area = [r for r in text_rows if in_area(r)]
    national = [r for r in text_rows if not in_area(r)]
    print(f"  TABLE 'News for the study area': {len(area)}")
    for r in area[:5]:
        img = "photo!" if r["media_url"] else "     "
        print(f"    {img} {r['source'][:28]:28s} | {r['text_excerpt'][:45]}")
    print(f"  TABLE 'National news and public photo reports': {len(national)}")
    for r in national[:8]:
        img = "photo!" if r["media_url"] else "      "
        print(f"    {img} {r['source'][:28]:28s} | {r['text_excerpt'][:45]}")

    # live weather at the study centre (MET Norway)
    w = weather.fetch_forecast(centre["lat"], centre["lon"])
    c = w["current"]
    print(f"  WEATHER NOW: {c.get('air_temperature')} C, "
          f"{c.get('wind_speed')} m/s, {c.get('precipitation')} mm/next h")

    gj = core.to_geojson(df)
    print(f"  EXPORT: GeoJSON {len(gj)/1024:.0f} KB, CSV {len(df.to_csv())} B, "
          f"{df.shape[1]} columns")

    n_dup = int((df["linked_event"] != "").sum())
    if n_dup:
        print(f"  LINKED EVENTS: {n_dup} flagged")
print("=" * 70)
print("SELFTEST COMPLETE")