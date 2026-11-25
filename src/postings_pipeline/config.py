from postings_pipeline import __version__

DEDUP_THRESHOLD = 0.5
STALE_LIMIT_DAYS = 60
SHINGLE_SIZE = 3
MIN_REQUEST_GAP = 1.0
MAX_WAIT = 60.0
MAX_TRIES = 3
REQUEST_TIMEOUT = 20.0
MAX_BODY_BYTES = 5_000_000
PAGE_SIZE = 100
MAX_PAGES = 50
USER_AGENT = (
    f"postings-pipeline/{__version__} "
    "(+https://github.com/mehmetsean/postings-pipeline)"
)
LIVE_ALLOWED = {"greenhouse": True, "lever": True, "ashby": True}
