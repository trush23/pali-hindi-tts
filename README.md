# pali-hindi-tts

Text-to-speech for Buddhist suttas in **Pali** and their **Hindi** translations.

**Listen to the finished audiobooks:** [sutta-audio.github.io](https://sutta-audio.github.io)

## Goal

A typical sutta opens with a narrator ("Evaṃ me sutaṃ…" / "ऐसा मैंने सुना…") and then moves into a dialogue,
usually between two people: the Buddha or a senior disciple, and an interlocutor.

1. **Working model:** read a sutta (Pali and/or Hindi) aloud with a single good-quality voice.
2. **Multi-voice:** segment the text into narrator and speakers, and give each participant a distinct voice.

## Approach

Built in Python, with Jupyter notebooks for experiments. Models with open weights and open texts only:

- **Voices:** Indic-Speak, Indic Parler-TTS and SYSPIN, chosen in blind listening tests, with OpenVoice v2 to
  give one voice's sound to another voice's pronunciation.
- **Text:** the Pali root text from SuttaCentral's bilara-data, by segment ID, and the Hindi and Gujarati
  translations by Trush from the same place. The Gujarati voices are still to be chosen.

Audio is made ahead of time, one sutta at a time, not on request: about 15 minutes of work per minute of audio on an
M3 Pro Mac, or about 6.5 on a Colab T4 GPU.

## Status

- `docs/tts-survey.md`: survey of voices, texts and the test plan.
- `listening_test/` + `notebooks/pali_voice_listening_test.ipynb`: blind MOS test of candidate voices for Pali (see [listening_test/README.md](listening_test/README.md)).
- `sutta_audio/`: the full-sutta pipeline, which turns a whole sutta into one audiobook file with a voice for each speaker (below).

## Full-sutta audiobooks (`sutta_audio/`)

```bash
conda activate palitts
python -m sutta_audio mn4 --plan     # who reads each segment
python -m sutta_audio mn4            # render what is new or changed, then build output/mn4_pli.m4b
```

Unattended on the Mac (keeps it awake, resumes when run again, and logs to `logs/mn46.log`, which
ends with `FINISHED` or `STOPPED EARLY`; a stop also shows a Mac notification):

```bash
sutta_audio/overnight.sh mn46
sutta_audio/overnight.sh status mn46   # running, finished, or stopped (also when the job just vanished)
```

Indic-Speak sometimes crashes partway through a long sutta. To restart by itself after each crash, up to 12 times
or the number given:

```bash
sutta_audio/autoresume.sh mn46 20
```

If a run adds no clip, it makes the next Indic-Speak Buddha piece once on its own with new seeds, and gives up if that
fails too. Both scripts expect conda in `/opt/anaconda3`; set `PALI_PY` and `PALI_INDIC_PY` to use other Pythons.

How it works:

1. **Text.** Every segment of the Pali root text comes from SuttaCentral's
   [bilara-data](https://github.com/suttacentral/bilara-data), by segment ID (`mn4:1.2`).
2. **Speakers.** Text outside double quotes is the narrator's. Each quotation is one speech, and
   `sutta_audio/casts/<sutta>.json` lists who gives each speech, in order. Single quotes (speech
   inside a speech) stay with the speaker. `roles` in that file overrides single segments.
3. **Rendering.** Spellings from the listening tests (ññ read as न्य, ळ kept). Segments longer than
   about 15 s are split at punctuation, because Parler stops at about 30 s. Each chunk is checked for
   skipped words and pauses inside words (`listening_test/check_words.py`) and made again, up to six
   tries, if a word looks wrong. Indic-Speak takes are also made again when they run far slower than
   that voice usually speaks (under 75% of the median pace of its saved clips, pieces of 8 letters or
   more: a held sound or a loop). Long lists whose items end alike ("sāṇānipi dhāreti, masāṇānipi
   dhāreti, ...") and lines of repeated pairs ("kusalo māradheyyassa kusalo amāradheyyassa, ...") are
   made in short pieces, each checked for an item said twice. If words are still missing after six
   tries, the line is made again in two halves joined by a short pause. `"auto_split": false` in a
   cast file keeps a sutta's older, longer pieces; `"pieces"` cuts a line by hand. `even_pace` speeds
   a slow line up by at most 15%. Raw clips are cached in `cache/sutta/raw/<voice>/` and made again only
   when their text or voice changes. Each backend runs in its own conda env, at the same time.
4. **Segments.** The chunks of a segment are joined, slowed and pitch-shifted as the cast says,
   and leveled into one clip per segment, cached under a hash of its inputs in `cache/sutta/clips/`.
5. **Audiobook.** The segment clips are joined with pauses (longer between speakers, paragraphs
   and chapters) into `output/<sutta>_pli.m4b`: AAC at 48 kbps mono, with chapter markers from
   `chapters` in the cast file. `output/<sutta>_pli.json` gives each segment's start and end time,
   speaker, voice and text (for following along or highlighting later), and any word the check still
   doubted after six tries.

### The cast file

Each sutta has its own `sutta_audio/casts/<sutta>.json`. `cast` gives every speaker a voice and how it
should sound. MN 4 holds the approved cast:

```json
"cast": {
 "narrator": {"voice": "parler_kannada_suresh_prompt_deep", "speed": 0.85},
 "buddha":   {"voice": "parler_sanskrit_aryan", "speed": 0.85},
 "brahmin":  {"voice": "parler_kannada_suresh", "speed": 0.75,
              "prompt": "{name}, an elderly man with a deep, aged voice, speaks slowly, gently and calmly at a low pitch. ..."}
}
```

| Key | Meaning |
|---|---|
| `voice` | a voice id; `python -m sutta_audio --voices` lists them |
| `speed` | 1.0 = as the model made it; default 0.85 |
| `semitones` | pitch; -2 is two semitones lower |
| `formants` | below 1 sounds darker and older (0.93 is a good start); 1 = unchanged |
| `convert_to` | a second voice id: keeps the first voice's pronunciation and puts the second one's sound on it (OpenVoice) |
| `treble` | dB added above 3 kHz, for a crisper sound; 0 = unchanged |
| `even_pace` | true: lines much slower or faster than the speaker's usual pace are sped up or slowed down (up to 25% faster, 15% slower) |
| `split` (top level, a list of segment ids) | segments a voice keeps cutting short, rendered in pieces of about 60 characters |
| `prompt` | Parler voices only: a description that replaces the voice's own; `{name}` is the speaker's name. Hit and miss, so listen before you keep it |
| `lines` | speed of single segments, e.g. `{"mn4:2.3": 0.9}` |

Characters a sutta's cast does not name get their voice from two shared files:

- `casts/_characters.json`: every character found in the Majjhima, with the suttas they speak in.
  The important disciples (`"important": true`: Sāriputta, Ānanda, Moggallāna, Mahākaccāna, Anuruddha…)
  are meant to get a voice of their own: add `"voice"` and it is used in every sutta. Anyone else can
  be set apart with `speed`, `semitones` or `formants`, or `variant` (which of the type's voices).
- `casts/_defaults.json`: a voice per character type. A type can list a few voices (brahmin, wanderer,
  monk); characters of that type in one sutta take them in turn.

Speed, pitch and formants are applied after rendering, so changing them only reprocesses the
segments (seconds). A new voice or prompt renders that speaker's segments again. Nothing else is
redone.

### Hindi and Gujarati translations

The same pipeline reads the Hindi (`hi`) and Gujarati (`gu`) translations in bilara-data:

```bash
python -m sutta_audio mn2 --lang hi --plan            # who reads each segment, as the voice will read it
python -m sutta_audio mn2 --lang hi                   # output/mn2_hi.m4b
SUTTA_LANG=hi sutta_audio/autoresume.sh mn2           # unattended; logs/mn2_hi.log
python -m sutta_audio.voice_test --lang hi            # blind listening page for choosing voices
python -m sutta_audio.voice_test --lang hi --test maya   # follow-up page, Maya voices (env: palitts-maya)
python -m sutta_audio.sample mn3 --lang hi                # short sample of a sutta with its whole cast
```

- **Text.** The newest translation is fetched from GitHub on every run; only changed lines are made again. A sutta
  with more than five untranslated segments stops with a message (`--allow-partial` makes it anyway).
- **Speakers** are copied from the Pali by segment ID, because the translations have too few quote marks to tell. Where
  one segment holds both speech and narration, the translation's own quote marks say where to change voice.
- **Reading.** Numbers become words, dashes and "…" become pauses, and two typing slips that a voice would misread are
  repaired: the Gujarati digit ૨ typed for the letter ર, and a visarga typed for a colon. See `sutta_audio/lang.py`.
- **Voices** are separate from the Pali cast: `casts/<lang>/_defaults.json` (by type of character),
  `casts/<lang>/_characters.json` and, for a single sutta, `casts/<lang>/<sutta>.json`. The Hindi ones come
  from Trush's blind ratings (`results/hindi_voices.csv`); the Gujarati ones are not chosen yet.
- **Word check.** The `uroman` package spells the text in Latin letters for the aligner (in all three envs).

Text tests: `python -m pytest tests`.

## License

The code, cast files and documents are under the [MIT license](LICENSE). The voice models, libraries and texts keep
their own terms, and two of them matter for reuse: the word check uses a non-commercial model, and offering Indic-Speak
to others as a service can need its makers' approval. See [docs/licenses-and-credits.md](docs/licenses-and-credits.md).
