# Sutta audio site

A single static page. `suttas.json` holds the titles and descriptions, `template.html` the page, and
`build.py` puts them together with the files in `audio/`.

```bash
python site/build.py --add output/mn45_pli.m4b   # copy a finished audiobook in and rebuild
```

- A sutta appears once its audio is in `audio/`. To add a new one, first give it an entry in `suttas.json`.
- Audio files are not committed here; they belong in the public site repo.
- All links are relative, so the site can move to another address. `audio_base` in `suttas.json`
  points the players at another host if the audio outgrows GitHub Pages (1 GB per site).
- `credits_html` in `suttas.json` replaces the draft notice in the footer.
- To preview, use a server that supports byte ranges (`npx serve site`). Python's `http.server` does
  not, so skipping and chapters do nothing there.
- Font: Andika (SIL Open Font License, `fonts/LICENSE.txt`), made for easy reading and with every Pali letter.
