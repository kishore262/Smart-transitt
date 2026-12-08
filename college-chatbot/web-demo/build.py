"""Builds the Claude artifact demo.

index.html  = template.html with the hand-checked knowledge base inlined
corpus.json = the crawled website passages (../data/site_corpus.json), loaded by the page at runtime
"""
import json
import pathlib

here = pathlib.Path(__file__).parent
data = here.parent / "data"
kb = json.loads((data / "knowledge_base.json").read_text(encoding="utf-8"))
kb_js = json.dumps(kb, ensure_ascii=False).replace("<", "\\u003c")
(here / "index.html").write_text((here / "template.html").read_text(encoding="utf-8").replace("/*KB*/", kb_js),
                                 encoding="utf-8")

src = data / "site_corpus.json"
if src.exists():
    c = json.loads(src.read_text(encoding="utf-8"))
    rows = ",\n".join(json.dumps({"u": p["url"], "t": p["title"], "x": p["text"]}, ensure_ascii=False)
                      for p in c["passages"])
    head = {k: c[k] for k in ("site", "crawled_on", "pages", "pdfs")}
    (here / "corpus.json").write_text(json.dumps(head)[:-1] + ', "passages": [\n' + rows + "\n]}\n", encoding="utf-8")
    print(f"wrote index.html and corpus.json ({len(c['passages'])} passages)")
else:
    print("wrote index.html (no site_corpus.json yet: run tools/crawl_site.py)")
