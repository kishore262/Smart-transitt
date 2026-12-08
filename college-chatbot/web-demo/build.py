"""Builds index.html (the Claude artifact demo) from template.html + ../data/knowledge_base.json."""
import json, pathlib
here = pathlib.Path(__file__).parent
kb = json.loads((here.parent / "data" / "knowledge_base.json").read_text(encoding="utf-8"))
kb_js = json.dumps(kb, ensure_ascii=False).replace("<", "\\u003c")
(here / "index.html").write_text((here / "template.html").read_text(encoding="utf-8").replace("/*KB*/", kb_js), encoding="utf-8")
print("wrote index.html")
