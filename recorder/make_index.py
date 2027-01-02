"""Write src/index.json, the list of suttas the menus show, from a bilara-data checkout.

    git clone --depth 1 --branch published https://github.com/suttacentral/bilara-data
    python make_index.py path/to/bilara-data

Only file names and titles are kept. The text itself is fetched from GitHub when a sutta is opened.
"""
import json, re, sys
from pathlib import Path

ROOT = Path(sys.argv[1]) / "root/pli/ms/sutta"
BOOKS = [("dn", "DN", "Dīgha Nikāya"), ("mn", "MN", "Majjhima Nikāya"), ("sn", "SN", "Saṁyutta Nikāya"),
         ("an", "AN", "Aṅguttara Nikāya"), ("kn/kp", "Kp", "Khuddakapāṭha"), ("kn/dhp", "Dhp", "Dhammapada"),
         ("kn/ud", "Ud", "Udāna"), ("kn/iti", "Iti", "Itivuttaka"), ("kn/snp", "Snp", "Suttanipāta"),
         ("kn/vv", "Vv", "Vimānavatthu"), ("kn/pv", "Pv", "Petavatthu"), ("kn/thag", "Thag", "Theragāthā"),
         ("kn/thig", "Thig", "Therīgāthā"), ("kn/tha-ap", "Tha Ap", "Therāpadāna"), ("kn/thi-ap", "Thi Ap", "Therīapadāna"),
         ("kn/bv", "Bv", "Buddhavaṁsa"), ("kn/cp", "Cp", "Cariyāpiṭaka"), ("kn/ja", "Ja", "Jātaka"),
         ("kn/mnd", "Mnd", "Mahāniddesa"), ("kn/cnd", "Cnd", "Cūḷaniddesa"), ("kn/ps", "Ps", "Paṭisambhidāmagga"),
         ("kn/ne", "Ne", "Nettippakaraṇa"), ("kn/pe", "Pe", "Peṭakopadesa"), ("kn/mil", "Mil", "Milindapañha")]
natural = lambda s: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]


def title(path):
    text = json.loads(path.read_text(encoding="utf-8"))
    first = next(iter(text)).split(":")[0]
    heads = [v.strip() for k, v in text.items() if re.fullmatch(re.escape(first) + r":0\.\d+", k) and v.strip() and not v.startswith("Namo")]
    name = heads[-1] if len(heads) > 1 else ""
    if re.fullmatch(r"(dhp|an|sn).*\d-\d+", path.name.split("_")[0]) and len(heads) > 1:
        name = next((h for h in heads if re.search("vagga|peyyāla", h)), name)   # a file holding many short suttas
    return re.sub(r"^\d+\. ", "", name)


books = []
for folder, code, name in BOOKS:
    items = []
    for f in sorted((ROOT / folder).rglob("*.json"), key=lambda f: natural(f.name)):
        uid = f.name.split("_")[0]
        items.append([uid[len(folder.split("/")[-1]):], str(f.parent.relative_to(ROOT / folder)).replace(".", ""), title(f)])
    books.append({"code": code, "name": name, "dir": folder, "items": items})
    print(code, len(items), items[0], items[-1])
out = Path(__file__).parent / "src/index.json"
out.write_text(json.dumps(books, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(out, out.stat().st_size)
