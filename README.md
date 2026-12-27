# WILDETECT Task 3.4 - Data-Fusion Webapp

Proof-of-concept fusion of registry, citizen, photo, news and weather data
about moose and deer, shown on a dynamic GIS map with full provenance.

## Architecture

![WILDETECT Task 3.4 architecture](architecture_diagram.png)

*Solid arrows: live verified data flow. Dotted arrows: partner components integrated when ready. One fetcher per source, one common data table, deterministic pipeline throughout.*

## Webapp Available 
https://wildetect-fusion.streamlit.app/

## Github Link -
https://github.com/RavindraPatilg/wildetect-fusion

## Files (each independent - edit one, break nothing)
- `config.py`    - ALL settings: stretches, species, API addresses, cache TTLs
- `core.py`      - common data-table schema, filters, GeoJSON/heat/duplicate flags
- `fetchers/`    - one small file per data source, each with one fetch() call
  - `fallvilt.py`      - Hjorteviltregisteret roadkill (official, live)
  - `species_obs.py`   - species observations via GBIF (live)
  - `photos.py`        - iNaturalist photo observations (live)
  - `weather.py`       - MET Norway live forecast (context layer)
  - `news.py`          - NRK district news text (live, geocoded when possible)
  - `gnrss.py`         - Google News search (free, area-first, reaches back years)
  - `gdelt.py`         - GDELT 90-day news archive (area-first, with cool-down)
  - `social.py`        - Mastodon hashtag posts (text table only)
  - `frost_weather.py` - historical weather join per sighting (needs `.frost_key`)
- `app.py`       - Streamlit UI: wires fetchers to map, metrics, charts, export
- `selftest.py`  - runs the FULL pipeline for both stretches, prints every output
- `test_fetchers.py` - quick per-source check, run without the app

## Run
    pip install -r requirements.txt
    streamlit run app.py

## Features
- Radius circle on the map; look-back slider up to 1 year; optional exact
  custom period (from-to).
- Metric cards split by evidence class: verified records vs unverified leads.
- News tables show a Photo tick (article carries an image) and an Open link.
- GeoJSON/CSV export with every quality and precision flag.

## Add a new data source
1. Copy any file in `fetchers/`, rename, adjust the URL and parsing.
2. Return rows via `core.make_row(...)`.
3. Add one toggle + one cached call in `app.py`. Done.

## Design rules
- Every row, from every source, has the same fields (core.FIELDS).
- Quality flags are honest: official > community-verified > unverified.
- Heat overlay uses exact-GPS points only (precision flag).
- The drone layer is reserved for further outputs (add a fetcher later).

## The work presented here is part of the WILDETECT project, funded by the Research Council of Norway, project number 344408.

## Acknowledgments: We thank our project partners, the Norwegian Institute for Nature Research (NINA), SINTEF, the Norwegian Public Road Administration (NPRA), and IMSA Knowledge Company.
