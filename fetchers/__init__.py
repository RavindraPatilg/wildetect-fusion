"""
fetchers/ - one small, independent module per data source.

Each module exposes a single fetch(...) function that returns a list of
standard rows (see core.make_row). Fetchers are pure (no Streamlit import),
so they can be tested from any script. Caching is applied in app.py.
"""
