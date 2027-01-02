// Roman Pali (as in bilara-data) to other scripts. Checked against Aksharamukha by test_scripts.py.
const PaliScripts = (() => {
  const CONS = 'k kh g gh ṅ c ch j jh ñ ṭ ṭh ḍ ḍh ṇ t th d dh n p ph b bh m y r l ḷ v s h'.split(' ');
  const VOW = 'a ā i ī u ū e o'.split(' ');
  const CSET = new Set(CONS), VSET = new Set(VOW);
  const zip = (keys, vals) => Object.fromEntries(keys.map((k, i) => [k, vals[i]]));

  // Devanagari, Gujarati, Telugu, Kannada and Malayalam share one layout at different offsets.
  const indic = base => {
    const at = list => list.map(o => String.fromCharCode(base + o));
    return {
      cons: zip(CONS, at([0x15,0x16,0x17,0x18,0x19,0x1A,0x1B,0x1C,0x1D,0x1E,0x1F,0x20,0x21,0x22,0x23,0x24,0x25,0x26,0x27,0x28,0x2A,0x2B,0x2C,0x2D,0x2E,0x2F,0x30,0x32,0x33,0x35,0x38,0x39])),
      ind: zip(VOW, at([0x05,0x06,0x07,0x08,0x09,0x0A,0x0F,0x13])),
      dep: zip(VOW, ['', ...at([0x3E,0x3F,0x40,0x41,0x42,0x47,0x4B])]),
      m: at([0x02])[0], join: at([0x4D])[0],
    };
  };
  const list = (s, n) => { const a = s.split(' '); if (a.length !== n) throw new Error(s); return a; };
  const MAPS = {
    deva: indic(0x900), gujr: indic(0xA80), telu: indic(0xC00), knda: indic(0xC80), mlym: indic(0xD00),
    sinh: {
      cons: zip(CONS, list('ක ඛ ග ඝ ඞ ච ඡ ජ ඣ ඤ ට ඨ ඩ ඪ ණ ත ථ ද ධ න ප ඵ බ භ ම ය ර ල ළ ව ස හ', 32)),
      ind: zip(VOW, list('අ ආ ඉ ඊ උ ඌ එ ඔ', 8)),
      dep: zip(VOW, ['', 'ා', 'ි', 'ී', 'ු', 'ූ', 'ෙ', 'ො']), m: 'ං', join: '්',
    },
    khmr: {
      cons: zip(CONS, list('ក ខ គ ឃ ង ច ឆ ជ ឈ ញ ដ ឋ ឌ ឍ ណ ត ថ ទ ធ ន ប ផ ព ភ ម យ រ ល ឡ វ ស ហ', 32)),
      ind: zip(VOW, list('អ អា ឥ ឦ ឧ ឩ ឯ ឱ', 8)),
      dep: zip(VOW, ['', 'ា', 'ិ', 'ី', 'ុ', 'ូ', 'េ', 'ោ']), m: 'ំ', join: '្',
    },
    mymr: {
      cons: zip(CONS, list('က ခ ဂ ဃ င စ ဆ ဇ ဈ ဉ ဋ ဌ ဍ ဎ ဏ တ ထ ဒ ဓ န ပ ဖ ဗ ဘ မ ယ ရ လ ဠ ဝ သ ဟ', 32)),
      ind: zip(VOW, list('အ အာ ဣ ဤ ဥ ဦ ဧ ဩ', 8)),
      dep: zip(VOW, ['', 'ာ', 'ိ', 'ီ', 'ု', 'ူ', 'ေ', 'ော']), m: 'ံ', join: '္',
    },
    thai: {
      cons: zip(CONS, list('ก ข ค ฆ ง จ ฉ ช ฌ ญ ฏ ฐ ฑ ฒ ณ ต ถ ท ธ น ป ผ พ ภ ม ย ร ล ฬ ว ส ห', 32)),
      dep: zip(VOW, ['', 'า', 'ิ', 'ี', 'ุ', 'ู', 'เ', 'โ']), m: 'ํ', join: 'ฺ',
    },
  };

  const tokens = s => {
    s = s.toLowerCase().replace(/ṃ/g, 'ṁ');
    const out = [];
    for (let i = 0; i < s.length; i++) {
      const two = s.substr(i, 2);
      if (CSET.has(two)) { out.push(two); i++; } else out.push(s[i]);
    }
    return out;
  };

  const cluster = (id, map, cs) => {
    if (tidy[id]) return tidy[id](cs, map);
    if (id !== 'mymr') return cs.map(c => map.cons[c]).join(map.join);
    let out = '';
    for (let i = 0; i < cs.length; i++) {
      const c = cs[i], next = cs[i + 1];
      if (c === 'ñ' && next === 'ñ') { out += (i ? '္' : '') + 'ည'; i++; continue; }
      if (c === 's' && next === 's') { out += 'ဿ'; i++; continue; }
      if (i && c === 'y') out += 'ျ';
      else if (i && c === 'r') out += 'ြ';
      else if (i && c === 'v') out += 'ွ';
      else if (i && c === 'h') out += 'ှ';
      else if (c === 'ṅ' && next) out += 'င်္';                      // kinzi sits over the next letter
      else out += (i && cs[i - 1] !== 'ṅ' ? '္' : '') + map.cons[c];
    }
    return out;
  };

  const TALL = /^(င်္)?(?!င်္)[ခဂငဒပဝ](?!ြ)/;                                    // clusters on these take the tall ā in Burmese
  const VARGA = ['k kh g gh ṅ', 'c ch j jh ñ', 'ṭ ṭh ḍ ḍh ṇ', 't th d dh n', 'p ph b bh m'].map(r => r.split(' '));
  const nasalStop = (a, b) => VARGA.some(r => r[4] === a && r.indexOf(b) >= 0 && r.indexOf(b) < 4);

  const tidy = {
    // Modern Kannada and Telugu spelling writes a nasal before its own stop as the anusvara.
    knda: (cs, map) => cs.map((c, i) => i + 1 < cs.length && nasalStop(c, cs[i + 1]) ? map.m : map.cons[c] + (i + 1 < cs.length ? map.join : '')).join(''),
    sinh: (cs, map) => cs.map((c, i) => (i ? map.join + (c === 'y' || c === 'r' ? '\u200d' : '') : '') + map.cons[c]).join(''),
  };
  tidy.telu = tidy.knda;
  tidy.mlym = (cs, map) => cs.map((c, i) => {
    const n = cs[i + 1];
    return (c === 'ṅ' && /^(kh|gh?)$/.test(n)) || (c === 'm' && /^(ph|bh?)$/.test(n)) ? map.m : map.cons[c] + (n ? map.join : '');
  }).join('');

  function convert(text, id) {
    if (id === 'latn') return text;
    const map = MAPS[id], t = tokens(text);
    let out = '', cs = [];
    const letter = x => CSET.has(x) || VSET.has(x) || x === 'ṁ';
    for (let i = 0; i <= t.length; i++) {
      const c = t[i];
      if (CSET.has(c)) { cs.push(c); continue; }
      if (VSET.has(c)) {
        if (id === 'thai') {
          const start = !letter(t[i - cs.length - 1]);
          const pre = c === 'e' || c === 'o';
          const body = cs.length ? cs : null;
          if (!pre) out += (body ? cluster(id, map, cs) : 'อ') + map.dep[c];
          else if (!body) out += map.dep[c] + 'อ';
          else {                                                     // เ and โ go before the last letter, or a whole word-initial cluster
            const head = start ? [] : cs.slice(0, -1), tail = start ? cs : cs.slice(-1);
            out += head.map(x => map.cons[x] + map.join).join('') + map.dep[c] + cluster(id, map, tail);
          }
        } else if (cs.length) {
          const body = cluster(id, map, cs);
          let v = map.dep[c];
          if (id === 'mymr' && (c === 'ā' || c === 'o') && TALL.test(body)) v = v.replace('ာ', 'ါ');
          out += body + v;
        } else out += map.ind[c];
        cs = [];
        continue;
      }
      if (cs.length) { out += cluster(id, map, cs) + ({ mymr: '်', khmr: '៑' }[id] || map.join); cs = []; }
      if (c === undefined) break;
      if (c === 'ṁ' && t[i - 1] === 'i' && (id === 'thai' || id === 'khmr')) out = out.slice(0, -1) + (id === 'thai' ? 'ึ' : 'ឹ');
      else out += c === 'ṁ' ? map.m : c;
    }
    return out;
  }

  const LIST = [['latn', 'Roman'], ['deva', 'Devanagari (देवनागरी)'], ['gujr', 'Gujarati (ગુજરાતી)'], ['knda', 'Kannada (ಕನ್ನಡ)'],
    ['telu', 'Telugu (తెలుగు)'], ['mlym', 'Malayalam (മലയാളം)'], ['sinh', 'Sinhala (සිංහල)'], ['thai', 'Thai (ไทย)'],
    ['mymr', 'Burmese (မြန်မာ)'], ['khmr', 'Khmer (ខ្មែរ)']];
  return { convert, LIST };
})();
if (typeof module !== 'undefined') module.exports = PaliScripts;
