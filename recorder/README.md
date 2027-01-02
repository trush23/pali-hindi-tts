# Sutta recorder

A one-page web app for reading suttas aloud: pick a language, a book and a sutta, and the text appears one
bilara segment at a time, like a teleprompter. Each segment is recorded separately, with as many takes as you like.

- **Text:** fetched from the `published` branch of SuttaCentral's bilara-data whenever a sutta is opened. Only the menus
  (`src/index.json`, made by `make_index.py`) are stored here. All books of the Sutta Piṭaka in bilara-data are listed.
- **Languages:** the Pali, or any translation in bilara-data (23 languages when the menus were last made). The menus mark
  which suttas are translated; for the chosen sutta the page asks GitHub which translations exist now and how many lines
  each covers. Files by translators already in the menus for that book, or by any translator of a language with one or
  two translators, are found even if newer than the menus; otherwise run `make_index.py` again.
- **Scripts (Pali only):** Roman, Devanagari, Gujarati, Kannada, Telugu, Malayalam, Sinhala, Thai, Burmese, Khmer (`src/scripts.js`).
  `test_scripts.py` compares them with Aksharamukha. Known differences: a + i/u across words in a compound stays two
  vowels here; Sinhala uses short e and o, as printed Pali does; Thai puts เ and โ before the last letter of a cluster
  inside a word.
- **Recordings:** stay in the browser (IndexedDB) until saved as one file, or as a zip with one file per segment named
  like `mn4_1.2.mp3` (`mn4_1.2_hi-trush.mp3` for a translation). Each text's recordings are kept separately. MP3 is 96 kbps mono; WAV is uncompressed.

`python build.py` joins `src/` and `vendor/` into `index.html`. That file works when opened from disk in Chrome, or from
any https address. Phones need the https address, because they only allow the microphone there.

`vendor/lamejs.iife.js` is @breezystack/lamejs 1.2.7 (LGPL, see `vendor/lamejs-LICENSE.txt`), unmodified.
