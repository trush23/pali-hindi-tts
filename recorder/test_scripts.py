"""Compare src/scripts.js with Aksharamukha on every distinct word of a bilara-data checkout.

    pip install aksharamukha
    python test_scripts.py path/to/bilara-data/root/pli/ms/sutta [max words]
"""
import warnings; warnings.filterwarnings("ignore")
import glob, json, random, re, subprocess, sys
from pathlib import Path
from aksharamukha import transliterate

TARGETS = {"deva": "Devanagari", "gujr": "Gujarati", "knda": "Kannada", "telu": "Telugu", "mlym": "Malayalam",
           "sinh": "Sinhala", "thai": "Thai", "mymr": "Burmese", "khmr": "Khmer"}
words = set()
for f in glob.glob(sys.argv[1] + "/**/*.json", recursive=True):
    for v in json.load(open(f, encoding="utf-8")).values():
        words.update(re.findall(r"[^\W\d_]+", re.sub(r"<[^>]+>", "", v).lower()))
words = sorted(w for w in words if not re.search(r"[^aāiīuūeokgṅcjñṭḍṇtdnpbmyrlḷvshṁ]", w))
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 20000
if len(words) > limit:
    words = random.Random(0).sample(words, limit)
js = "const P=require(process.argv[1]),w=JSON.parse(require('fs').readFileSync(0));" \
     "console.log(JSON.stringify(Object.fromEntries(process.argv.slice(2).map(s=>[s,w.map(x=>P.convert(x,s))]))))"
ours = json.loads(subprocess.run(["node", "-e", js, str(Path(__file__).parent / "src/scripts.js"), *TARGETS],
                                 input=json.dumps(words), capture_output=True, text=True, check=True).stdout)
print(len(words), "words")
for sid, name in TARGETS.items():
    ref = transliterate.process("IASTPali", name, "\n".join(words).replace("ṁ", "ṃ")).split("\n")
    bad = [(w, a, b) for w, a, b in zip(words, ours[sid], ref) if a != b]
    print(f"{name:11} {len(bad):6} differ  {bad[:6]}")
