"""
app.py - WILDETECT Task 3.4 data-fusion webapp (Streamlit).

Run with:  streamlit run app.py

The app is intentionally simple:
  sidebar  -> choose study stretch, radius, time window, species, layers
  main     -> interactive map (all layers), heat overlay, weather chart,
              text-report table, data export buttons
All heavy lifting lives in fetchers/ and core.py; this file only wires
them to the UI. Caching (st.cache_data) keeps the APIs polite.
"""

import os
from datetime import date, timedelta

import streamlit as st
import pandas as pd
import folium
from folium.plugins import HeatMap

import config
import core
from fetchers import (fallvilt, species_obs, photos, weather, news, social,
                      frost_weather, gdelt, gnrss)

st.set_page_config(page_title="WILDETECT Task 3.4 - Data Fusion",
                   layout="wide")
st.title("WILDETECT | Task 3.4 Data-Fusion Explorer")
st.caption("Live fusion of registry, citizen, photo, news and weather data. "
           "Every point carries its source and quality flag.")

# ---------------------------------------------------------------- sidebar ---
st.sidebar.header("Study area")
stretch_name = st.sidebar.selectbox("Study stretch",
                                    list(config.STUDY_STRETCHES.keys()),
                                    index=list(config.STUDY_STRETCHES).index(
                                        config.DEFAULT_STRETCH))
centre = config.STUDY_STRETCHES[stretch_name]


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _geocode_place(name):
    """Typed place name -> coordinates via Nominatim (cached for a day,
    one API call per new place)."""
    return news._geocode(f"{name}, Norway")


# --- free search: any place in Norway ---------------------------------------
# A human can type ANY place name; it is geocoded and becomes the study
# centre. Leave empty to use the configured stretch above.
area_label = stretch_name.split(" (")[0]
search_place = st.sidebar.text_input(
    "...or search any place in Norway (overrides the stretch)")
if search_place.strip():
    coords = _geocode_place(search_place.strip())
    if coords:
        centre = {"lat": coords[0], "lon": coords[1], "radius_km": 15,
                  "news_places": [search_place.strip()],
                  "nrk_districts": []}
        area_label = f"Free search: {search_place.strip()}"
        st.sidebar.caption(f"Found: {coords[0]:.4f}, {coords[1]:.4f} "
                           "(news area match: the typed place name)")
    else:
        st.sidebar.warning(f"'{search_place.strip()}' not found - using "
                           "the configured stretch. Check the spelling.")

st.sidebar.caption(centre.get("note", ""))

radius_km = st.sidebar.slider("Radius around centre (km)", 2, 150,
                              int(centre["radius_km"]))
# Quick control: up to one year. For older or exact periods use the
# custom range below - the registry/GBIF/photo/weather layers reach back
# years, while the news layers clamp to their own archive depth (stated
# in the captions when a long period is chosen).
days_back = st.sidebar.slider("Look back (days)", 7, 365, 90)

# --- optional exact period (from - to) -------------------------------------
# When active, fetch depth = back to the period's start date, and the To
# date is applied as a filter after fetching - one uniform rule that works
# for every layer without per-source date-range APIs.
period_from = period_to = None
custom_period = st.sidebar.checkbox("Custom period (from - to)")
if custom_period:
    period_from = st.sidebar.date_input(
        "Period from", value=date.today() - timedelta(days=90))
    period_to = st.sidebar.date_input("Period to", value=date.today())
    if period_from > period_to:
        st.sidebar.error("'Period from' is after 'Period to' - swap them.")
        custom_period = False
    else:
        days_back = min(max((date.today() - period_from).days, 7), 1825)

st.sidebar.header("Species")
species_selected = st.sidebar.multiselect("Show species",
                                          list(config.SPECIES.keys()),
                                          default=config.DEFAULT_SPECIES)

st.sidebar.header("Data layers")
show = {name: st.sidebar.checkbox(name, value=on) for name, on in [
    ("Roadkill (fallvilt)", True),
    ("Species observations (GBIF)", True),
    ("Photo observations (iNaturalist)", True),
    ("News reports (NRK, estimated)", True),
    ("News search (Google News, free)", True),
    ("News archive search (GDELT, free)", True),
    ("Public posts (Mastodon, free)", True),
    ("Heat overlay (exact points only)", True),
]}

# ---------------------------------------------------------------- fetching --
@st.cache_data(ttl=config.CACHE_TTL["fallvilt"], show_spinner=False)
def _fallvilt(centre, radius_km, days_back, species):
    return fallvilt.fetch(centre, radius_km, days_back, species)

@st.cache_data(ttl=config.CACHE_TTL["species"], show_spinner=False)
def _species(centre, radius_km, days_back, species):
    return species_obs.fetch(centre, radius_km, days_back, species)

@st.cache_data(ttl=config.CACHE_TTL["photos"], show_spinner=False)
def _photos(centre, radius_km, days_back, species):
    return photos.fetch(centre, radius_km, days_back, species)

@st.cache_data(ttl=config.CACHE_TTL["news"], show_spinner=False)
def _news(days_back):
    return news.fetch(None, None, days_back, None)

@st.cache_data(ttl=config.CACHE_TTL["gdelt"], show_spinner=False)
def _gdelt(days_back, species_selected, places):
    # GDELT rate-limits hard (about one request per 5 s per datacentre),
    # so this result is cached: cached after the first fetch, reused on every
    # UI interaction, refreshed only when the TTL expires.
    return gdelt.fetch(None, None, days_back, species_selected, places)

@st.cache_data(ttl=config.CACHE_TTL["gnrss"], show_spinner=False)
def _gnrss(centre, radius_km, days_back, species_selected, places):
    # Google News RSS has no hard rate limit; 30 min keeps the demo snappy.
    # Centre and radius let area-matched news be geocoded onto the map.
    return gnrss.fetch(centre, radius_km, days_back, species_selected, places)

@st.cache_data(ttl=config.CACHE_TTL["social"], show_spinner=False)
def _social():
    return social.fetch()

@st.cache_data(ttl=config.CACHE_TTL["weather"], show_spinner=False)
def _weather(lat, lon):
    return weather.fetch_forecast(lat, lon)


parts = []
with st.spinner("Fetching live data ..."):
    if show["Roadkill (fallvilt)"]:
        parts.append(_fallvilt(centre, radius_km, days_back, species_selected))
    if show["Species observations (GBIF)"]:
        parts.append(_species(centre, radius_km, days_back, species_selected))
    if show["Photo observations (iNaturalist)"]:
        parts.append(_photos(centre, radius_km, days_back, species_selected))
    if show["News reports (NRK, estimated)"]:
        parts.append(_news(days_back))
    if show["News search (Google News, free)"]:
        try:
            parts.append(_gnrss(centre, radius_km, days_back,
                                species_selected, centre.get("news_places", [])))
        except Exception:
            st.caption("Google News search temporarily unavailable - "
                       "the other news layers still run.")
    if show["News archive search (GDELT, free)"]:
        try:
            parts.append(_gdelt(days_back, species_selected,
                                centre.get("news_places", [])))
        except Exception:
            # GDELT throttled: skip silently (no caption - the layer simply
            # reappears once GDELT answers; result is cached for 1 h then).
            pass
    if days_back > 90 and show["News archive search (GDELT, free)"]:
        # Honest platform note: GDELT DOC 2.0 is a rolling ~90-day index.
        # Registry/GBIF/photo data cover the whole window; only the news
        # layer is limited to its most recent ~90 days.
        st.caption("Note: free news archives have limited depth - GDELT "
                   "covers the most recent ~90 days - so with this longer "
                   "look-back GDELT's news covers only that part of the "
                   "window. Google News, roadkill, GBIF and photo data "
                   "cover the full period.")
    # Mastodon posts: table-only layer, toggleable so the user can see
    # (and switch off) exactly what runs. Failures are announced, never
    # silent.
    social_rows = []
    if show["Public posts (Mastodon, free)"]:
        try:
            social_rows = _social()
        except Exception as e:
            st.caption(f"Mastodon posts unavailable right now: {e} - "
                       "the news tables run without them this refresh.")

df = core.apply_filters(core.to_dataframe([r for p in parts for r in p]),
                        centre, radius_km, days_back, species_selected)
if period_from is not None:
    ts = df["timestamp"].fillna("")
    n_fetched = len(df)
    df = df[(ts >= str(period_from)) & (ts <= str(period_to))]
    st.caption(f"Custom period {period_from} to {period_to}: showing "
               f"{len(df)} of {n_fetched} fetched records. Records "
               "without a usable date cannot be placed in a custom "
               "period and are hidden here.")
df = core.link_duplicates(df)   # upgrade 3: flag possible duplicate reports
df = core.flag_duplicate_coverage(df)   # same-incident news across outlets
# Upgrade 5: join real weather to every sighting (Frost key required)
if os.path.exists(".frost_key"):
    with st.spinner("Joining weather observations (Frost/MET Norway) ..."):
        df, winfo = frost_weather.join_weather(df, max_calls=40)
    st.caption(f"Weather join: {winfo['rows_joined']} row(s) enriched from "
               f"{winfo['calls']} station lookups (nearest official "
               "station per sighting).")
n_dup = int((df["linked_event"] != "").sum())
if n_dup:
    st.caption(f"Linked events: {n_dup} record(s) flagged as possible "
               "duplicates (same species, <=2 km, <=24 h) or same-incident "
               "news coverage (same species, same day). Flagged, not "
               "removed - see the linked_event column in the export.")

# ------------------------------------------------------- species counts ----
# Counts are split by EVIDENCE CLASS, the metric-level version of the
# quality flag: a registry record is not the same evidence as a news
# headline, and the statistical partners must never read one as the
# other (news can also repeat the same incident across outlets).
VERIFIED_QUALITY = ("official", "community-verified")


def _metric_row(rows_df):
    """One row of per-species metric cards for an evidence class."""
    counts = rows_df["species"].fillna("unspecified").value_counts()
    cols = st.columns(len(config.SPECIES) + 1)
    for i, no_name in enumerate(config.SPECIES):
        cols[i].metric(no_name, int(counts.get(no_name, 0)))
    n_blank = int(counts.get("", 0)) + int(counts.get("unspecified", 0))
    if n_blank:
        cols[-1].metric("Unlabelled", n_blank)
    else:
        cols[-1].metric("Subtotal", len(rows_df))


is_verified = df["quality"].isin(VERIFIED_QUALITY)
st.caption("**Verified records** - registry roadkill, GBIF and "
           "research-grade photo observations (exact or high-quality "
           "locations):")
_metric_row(df[is_verified])
st.caption("**Unverified leads** - news headlines and social posts "
           "(area-relevant but not observations; the same incident may "
           "appear in several outlets):")
_metric_row(df[~is_verified])
st.caption(f"Fused table total: **{len(df)} records** across all sources "
           "(verified + unverified). The export keeps the per-row quality "
           "flag so models can filter themselves.")

# ------------------------------------------------------------------- map ----
st.subheader(f"Fused map - {area_label}")
# Colour by SPECIES (Elg = red, Hjort = blue, Rådyr = green) so the three
# animals are distinguishable at a glance; the SOURCE of each point is
# shown in its popup.
SPECIES_COLOUR = {"Elg": "#d32f2f", "Hjort": "#1976d2", "Rådyr": "#388e3c"}
st.sidebar.caption("Point colours: red = Elg (moose), blue = Hjort (red "
                   "deer), green = Rådyr (roe deer). Source and quality of "
                   "every point are shown when you click it.")

fmap = folium.Map(location=[centre["lat"], centre["lon"]],
                  zoom_start=11, control_scale=True)
# Martin's input: show the selected radius as a visible circle on the map
folium.Circle(
    location=[centre["lat"], centre["lon"]],
    radius=radius_km * 1000, color="#1a5634", weight=2, fill=False,
    tooltip=f"Selected radius: {radius_km} km").add_to(fmap)
mapped = df[df["lat"].notna()]
# Heat layer is added FIRST so markers render ON TOP of it and keep
# their species colours visible (the glow must not paint over points).
if show["Heat overlay (exact points only)"]:
    _pts = core.heat_points(mapped)
    if len(_pts) >= 3:
        HeatMap(_pts, radius=15, blur=12).add_to(fmap)
for _, r in mapped.iterrows():
    # Geolocated text leads outside the radius stay in the tables, never
    # on the map (the circle is the study area).
    if (core.haversine_km(centre["lat"], centre["lon"], r["lat"], r["lon"])
            or 0) > radius_km:
        continue
    popup_html = (f"<b>{r['species'] or 'Report'}</b><br>"
                  f"Source: {r['source']}<br>Date: {r['timestamp'] or 'n/a'}<br>"
                  f"Quality: {r['quality']}<br>Licence: {r['licence']}")
    if r["media_type"] == "photo" and r["media_url"]:
        popup_html += (f"<br><img src='{r['media_url']}' width='220'>"
                       f"<br><a href='{r['detail_url']}' target='_blank'>"
                       f"Open observation</a>")
    elif r["detail_url"]:
        popup_html += f"<br><a href='{r['detail_url']}' target='_blank'>Source</a>"
    col = SPECIES_COLOUR.get(r["species"], "grey")
    if r["media_type"] == "photo":
        # Photo observations: species-coloured circle with a camera badge,
        # so photo-backed points are recognisable at a glance.
        folium.Marker(
            location=[r["lat"], r["lon"]],
            icon=folium.DivIcon(html=(
                f'<div style="font-size:13px;background:{col};'
                f'border:2px solid white;border-radius:50%;'
                f'width:24px;height:24px;text-align:center;'
                f'line-height:24px;color:white;">📷</div>')),
            popup=folium.Popup(popup_html, max_width=280)).add_to(fmap)
    else:
        folium.CircleMarker(
            location=[r["lat"], r["lon"]], radius=6,
            color=col, fill=True, fill_color=col, fill_opacity=0.7,
            popup=folium.Popup(popup_html, max_width=280)).add_to(fmap)

if show["Heat overlay (exact points only)"] and len(core.heat_points(mapped)) < 3:
    st.caption("Heat overlay needs at least 3 exact-GPS points in view.")

st.components.v1.html(fmap._repr_html_(), height=520)
st.caption("Point colours = species: red = Elg (moose), blue = Hjort (red "
           "deer), green = Rådyr (roe deer). The SOURCE of each point is "
           "shown when you click it. Heat glow = clustering of exact-GPS "
           "points, drawn UNDER the markers.")

# --------------------------------------------------------------- weather ----
st.subheader("Weather at the study centre (MET Norway, live)")
try:
    w = _weather(centre["lat"], centre["lon"])
    c = w["current"]
    m1, m2, m3 = st.columns(3)
    m1.metric("Air temperature", f"{c.get('air_temperature','n/a')} °C")
    m2.metric("Wind speed", f"{c.get('wind_speed','n/a')} m/s")
    m3.metric("Precipitation next hour",
              f"{c.get('precipitation','n/a')} mm")
    st.line_chart(pd.DataFrame(w["series"]).set_index("time")[
        ["air_temperature", "wind_speed"]])
    st.caption("Weather drives animal movement (snow depth pushes animals "
               "toward plowed roads); it is joined to each sighting row "
               "for the model-ready export.")
except Exception:
    st.info("Weather temporarily unavailable - the map works without it.")

# ---------------------------------------------------- text reports table ----
# News/social rows usually have no coordinates, so they are LISTED here
# rather than plotted - no invented locations. Two labelled groups:
#   1) "News near the stretch"  = text rows geocoded inside the radius
#   2) "National news and public photo reports" = the rest, nationwide
# Both groups respect every sidebar filter (time window, species, layers).
# Text tables: geolocated rows belong in the "near" table; social posts
# are fetched table-only (not part of df), so they are filtered separately
# with the same sidebar rules and merged into the text tables.
social_df = core.apply_filters(core.to_dataframe(social_rows),
                               centre, radius_km, days_back, species_selected)
if period_from is not None:
    sts = social_df["timestamp"].fillna("")
    social_df = social_df[(sts >= str(period_from)) & (sts <= str(period_to))]
if show["Public posts (Mastodon, free)"] and social_df.empty:
    st.caption("No public Mastodon posts matched this selection this refresh "
               "(timelines are rolling; posts already seen stay in the "
               "local cache_social.json - keep that file).")
text_rows = [r for r in df.to_dict("records") if r["media_type"] == "text"]
text_rows += [r for r in social_df.to_dict("records")
              if r["media_type"] == "text"]
# Chronological order (oldest first, undated last): with a custom period
# the historical rows lead the table instead of hiding at the bottom.
text_rows.sort(key=lambda r: r["timestamp"] or "9999-12-31")

st.subheader("Animal visibility over time")
timed = df[df["timestamp"].notna()].copy()
if not timed.empty:
    timed["date"] = timed["timestamp"].astype(str).str[:10]
    per_day = (timed.groupby(["date", "species"]).size().unstack(fill_value=0))
    st.bar_chart(per_day)
else:
    st.caption("No dated records in the current selection.")

TABLE_COLS = {
    "timestamp": st.column_config.TextColumn("Date"),
    "source": st.column_config.TextColumn("Source"),
    "species": st.column_config.TextColumn("Species"),
    # Photo is an explicit yes/no tick instead of an image column: it
    # always shows a clear answer (we can prove the article CARRIES an
    # image, not that the image shows the animal - so no overclaiming).
    "has_photo": st.column_config.CheckboxColumn("Photo", disabled=True),
    "detail_url": st.column_config.LinkColumn("Open"),
    "text_excerpt": st.column_config.TextColumn("Item", width="large"),
}


def _table_cols(rows):
    """Column list for a text table. Photo tick is always shown; the
    Open link column appears only when some row has a link."""
    has_link = any(r.get("detail_url") for r in rows)
    cols = ["timestamp", "source", "species", "has_photo"]
    if has_link:
        cols.append("detail_url")
    cols.append("text_excerpt")
    return cols

def _lead_distance(r):
    """Distance of a text row from the study centre (None if unplaced)."""
    if r["lat"] is None or pd.isna(r["lat"]):
        return None
    return core.haversine_km(centre["lat"], centre["lon"], r["lat"], r["lon"])

# Two labelled groups:
#   1) "News for the study area" = the headline names a stretch place,
#      or the row is geolocated inside the radius, or it comes from the
#      stretch's own NRK district feeds;
#   2) "National news and public posts" = everything else. A query-level
#      match alone is NOT enough: an area search over "Trøndelag" also
#      returns stories from Steinkjer or Røros, which belong to national.
districts = tuple(centre.get("nrk_districts", []))
places = tuple(p.lower() for p in centre.get("news_places", []))
outlets = tuple(centre.get("outlet_places", {}).keys())


def _in_area(r):
    if any(p in r["text_excerpt"].lower() for p in places):
        return True
    d = _lead_distance(r)
    if d is not None and d <= radius_km:
        return True
    if any(district in r["source"] for district in districts):
        return True
    # A story in the stretch's own local paper is study-area news even
    # when the headline omits the place name.
    return any(outlet in r["source"] for outlet in outlets)

area_rows = [r for r in text_rows if _in_area(r)]
national = [r for r in text_rows if not _in_area(r)]
# The area table only renders when there is something to show.
if area_rows:
    st.subheader(f"News for the study area - {area_label}")
    area_df = core.to_dataframe(area_rows)
    area_df["has_photo"] = area_df["media_url"].fillna("") != ""
    st.dataframe(area_df[_table_cols(area_rows)], column_config=TABLE_COLS,
                 width="stretch", hide_index=True,
                 height=min(260, 35 * len(area_rows) + 38))

st.subheader("National news and public photo reports")
st.caption("News and public social posts NOT covered by the study area (photos "
           "never stored). Three news sources: NRK district feeds "
           "(real-time local), Google News search (recent, area-first) "
           "and the GDELT 90-day archive (area-first, nationwide "
           "fallback). Unverified by definition. Feeds are rolling "
           "latest-item lists, so a quiet refresh is normal.")
nat_df = core.to_dataframe(national)
nat_df["has_photo"] = nat_df["media_url"].fillna("") != ""
if not nat_df.empty:
    st.dataframe(nat_df[_table_cols(national)], column_config=TABLE_COLS,
                 width="stretch", hide_index=True,
                 height=min(520, 35 * len(national) + 38))
else:
    st.caption("No national text reports in this refresh.")

# --------------------------------------------- photo observations list ----
# Martin's input: a searchable list for news AND photos. Photos are
# community-licensed (iNaturalist CC), so their thumbnails are shown
# directly here - unlike news photos, which are only hotlinked per
# publisher permission.
photo_rows = df[(df["media_type"] == "photo")
                & (df["media_url"].fillna("") != "")]
if not photo_rows.empty:
    st.subheader("Photo observations (iNaturalist, licensed)")
    photo_df = photo_rows[["timestamp", "species", "source", "quality",
                           "media_url", "detail_url"]].copy()
    st.dataframe(
        photo_df,
        column_config={
            "timestamp": st.column_config.TextColumn("Date"),
            "species": st.column_config.TextColumn("Species"),
            "source": st.column_config.TextColumn("Source"),
            "quality": st.column_config.TextColumn("Quality"),
            "media_url": st.column_config.ImageColumn("Photo"),
            "detail_url": st.column_config.LinkColumn("Open"),
        },
        width="stretch", hide_index=True,
        height=min(520, 90 * len(photo_df) + 38))

# ---------------------------------------------------------------- export ----
st.subheader("Model-ready export")
c1, c2 = st.columns(2)
c1.download_button("Download GeoJSON",
                   data=core.to_geojson(df),
                   file_name="wildetect_fusion.geojson",
                   mime="application/geo+json")
c2.download_button("Download CSV",
                   data=df.to_csv(index=False).encode("utf-8"),
                   file_name="wildetect_fusion.csv", mime="text/csv")
st.caption("Export contains every common-table column, including quality "
           "and precision flags, so statistical partners can filter "
           "themselves.")

# ---- Funding / acknowledgement (Martin's input) ---------------------------
st.divider()
st.markdown(
    "**The work presented here is part of the WILDETECT project, funded by "
    "the Research Council of Norway, project number 344408.**  \n"
    "Acknowledgments: we thank our project partners, the Norwegian "
    "Institute for Nature Research (NINA), SINTEF, the Norwegian Public "
    "Road Administration (NPRA), and IMSA Knowledge Company.")
st.caption("WILDETECT Task 3.4 data-fusion prototype | source code: "
           "github.com/RavindraPatilg/wildetect-fusion")