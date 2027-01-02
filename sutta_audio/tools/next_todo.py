"""Print the first Indic-Speak piece of a sutta not yet made, and its voice:
python -m sutta_audio.tools.next_todo mn46"""
import json
import sys

from sutta_audio.render import RAW_DIR, plan


def main(sutta):
    made = {}
    for seg, vc in plan(sutta, warn=lambda *a: None):
        if vc.voice.startswith("indicspeak_"):
            if vc.voice not in made:
                p = RAW_DIR / vc.voice / "manifest.json"
                made[vc.voice] = json.loads(p.read_text())["clips"] if p.exists() else {}
            for item in seg.items():
                if item.scid not in made[vc.voice]:
                    print(item.scid, vc.voice)
                    return


if __name__ == "__main__":
    main(sys.argv[1])
