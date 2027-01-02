"""Join src/ and the MP3 encoder into one page, recorder/index.html, which also works when opened from disk."""
from pathlib import Path

here = Path(__file__).parent
page = (here / "src/template.html").read_text(encoding="utf-8")
for mark, name in [("INDEX", "src/index.json"), ("LAME", "vendor/lamejs.iife.js"), ("SCRIPTS", "src/scripts.js"),
                   ("AUDIO", "src/audio.js"), ("APP", "src/app.js")]:
    text = (here / name).read_text(encoding="utf-8").strip()
    assert "</script" not in text.lower(), name
    page = page.replace(f"/*{mark}*/", text, 1)
(here / "index.html").write_text(page, encoding="utf-8")
print("index.html", len(page.encode()) // 1000, "kB")
