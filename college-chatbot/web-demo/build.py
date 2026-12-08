"""Builds the Claude artifact demo.

index.html  = template.html with the hand-checked knowledge base inlined
corpus.json = the crawled website passages (../data/site_corpus.json), loaded by the page at runtime
"""
import json
import pathlib
import sys
from html import unescape

here = pathlib.Path(__file__).parent
sys.path.insert(0, str(here.parent))
from chatbot.engine import url_words, web_label  # noqa: E402  (same labels as the Flask app)
data = here.parent / "data"
kb = json.loads((data / "knowledge_base.json").read_text(encoding="utf-8"))
kb_js = json.dumps(kb, ensure_ascii=False).replace("<", "\\u003c")
tt = json.loads((data / "timetables.json").read_text(encoding="utf-8"))
tt_js = json.dumps(tt, ensure_ascii=False).replace("<", "\\u003c")
pl = json.loads((data / "placements_aiml.json").read_text(encoding="utf-8"))
pl_js = json.dumps(pl, ensure_ascii=False).replace("<", "\\u003c")
page = (here / "template.html").read_text(encoding="utf-8").replace("/*KB*/", kb_js).replace("/*TT*/", tt_js).replace("/*PL*/", pl_js)
(here / "index.html").write_text(page, encoding="utf-8")

src = data / "site_corpus.json"
if src.exists():
    c = json.loads(src.read_text(encoding="utf-8"))
    rows = ",\n".join(json.dumps({"u": p["url"], "t": web_label(p["url"], unescape(p["title"])),
                                   "k": " ".join(url_words(p["url"])), "x": unescape(p["text"])}, ensure_ascii=False)
                      for p in c["passages"])
    head = {k: c[k] for k in ("site", "crawled_on", "pages", "pdfs")}
    (here / "corpus.json").write_text(json.dumps(head)[:-1] + ', "passages": [\n' + rows + "\n]}\n", encoding="utf-8")
    print(f"wrote index.html and corpus.json ({len(c['passages'])} passages)")
else:
    print("wrote index.html (no site_corpus.json yet: run tools/crawl_site.py)")
