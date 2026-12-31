"""Print the first Aryaman (Indic-Speak) piece of a sutta not yet made:
python -m sutta_audio.tools.next_todo mn46"""
import json
import sys

from sutta_audio.render import RAW_DIR, plan


def main(sutta):
    made = json.load(open(RAW_DIR / "indicspeak_sanskrit_aryaman" / "manifest.json"))["clips"]
    for seg, vc in plan(sutta, warn=lambda *a: None):
        if vc.voice == "indicspeak_sanskrit_aryaman":
            for item in seg.items():
                if item.scid not in made:
                    print(item.scid)
                    return


if __name__ == "__main__":
    main(sys.argv[1])
