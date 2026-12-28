"""Build the sutta audio site: one static page, index.html, from suttas.json and audio/.

    python site/build.py                          # build site/index.html
    python site/build.py --add output/mn45_pli.m4b   # copy a finished audiobook in, then build

A sutta is listed once its file is in audio/. Titles and descriptions come from suttas.json;
length, size and chapters are read from the audio file. Needs ffmpeg and ffprobe.
Every link is relative, so the site can move to another address unchanged. To keep the audio
somewhere else, set "audio_base" in suttas.json to that folder's address.
"""
import argparse
import json
import re
import subprocess
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent


def add(src):
    """Copy an .m4b in as .m4a: same audio, with its index moved to the front for fast starts."""
    m = re.match(r"mn\d+", src.name)
    if not m:
        raise SystemExit(f"{src.name}: expected a name like mn45_pli.m4b")
    dst = HERE / "audio" / f"{m[0]}.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", "0:a", "-c", "copy",
                    "-movflags", "+faststart", "-f", "ipod", str(dst)], check=True)
    print(f"added {dst.name}")


def probe(path):
    out = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_format", "-show_chapters", "-of", "json", str(path)]))
    chapters = [(float(c["start_time"]), c["tags"]["title"]) for c in out["chapters"]]
    return float(out["format"]["duration"]), chapters


def clock(t):
    h, m, s = int(t) // 3600, int(t) // 60 % 60, int(t) % 60
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def spoken(t):
    m = max(1, round(t / 60))
    h, m = divmod(m, 60)
    return " ".join(p for p in (f"{h} hour{'s' * (h > 1)}" if h else "",
                                f"{m} minute{'s' * (m != 1)}" if m else "") if p)


def article(s, base):
    path = HERE / "audio" / f"{s['id']}.m4a"
    secs, chapters = probe(path)
    sid, name = s["id"], "MN " + s["id"][2:]
    url = escape(base + path.name)
    ch = ""
    if len(chapters) > 1:
        items = "".join(f'<li><button type="button" data-seek="{t:.2f}">{escape(n)} '
                        f'<span>{clock(t)}</span></button></li>' for t, n in chapters)
        ch = f"<details><summary>{len(chapters)} chapters</summary><ol>{items}</ol></details>"
    return f"""
<article id="{sid}" aria-labelledby="{sid}-h">
<h2 id="{sid}-h"><span class="num">{name}</span> <span lang="pi">{escape(s['pali'])}</span></h2>
<p class="en">{escape(s['english'])}, {spoken(secs)}</p>
<p>{escape(s['about'])}</p>
<audio controls preload="none" src="{url}" aria-label="{name}, {escape(s['english'])}" data-title="{escape(s['pali'])} ({name})"></audio>
<div class="tools" hidden>
<button type="button" data-skip="-15" aria-label="Back 15 seconds, {name}">Back 15 seconds</button>
<button type="button" data-skip="15" aria-label="Forward 15 seconds, {name}">Forward 15 seconds</button>
</div>
{ch}
<p class="links"><a href="{url}" download="{sid}.m4a">Download {name} ({path.stat().st_size / 1e6:.1f} MB)</a>
<a href="https://suttacentral.net/{sid}">Read {name} on SuttaCentral</a></p>
</article>"""


def build():
    cfg = json.loads((HERE / "suttas.json").read_text(encoding="utf-8"))
    ready = [s for s in cfg["suttas"] if (HERE / "audio" / f"{s['id']}.m4a").exists()]
    ready.sort(key=lambda s: int(s["id"][2:]))
    credits = cfg["credits_html"] or "<p><strong>Draft:</strong> voice model credits and the audio licence go here before the site is made public.</p>"
    page = (HERE / "template.html").read_text(encoding="utf-8")
    for k, v in {
        "TITLE": escape(cfg["title"]), "INTRO": escape(cfg["intro"]), "CREDITS": credits,
        "TOC": "".join(f'<li><a href="#{s["id"]}">MN {s["id"][2:]} <span lang="pi">{escape(s["pali"])}</span></a></li>' for s in ready),
        "ARTICLES": "".join(article(s, cfg["audio_base"]) for s in ready),
    }.items():
        page = page.replace("{{" + k + "}}", v)
    (HERE / "index.html").write_text(page, encoding="utf-8")
    print(f"index.html: {len(ready)} suttas. No audio yet: "
          + (", ".join(s["id"] for s in cfg["suttas"] if s not in ready) or "none missing"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--add", nargs="+", type=Path, default=[], metavar="M4B")
    for f in ap.parse_args().add:
        add(f)
    build()
