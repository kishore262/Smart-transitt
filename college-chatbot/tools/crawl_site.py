"""Crawl the whole college website into a searchable corpus for the chatbot.

    python tools/crawl_site.py                 # crawl and write data/site_corpus.json
    python tools/crawl_site.py --no-pdf        # skip PDF documents
    python tools/crawl_site.py --max-pages 50  # quick trial

Pages come from the WordPress sitemap plus every same-site link found while crawling.
Each page's <main> content is extracted; lines repeated across many pages (menus, banners)
are dropped; text is split into ~150-word passages. Linked PDFs on the site are read with pypdf.
The crawler obeys robots.txt and waits between requests.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.robotparser
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

SITE = "https://bvrithyderabad.edu.in/"
HOST = urllib.parse.urlparse(SITE).netloc
UA = "CollegeHelpdeskBot/1.0 (student project crawler)"
OUT = Path(__file__).resolve().parent.parent / "data" / "site_corpus.json"
SKIP_EXT = re.compile(r"\.(jpe?g|png|gif|webp|svg|ico|mp4|mp3|zip|rar|docx?|xlsx?|pptx?|css|js|xml|json)(\?|$)", re.I)
SKIP_PATH = re.compile(r"/(wp-admin|wp-json|wp-login|feed|comments|xmlrpc|tag|author)(/|$)|[?&](replytocom|share)=", re.I)
PDF_MAX_BYTES = 15 * 1024 * 1024
PDF_MAX_PAGES = 40
CHUNK_WORDS = 150
MIN_CHUNK_WORDS = 40


class Extractor(HTMLParser):
    """Collects text lines from <main> (or <body> if absent), title, and all links."""
    BLOCK = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "th", "section", "article", "dd", "dt"}
    SKIP = {"script", "style", "noscript", "svg", "form", "nav", "iframe", "button", "select"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.title, self.parts, self.body_parts = [], "", [], []
        self.skip = self.in_main = self.in_footer = 0
        self._title = False
        self.has_main = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag == "title":
            self._title = True
        if tag in self.SKIP:
            self.skip += 1
        if tag == "main":
            self.in_main += 1
            self.has_main = True
        if tag == "footer" or (tag == "div" and "elementor-location-footer" in (a.get("class") or "")):
            self.in_footer += 1
        if tag in self.BLOCK:
            self._push("\n")
        if tag in ("td", "th"):
            self._push(" | ")

    def handle_endtag(self, tag):
        if tag == "title":
            self._title = False
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "main" and self.in_main:
            self.in_main -= 1
        if tag in self.BLOCK:
            self._push("\n")

    def handle_data(self, data):
        if self._title:
            self.title += data
        elif not self.skip and not self.in_footer:
            self._push(data)

    def _push(self, s):
        (self.parts if self.in_main else self.body_parts).append(s)

    def lines(self):
        raw = "".join(self.parts if self.has_main else self.body_parts)
        out = []
        for ln in raw.split("\n"):
            ln = re.sub(r"\s+", " ", ln).strip(" |")
            if len(ln) > 1:
                out.append(ln)
        return out


def norm_url(href: str, base: str) -> str | None:
    u = urllib.parse.urljoin(base, href.strip())
    p = urllib.parse.urlparse(u)
    if p.scheme not in ("http", "https") or p.netloc.lower() not in (HOST, "www." + HOST):
        return None
    if SKIP_EXT.search(p.path) or SKIP_PATH.search(u):
        return None
    path = p.path or "/"
    if not re.search(r"\.(pdf|html?|php)$", path, re.I) and not path.endswith("/"):
        path += "/"
    return urllib.parse.urlunparse(("https", HOST, path, "", "", ""))


def fetch(url: str, timeout=40) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type", "")
        length = int(r.headers.get("Content-Length") or 0)
        if length > PDF_MAX_BYTES:
            raise ValueError(f"too large ({length} bytes)")
        return r.read(PDF_MAX_BYTES + 1), ctype


def sitemap_urls() -> list[str]:
    urls = []
    idx, _ = fetch(SITE + "wp-sitemap.xml")
    for sm in re.findall(r"<loc>([^<]+)</loc>", idx.decode("utf-8", "ignore")):
        if "taxonomies" in sm or "oceanwp_library" in sm:
            continue
        body, _ = fetch(sm)
        urls += re.findall(r"<loc>([^<]+)</loc>", body.decode("utf-8", "ignore"))
    return urls


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for page in reader.pages[:PDF_MAX_PAGES]:
        try:
            pages.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - malformed pages are common in scanned PDFs
            continue
    return "\n".join(pages)


def chunk(lines: list[str], words=CHUNK_WORDS) -> list[str]:
    chunks, cur, n = [], [], 0
    for ln in lines:
        w = len(ln.split())
        if cur and n + w > words and n >= MIN_CHUNK_WORDS:  # never cut off a tiny fragment on its own
            chunks.append(" ".join(cur))
            # keep one line of overlap so facts split across a boundary stay findable
            cur, n = cur[-1:], len(cur[-1].split())
        cur.append(ln)
        n += w
    if cur and (n > 8 or not chunks):
        chunks.append(" ".join(cur))
    return chunks


def merge_small(passages: list[dict], min_words: int = MIN_CHUNK_WORDS) -> list[dict]:
    """Join a too-short passage onto the next passage from the same URL."""
    out = []
    for p in passages:
        if out and out[-1]["url"] == p["url"] and len(out[-1]["text"].split()) < min_words:
            out[-1] = {**out[-1], "text": out[-1]["text"] + " " + p["text"]}
        else:
            out.append(dict(p))
    for i, p in enumerate(out):
        p["id"] = f"p{i}"
    return out


def clean_title(t: str) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    if t.startswith("BVRIT HYDERABAD College of Engineering for Women"):
        return "BVRITH home page"
    return re.sub(r"\s*[–|-]\s*BVRIT HYDERABAD College of Engineering for Women\s*$", "", t) or "BVRITH"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-pages", type=int, default=2000)
    ap.add_argument("--delay", type=float, default=0.4, help="seconds between requests")
    ap.add_argument("--no-pdf", action="store_true")
    ap.add_argument("--workers", type=int, default=4, help="parallel requests (keep small to be polite)")
    args = ap.parse_args()

    robots = urllib.robotparser.RobotFileParser()
    robots.parse(fetch(SITE + "robots.txt")[0].decode("utf-8", "ignore").splitlines())

    seeds = [norm_url(u, SITE) for u in sitemap_urls()]
    queue = deque(dict.fromkeys(u for u in [norm_url(SITE, SITE)] + seeds if u))
    seen = set(queue)
    pages, pdfs, failed = {}, {}, []
    print(f"{len(queue)} URLs from sitemap", file=sys.stderr)

    def work(url):
        """Fetch and parse one URL. Returns (url, kind, payload) or (url, 'error', msg)."""
        is_pdf = url.lower().endswith(".pdf")
        try:
            data, ctype = fetch(url)
            if is_pdf or "pdf" in ctype:
                if args.no_pdf:
                    return url, "skip", None
                text = pdf_text(data)
                lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n") if ln.strip()]
                if sum(len(x.split()) for x in lines) < 15:  # scanned PDFs have no text layer
                    return url, "skip", None
                name = urllib.parse.unquote(url.rsplit("/", 1)[-1])[:-4].replace("-", " ").replace("_", " ")
                return url, "pdf", {"title": name, "lines": lines}
            if "html" not in ctype:
                return url, "skip", None
            p = Extractor()
            p.feed(data.decode("utf-8", "ignore"))
            return url, "page", {"title": clean_title(p.title), "lines": p.lines(), "links": p.links}
        except Exception as e:  # noqa: BLE001 - keep crawling past broken links and bad PDFs
            return url, "error", str(e)[:80]
        finally:
            time.sleep(args.delay)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        while queue and len(pages) + len(pdfs) < args.max_pages:
            batch = []
            while queue and len(batch) < args.workers * 2:
                u = queue.popleft()
                if (u.lower().endswith(".pdf") and args.no_pdf) or not robots.can_fetch(UA, u):
                    continue
                batch.append(u)
            for url, kind, payload in pool.map(work, batch):
                if kind == "error":
                    failed.append((url, payload))
                elif kind == "pdf":
                    pdfs[url] = payload
                elif kind == "page":
                    pages[url] = {"title": payload["title"], "lines": payload["lines"]}
                    for href in payload["links"]:
                        n = norm_url(href, url)
                        if n and n not in seen:
                            seen.add(n)
                            queue.append(n)
            print(f"  {len(pages)} pages, {len(pdfs)} PDFs fetched; {len(queue)} queued", file=sys.stderr, flush=True)

    # Drop boilerplate: lines that occur on many HTML pages (menus, banners, sidebars).
    freq = Counter(ln for d in pages.values() for ln in set(d["lines"]))
    limit = max(4, int(0.06 * len(pages)))
    boiler = {ln for ln, c in freq.items() if c > limit}

    passages, seen_text = [], set()
    for url, d in list(pages.items()) + list(pdfs.items()):
        lines = [ln for ln in d["lines"] if ln not in boiler] if url in pages else d["lines"]
        for i, text in enumerate(chunk(lines)):
            h = hashlib.md5(text.encode()).hexdigest()
            if h in seen_text or len(text.split()) < 6:
                continue
            seen_text.add(h)
            passages.append({"id": f"p{len(passages)}", "url": url, "title": d["title"],
                             "kind": "pdf" if url in pdfs else "page", "part": i + 1, "text": text})

    passages = merge_small(passages)
    OUT.write_text(json.dumps({"site": SITE, "crawled_on": date.today().isoformat(),
                               "pages": len(pages), "pdfs": len(pdfs), "passages": passages},
                              ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"Done: {len(pages)} pages, {len(pdfs)} PDFs, {len(passages)} passages, "
          f"{len(failed)} failed -> {OUT}", file=sys.stderr)
    for u, e in failed[:30]:
        print("  failed:", u, e, file=sys.stderr)


if __name__ == "__main__":
    main()
