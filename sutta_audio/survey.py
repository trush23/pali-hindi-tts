"""Guess who gives each speech in every sutta of a collection, and sort the suttas into groups.

    python -m sutta_audio.survey mn            # writes docs/speakers-mn.md and draft cast files

Speeches are found the same way as in text.py (top-level double quotes in the Pali). The speaker
comes from the narration just before a speech, read in Bhikkhu Sujato's English translation
(same segment ids): "Seated to one side, the brahmin Jāṇussoṇi said to the Buddha". A speech
with no narration before it is a reply, so it goes to the other person in the exchange.
These are guesses, so each cast file is marked "draft" until someone has checked it.

Groups:
  monologue   only the Buddha speaks, apart from the mendicants' short replies
  dialogue    the Buddha and one other person (the mendicants may answer too)
  disciples   the Buddha says little or nothing; disciples (or others) do the talking
  several     the Buddha and two or more others
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict

from listening_test import CACHE_DIR, REPO_ROOT

from .text import CASTS_DIR, _fetch_json, BILARA_RAW

SPEECH_VERB = re.compile(
    r"\b(said|says|say|telling|tells|asked|asks|addressed|replied|answered|exclaimed|thought|urged|told|"
    r"declared|recited|spoke|announced|called|cried|praised|responded|agreed|insisted|"
    r"explained|expressed|chanted|shouted|went on|continued|reflected|wondered|invited|"
    r"proclaimed|requested|begged|warned|added|instructed|questioned|inquired|greeted)\b")

NOT_NAMES = {"Then", "So", "When", "Seated", "There", "At", "But", "He", "She", "They", "And", "Now",
             "After", "Having", "Standing", "Sitting", "On", "In", "While", "Once", "This", "That",
             "Since", "As", "Meanwhile", "Thereupon", "Approving", "Agreeing", "Hearing", "Seeing",
             "I", "We", "You", "It", "Sir", "Sirs", "Dear", "Venerable", "Worthy", "Lord", "Good",
             "Reverend", "Master", "Great", "Well", "Yes", "No", "With", "Thus", "For", "One",
             "Some", "Several", "Many", "A", "An", "The", "Gotama", "Ascetic", "Brahmin", "Wanderer",
             "King", "Prince", "Queen", "Householder", "Buddha", "Teacher", "Realized", "Blessed", "Mendicants", "Mendicant", "Monks", "Nuns"}

CHORUS = re.compile(r"\b(mendicants|monks|nuns|bhikkhus)\b", re.I)
TITLES = [  # (pattern in the English, character type)
    (r"\bthe Buddha\b|\bBlessed One\b", "buddha"),
    (r"\bbrahmins?\b", "brahmin"),
    (r"\bwanderers?\b", "wanderer"),
    (r"\bKing\b|\bking\b", "king"),
    (r"\bPrince\b|\bprince\b", "prince"),
    (r"\bQueen\b|\bqueen\b", "queen"),
    (r"\bnun\b", "nun"),
    (r"\bJain\b|\bNigaṇṭha\b", "jain"),
    (r"\bgod\b|\bgoddess\b|\bdeity\b|\bSakka\b|\bBrahmā\b|\bdeities\b", "deity"),
    (r"\bMāra\b", "mara"),
    (r"\bhouseholder\b|\blay follower\b|\blayman\b|\blay\b", "householder"),
    (r"\bVenerable\b", "disciple"),
    (r"\bladies\b|\blady\b|\bwoman\b|\bwife\b|\bmother\b|\bdaughter\b|\bsister\b", "woman"),
]
FEMALE_NAMES = {"Dhammadinnā", "Khemā", "Visākhā", "Mallikā", "Uppalavaṇṇā", "Vajirī", "Somā",
                "Kisāgotamī", "Paṭācārā", "Mahāpajāpatī", "Gotamī", "Āḷavikā", "Selā", "Cālā",
                "Upacālā", "Sīsupacālā", "Vīrā", "Dhanañjānī", "Bhaddā"}
ROLE_TYPES = {"buddha", "narrator", "mendicants"}


def _slug(name: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFD", name.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z]+", "_", s).strip("_")


CAP = r"[A-ZĀĪŪṄÑṬḌṆḶ][\wāīūṅñṭḍṇḷṁ]+"
BUDDHA = re.compile(r"\b[Tt]he Buddha\b|\bBlessed One\b|\bthe Teacher\b|\bTeacher of\b|\bthe Realized One\b")
PRONOUN = re.compile(r"\b(he|she|they|I|we)\b", re.I)


_PALI = ""  # romanized Pali of the sutta being read: real names occur in it
_OBJECTS: list = []  # people dropped as objects by the last _subject call


def _mentions(text: str) -> list[tuple[int, str, str]]:
    """(position, role id, type) of every person named in the text, in order."""
    out = [(m.start(), "buddha", "buddha") for m in BUDDHA.finditer(text)]
    out += [(m.start(), "mendicants", "mendicants") for m in CHORUS.finditer(text)]
    taken = {i for i, _, _ in out}
    for m in re.finditer(CAP + r"(?:\s+" + CAP + r")*", text):
        words = [w for w in m.group(0).split() if w not in NOT_NAMES
                 and not (_PALI and (len(w) < 4 or " " + _slug(w)[:5] not in _PALI))]  # English words at a sentence start
        if not words or any(abs(m.start() - i) < 4 for i in taken):
            continue
        w = words[-1]
        near = text[max(0, m.start() - 25):m.end()]
        kind = next((t for p, t in TITLES if t != "buddha" and re.search(p, near)), None)
        if w in FEMALE_NAMES:
            kind = "nun" if kind in ("disciple", "nun") else ("woman" if kind in (None, "person", "householder") else kind)
        out.append((m.start(), "_".join(_slug(x) for x in words), kind or "person"))
    if not any(k for _, r, k in out if r not in ("buddha", "mendicants")):
        for p_, t in TITLES:  # "the brahmin", "the king" with no name
            if t in ("buddha", "disciple"):
                continue
            m = re.search(r"\b(the|a)\s+" + p_.split("|")[0].strip("\\b"), text)
            if m:
                out.append((m.start(), f"the_{t}", t))
                break
    return sorted(out)


def _verb(cue: str):
    m = None
    for m in SPEECH_VERB.finditer(cue):
        pass
    return m


def _subject(cue: str) -> tuple[str, str] | None:
    """(role id, type) of whoever speaks in this English cue; None if it is only a pronoun."""
    m = _verb(cue)
    if m is None:
        return None
    start = max(cue.rfind(c, 0, m.start()) for c in ".?!”")
    sentence = cue[start + 1:m.start()]
    # drop people who are objects: "went up to Venerable Ānanda", "saw the Buddha coming"
    _OBJECTS.clear()
    for om in re.finditer(r"\b(up to|to see|to|approached|visited|saw)\s+(the\s+)?(\w+\s+)?(" + CAP + r")\b", sentence):
        _OBJECTS.extend(x[1] for x in _mentions(om.group(0)))
    sentence = re.sub(r"\b(up to|to see|to|with|toward|towards|before|saw|see|approached|greeted|"
                      r"visited|met|bowed to|paid homage to)\s+(the\s+)?(\w+\s+)?(" + CAP + r"|Buddha)\b",
                      " ", sentence)
    clauses = [c for c in re.split(r"[,;:]|\band\b", sentence) if c.strip()]
    for c in reversed(clauses):
        found = _mentions(c)
        if found:
            return found[0][1:]
        if PRONOUN.search(c):
            return None
    return None


def _addressee(cue: str) -> str | None:
    """Who a speech is said to: "said to Venerable Ānanda", "addressed the mendicants"."""
    m = _verb(cue)
    if m is None:
        return None
    tail = re.split(r"[.,:;?!]", cue[m.end():] + ".")[0]
    found = _mentions(tail)
    if found:
        return found[0][1]
    if re.match(r"\s*(to\s+)?(him|her|them)\b", tail) and _OBJECTS:  # "went up to Ānanda and said to him"
        return _OBJECTS[-1]
    return None


def speeches(root: dict, en: dict) -> list[dict]:
    """Each top-level speech: first segment, the narration cue before it, the guessed speaker."""
    global _PALI
    _PALI = _slug(" ".join(root.values())).replace("_", " ")
    out, depth, cue = [], 0, ""
    for scid, text in root.items():
        eng = en.get(scid, "")
        for k, ch in enumerate(text):
            if ch == "“":
                if depth == 0:
                    head = eng[:eng.find("“")] if "“" in eng else ""
                    out.append({"scid": scid, "cue": (cue + " " + head).strip()[-600:]})
                    cue = ""
                depth += 1
            elif ch == "”":
                depth -= 1
        if depth == 0:
            cue += " " + (eng[eng.rfind("”") + 1:] if "”" in eng else eng)
    who, kinds, said_to = [], {}, []
    for s in out:
        cue = s["cue"]
        verb = _verb(cue[-250:]) if cue else None
        sub = _subject(cue[-250:]) if verb else None
        to = _addressee(cue[-250:]) if verb else None
        if sub:
            s["how"] = "cue"
        elif verb:  # "he said": the last person named before
            s["how"] = "pronoun"
            for st in reversed(re.split(r"(?<=[.?!])\s+", cue)):
                f = [x for x in _mentions(st) if x[1] != to]
                if f:
                    sub = f[0][1:]  # the first person named in a sentence is usually its subject
                    break
            if sub is None and who:
                sub = (who[-1], kinds[who[-1]])
        if sub is None:  # a reply: to whoever the last speech was said to
            s["how"] = "reply"
            if said_to and said_to[-1] and said_to[-1] != who[-1]:
                sub = (said_to[-1], kinds.get(said_to[-1], "person"))
            elif who and any(w != who[-1] for w in who):
                other = next(w for w in reversed(who) if w != who[-1])
                sub = (other, kinds[other])
            elif who and who[-1] != "buddha":
                sub = ("buddha", "buddha")
            else:
                sub = ("the_other", "person") if who else ("buddha", "buddha")
        s["role"] = sub[0]
        kinds.setdefault(sub[0], sub[1])
        if kinds[sub[0]] == "person" and sub[1] != "person":
            kinds[sub[0]] = sub[1]
        if to:
            for _, r, k in _mentions(cue[-250:]):
                kinds.setdefault(r, k)
        said_to.append(to if to != sub[0] else None)
        if s["how"] == "reply":
            said_to[-1] = who[-1] if who else None
        who.append(sub[0])
    for s in out:
        s["type"] = kinds[s["role"]]
    return out


def chars_by_role(root: dict, roles: list[str]) -> Counter:
    c, depth, n = Counter(), 0, 0
    for text in root.values():
        speaking = roles[n - 1] if depth > 0 else None
        for ch in text:
            if ch == "“":
                if depth == 0:
                    n += 1
                    speaking = speaking or roles[n - 1]
                depth += 1
            elif ch == "”":
                depth -= 1
        c[speaking or "narrator"] += len(text)
    return c


def group(share: Counter, kinds: dict) -> str:
    total = sum(v for k, v in share.items() if k != "narrator") or 1
    others = [k for k in share if k not in ("narrator", "buddha", "mendicants") and share[k] > 0]
    big_others = [k for k in others if share[k] / total > 0.03]
    if share.get("buddha", 0) / total < 0.25:
        return "disciples"
    if not big_others:
        return "monologue"
    if len(big_others) == 1:
        return "dialogue"
    return "several"


def survey(nikaya: str, count: int) -> dict:
    data = {}
    for n in range(1, count + 1):
        s = f"{nikaya}{n}"
        root = _fetch_json(f"{BILARA_RAW}/root/pli/ms/sutta/{nikaya}/{s}_root-pli-ms.json",
                           CACHE_DIR / "bilara" / f"{s}_root-pli-ms.json")
        en = _fetch_json(f"{BILARA_RAW}/translation/en/sujato/sutta/{nikaya}/{s}_translation-en-sujato.json",
                         CACHE_DIR / "bilara" / f"{s}_translation-en-sujato.json")
        sp = speeches(root, en)
        roles = [x["role"] for x in sp]
        kinds = {}
        for x in sp:
            kinds.setdefault(x["role"], None)
        share = chars_by_role(root, roles) if sp else Counter({"narrator": 1})
        title = root.get(f"{s}:0.2", s).strip()
        data[s] = {"title": title, "speeches": sp, "share": dict(share), "group": group(share, kinds)}
    return data


def _types(data) -> dict:
    """Character type of each role id: the most common type it was given, other than "person"."""
    t = {}
    for d in data.values():
        for x in d["speeches"]:
            t.setdefault(x["role"], Counter())[x["type"]] += 1
    return {k: next((ty for ty, _ in c.most_common() if ty != "person"), "person") for k, c in t.items()}


def _to_check(d) -> list[str]:
    """Speeches whose speaker is least sure: "he said" with several people about, or a reply
    when more than two people talk."""
    people = {x["role"] for x in d["speeches"] if x["role"] != "mendicants"}
    return [x["scid"] for x in d["speeches"]
            if x["how"] == "pronoun" or (x["how"] == "reply" and len(people) > 2)]


def write_casts(data, types, overwrite: bool = False):
    chars_path = CASTS_DIR / "_characters.json"
    chars = json.loads(chars_path.read_text()) if chars_path.exists() else {}
    counts = Counter(x["role"] for d in data.values() for x in d["speeches"])
    suttas = defaultdict(set)
    for name, d in data.items():
        for x in d["speeches"]:
            suttas[x["role"]].add(name)
    for role, kind in sorted(types.items()):
        if role not in ROLE_TYPES and not role.startswith("the_"):
            c = chars.setdefault(role, {})
            c.setdefault("type", kind)
            c["suttas"] = sorted(suttas[role], key=lambda x: int(re.sub(r"\D", "", x)))
    chars_path.write_text(json.dumps(dict(sorted(chars.items())), ensure_ascii=False, indent=1) + "\n")
    made = 0
    for s, d in data.items():
        p = CASTS_DIR / f"{s}.json"
        if p.exists() and (not overwrite or not json.loads(p.read_text()).get("draft")):
            continue  # never replace a cast file someone has checked
        unsure = _to_check(d)
        cfg = {"sutta": s, "title": f"{d['title']} ({s.upper()[:2]} {s[2:]})", "album": "Majjhima Nikāya",
               "draft": True, "group": d["group"],
               "speeches": [x["role"] for x in d["speeches"]],
               "check": unsure,
               "cast": {}, "roles": {}, "chapters": []}
        p.write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        made += 1
    return made


def report(nikaya: str, data, types) -> str:
    groups = defaultdict(list)
    for s, d in data.items():
        groups[d["group"]].append(s)
    lines = [f"# Who speaks in each sutta ({nikaya.upper()})", "",
             "Made by `python -m sutta_audio.survey`. Speakers are guessed from the English narration "
             "before each speech, so check a sutta before rendering it. \"To check\" counts the speeches "
             "whose speaker is least sure (\"he said\" with several people about, or a reply when more "
             "than two people talk); each draft cast file lists them under \"check\".", ""]
    names = {"monologue": "The Buddha alone (the mendicants may answer briefly)",
             "dialogue": "The Buddha and one other person",
             "disciples": "Disciples or others do most of the talking",
             "several": "The Buddha and two or more others"}
    for g in ("monologue", "dialogue", "disciples", "several"):
        ss = groups.get(g, [])
        lines += [f"## {names[g]}: {len(ss)} suttas", ""]
        if g == "monologue":
            lines += [", ".join(f"{s.upper()} {data[s]['title']}" for s in ss), ""]
            continue
        by_partner = defaultdict(list)
        for s in ss:
            share = data[s]["share"]
            people = sorted((k for k in share if k not in ("narrator", "buddha", "mendicants")),
                            key=lambda k: -share[k])
            key = people[0] if g == "dialogue" and people else ", ".join(people[:4])
            by_partner[key if g != "dialogue" else types.get(key, "person")].append((s, people))
        first = "Partner type | " if g == "dialogue" else ""
        lines += [f"| {first}Sutta | Title | Speakers besides the Buddha (most first) | To check |",
                  "|---" * (5 if first else 4) + "|"]
        for key in sorted(by_partner):
            for s, people in by_partner[key]:
                unsure = len(_to_check(data[s]))
                ppl = ", ".join(f"{p} ({types.get(p, '?')})" for p in people[:5])
                col = f"{key} | " if first else ""
                lines.append(f"| {col}{s.upper()} | {data[s]['title']} | {ppl} | {unsure} of {len(data[s]['speeches'])} |")
        lines.append("")
    kinds = Counter(types[r] for r in types if r not in ROLE_TYPES)
    lines += ["## Character types", "",
              "A voice per type in `casts/_defaults.json` covers every character of that type at once; "
              "`casts/_characters.json` can give a recurring character (Sāriputta, Ānanda, King Pasenadi) "
              "a voice of their own.", "",
              ", ".join(f"{k}: {v}" for k, v in kinds.most_common()), ""]
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("nikaya", choices=["mn"])
    ap.add_argument("--overwrite", action="store_true", help="replace draft cast files that exist")
    a = ap.parse_args()
    data = survey(a.nikaya, {"mn": 152}[a.nikaya])
    types = _types(data)
    (CACHE_DIR / f"survey_{a.nikaya}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    made = write_casts(data, types, a.overwrite)
    out = REPO_ROOT / "docs" / f"speakers-{a.nikaya}.md"
    out.write_text(report(a.nikaya, data, types), encoding="utf-8")
    print(f"{out.name}; {made} new cast files", Counter(d["group"] for d in data.values()))
