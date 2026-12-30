"""workaround: firecrawl/firecrawl#6133

The Python SDK behind Hermes's own `firecrawl` backend always sends storeInCache and maxAge,
which a self-hosted Firecrawl rejects. This backend sends only the fields the server accepts.
"""

import os

import httpx
from hermes_sdk import Plugin
from hermes_sdk.providers import WebSearchProvider

TIMEOUT = 60  # seconds, per page


def scrape(url, fmt):
    try:
        reply = httpx.post(
            f"{os.environ['FIRECRAWL_API_URL'].rstrip('/')}/v2/scrape",
            json={"url": url, "formats": [fmt], "timeout": TIMEOUT * 1000},
            timeout=TIMEOUT + 5,
        )
        if reply.is_error:
            raise RuntimeError(f"Firecrawl HTTP {reply.status_code}: {reply.text[:300]}")
        page = reply.json()["data"]
    except Exception as exc:  # one bad page must not lose the others
        return {"url": url, "title": "", "content": "", "error": str(exc) or type(exc).__name__}
    meta, text = page.get("metadata") or {}, page.get(fmt) or ""
    result = {
        # The final URL: Hermes checks it again after a redirect.
        "url": meta.get("url") or url,
        "title": meta.get("title") or "",
        "content": text,
        "raw_content": text,
        "metadata": {**meta, "sourceURL": url},
    }
    if (meta.get("statusCode") or 200) >= 400:
        result["error"] = f"HTTP {meta['statusCode']} from origin"
    return result


class FirecrawlRest(WebSearchProvider):
    name = "firecrawl-rest"
    display_name = "Firecrawl (self-hosted)"

    def is_available(self):
        return bool(os.environ.get("FIRECRAWL_API_URL"))

    def supports_search(self):
        return False

    def supports_extract(self):
        return True

    def extract(self, urls, **kwargs):
        fmt = "html" if kwargs.get("format") == "html" else "markdown"
        return [scrape(url, fmt) for url in urls]


plugin = Plugin()
plugin.provider(FirecrawlRest())
