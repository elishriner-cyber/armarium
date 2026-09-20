# Armarium

A monastic library for the books you finish.

*Armarium* is the medieval term for a monastery's book-chest — the cupboard the
house's volumes lived in, and the office of the monk who kept them.

Log a book when you finish it and you get a ceremony: an illuminated drop-cap,
a colophon recording it as the *n*th volume of your armarium, falling gold leaf,
a struck bell — and then the book's spine flies across the screen and takes its
place on the shelf. Spine colour, width and height are derived from the title,
author and page count, so every volume is distinct and stays where you put it.

Live at **<https://elishriner-cyber.github.io/armarium/>**

## What's in it

- **The Lectern** — what you're reading now, with page progress.
- **The Shelves** — every finished volume, sortable by date, title, author,
  thickness, esteem, or hue.
- **Illuminations** — 22 achievements, from *Incipit* (your first volume) to
  *The Deep Well* (25,000 pages).
- **Ranks** — Postulant through Magister Bibliothecae.
- **The Catalogue** — the full register, with your marginalia.
- A yearly rule, light and candlelit themes, and JSON export/import.

Everything is stored in your own browser. Nothing is uploaded, there are no
accounts, and each person who opens the site keeps their own private shelf.

## Running it

It's one self-contained HTML file with no build step and no dependencies.

```bash
python3 -m http.server 8781
```

Then open <http://localhost:8781>.

## Publishing

```bash
./publish.sh
```

Commits and pushes to `main`; GitHub Pages serves the repo root. If you change
`manifest.webmanifest` or anything in `icons/`, bump `CACHE` in `sw.js` first —
`publish.sh` will stop you if you forget.

## The Mac app

The same `index.html` is also wrapped as a native macOS app (Swift +
`WKWebView`), which adds a dock icon, offline use, and an optional daily
reading-hour notification.

```bash
./deploy.sh            # refresh the page inside the bundle
./deploy.sh --swift    # also recompile build/main.swift
./deploy.sh --icon     # also re-render the icon
```

It installs to `~/Desktop/Armarium.app`. Your books live in
`~/Library/WebKit/com.elijahshriner.armarium/`, not in the bundle, so
redeploying never touches them.

The app and the site share one `index.html`. The Mac-only pieces are
feature-detected off the `window.webkit.messageHandlers.armarium` bridge:
without it, export falls back to a browser download and the reading-hour bell
is hidden. The macOS font names come first in each stack, so this machine keeps
Luminari/Iowan/Optima while everyone else gets Cinzel and EB Garamond.

---

*Lege, lege, relege.*
