"""Text of the translations: python -m pytest tests (env: palitts, with uroman). Needs no voice models."""
import pytest

from sutta_audio import lang as L
from sutta_audio import text as T
from sutta_audio.render import known_voices


@pytest.mark.parametrize("code, raw, said", [
    ("hi", "मज्झिम निकाय ४ ", "मज्झिम निकाय चार।"),
    ("hi", "४.१. अवरोधों के तौर पर\xa0धर्मसिद्धांतो का अवलोकन ", "चार, एक। अवरोधों के तौर पर धर्मसिद्धांतो का अवलोकन।"),
    ("hi", "१.१ सांस", "एक, एक। सांस।"),
    ("hi", "ऐसा मैंने सुना—", "ऐसा मैंने सुना।"),
    ("hi", "जाणुस्सोणि ने कहाः ", "जाणुस्सोणि ने कहा।"),
    ("hi", "‘यह दुःख है’, ऐसे", "यह दुःख है, ऐसे।"),
    ("hi", "चार सिद्धियां … पांच", "चार सिद्धियां, पांच।"),
    ("hi", "…", ""),
    ("gu", "વિહા૨ કરી અ૨હંત", "વિહાર કરી અરહંત."),  # the digit 2 typed for the letter ra
    ("gu", "મજ્જ઼િમ નિકાય ૧૧૮ ", "મજ્જ઼િમ નિકાય એકસો અઢાર."),
    ("gu", "ભિક્ષુઓ,આ", "ભિક્ષુઓ, આ."),
])
def test_spoken(code, raw, said):
    import unicodedata
    assert L.spoken(raw, code) == unicodedata.normalize("NFC", said)


def test_numbers():
    assert all(len(w) == len(set(w)) == 100 for w in L.NUMBERS.values())
    assert L.number_words(118, "hi") == "एक सौ अठारह"


def test_runs_follow_the_translations_quotes():
    pali = [("“Bhadante”ti ", "mendicants"), ("te bhikkhū paccassosuṁ.", "narrator")]
    assert T.translated_runs(pali, "“भदंत”, भिक्षुओं ने जवाब दिया। ") == [
        ("“भदंत”, ", "mendicants"), ("भिक्षुओं ने जवाब दिया। ", "narrator")]
    assert T.translated_runs(pali, "भदंत, भिक्षुओं ने जवाब दिया।") is None


@pytest.mark.parametrize("code, sutta", [("hi", "mn3"), ("hi", "mn9"), ("gu", "mn4"), ("gu", "mn8")])
def test_whole_sutta(code, sutta, monkeypatch):
    monkeypatch.setenv("SUTTA_LANG", code)
    notes = []
    segs = T.load_sutta(sutta, warn=notes.append)
    assert segs and not notes
    for s in segs:
        assert " ".join(s.chunks).split() == L.spoken(s.raw, code).split()
        assert not any(c.isdigit() or c in "“”‘’…—" for c in "".join(s.chunks))
        for item, chunk in zip(s.items(), s.chunks, strict=True):
            assert item.scripts["Devanagari"] == chunk and len(chunk) <= L.LANGS[code].max_chars + 16
            assert len(item.clean_iast.split()) == len(chunk.split()) and item.clean_iast.isascii()


def test_a_lone_word_is_not_a_piece_of_its_own(monkeypatch):
    monkeypatch.setenv("SUTTA_LANG", "hi")
    seg = next(s for s in T.load_sutta("mn3") if s.scid == "mn3:5.1")
    assert all(len(c) >= 15 for c in seg.chunks)


def test_syspin_reads_only_its_own_script():
    v = known_voices()
    L.check_script(v["syspin_hindi_m"], "hi")
    L.check_script(v["parler_kannada_suresh"], "hi")
    with pytest.raises(ValueError):
        L.check_script(v["syspin_kannada_m"], "hi")
