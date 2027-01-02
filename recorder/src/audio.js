// Sound handling with no page code: silence trimming, loudness, WAV, zip. Samples are Int16Array, mono.
const SuttaAudio = (() => {
  // Finds where speech starts and ends, and how loud it is. Clicks (shorter than 60 ms) don't count as speech.
  function analyse(pcm, rate) {
    const n = Math.round(rate * 0.02), frames = Math.floor(pcm.length / n), rms = new Float32Array(frames);
    let peak = 0;
    for (let f = 0; f < frames; f++) {
      let sum = 0;
      for (let i = f * n; i < (f + 1) * n; i++) { const x = pcm[i] / 32768; sum += x * x; if (x > peak) peak = x; else if (-x > peak) peak = -x; }
      rms[f] = Math.sqrt(sum / n);
    }
    const sorted = Float32Array.from(rms).sort();
    const floor = sorted[Math.floor(frames * 0.1)] || 0, loud = sorted[Math.floor(frames * 0.95)] || 0;
    const limit = Math.min(Math.max(floor * 3, loud * 0.04, 0.0015), loud * 0.5);
    let first = -1, last = -1, run = 0;
    for (let f = 0; f < frames; f++) {
      run = rms[f] > limit ? run + 1 : 0;
      if (run >= 3) { if (first < 0) first = f - 2; last = f; }
    }
    if (first < 0 || loud < 0.002) return { start: 0, end: pcm.length, level: 0, peak };
    let sum = 0, count = 0;
    for (let f = first; f <= last; f++) if (rms[f] > limit) { sum += rms[f] ** 2; count++; }
    return {
      start: Math.max(0, first * n - Math.round(rate * 0.15)),
      end: Math.min(pcm.length, (last + 1) * n + Math.round(rate * 0.25)),
      level: Math.sqrt(sum / count), peak,
    };
  }

  // One gain per take: towards the median loudness, by at most a factor of 2, and never past the peak limit.
  function gains(takes, even) {
    const levels = takes.map(t => t.level).filter(Boolean).sort((a, b) => a - b);
    const mid = levels[levels.length >> 1] || 0;
    const g = takes.map(t => even && t.level ? Math.min(2, Math.max(0.5, mid / t.level)) : 1);
    if (!even) return g;
    const top = Math.max(...takes.map((t, i) => t.peak * g[i]), 1e-4);
    const all = Math.min(0.89 / top, 8);
    return g.map(x => x * all);
  }

  function wavHeader(samples, rate) {
    const v = new DataView(new ArrayBuffer(44)), put = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
    put(0, 'RIFF'); v.setUint32(4, 36 + samples * 2, true); put(8, 'WAVEfmt '); v.setUint32(16, 16, true);
    v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true); put(36, 'data'); v.setUint32(40, samples * 2, true);
    return v.buffer;
  }

  const TABLE = Uint32Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xEDB88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
  const crc32 = b => { let c = ~0; for (let i = 0; i < b.length; i++) c = TABLE[(c ^ b[i]) & 255] ^ (c >>> 8); return ~c >>> 0; };

  // files: [{name, data: Uint8Array}] -> Blob. Stored, not compressed: audio gains nothing from it.
  function zip(files) {
    const parts = [], dir = []; let at = 0;
    for (const { name, data } of files) {
      const nm = new TextEncoder().encode(name), crc = crc32(data), h = new DataView(new ArrayBuffer(30)), c = new DataView(new ArrayBuffer(46));
      const common = (v, o) => { v.setUint16(o, 20, true); v.setUint16(o + 2, 0x800, true); v.setUint16(o + 4, 0, true); v.setUint16(o + 6, 0, true); v.setUint16(o + 8, 0x21, true); v.setUint32(o + 10, crc, true); v.setUint32(o + 14, data.length, true); v.setUint32(o + 18, data.length, true); v.setUint16(o + 22, nm.length, true); };
      h.setUint32(0, 0x04034b50, true); common(h, 4);
      c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); common(c, 6); c.setUint32(42, at, true);
      parts.push(h.buffer, nm, data); dir.push(c.buffer, nm);
      at += 30 + nm.length + data.length;
    }
    const size = dir.reduce((s, x) => s + x.byteLength, 0), e = new DataView(new ArrayBuffer(22));
    e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, size, true); e.setUint32(16, at, true);
    return new Blob([...parts, ...dir, e.buffer], { type: 'application/zip' });
  }
  return { analyse, gains, wavHeader, zip };
})();
