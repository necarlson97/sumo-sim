# Bebebese recording sheet: spectator

173 items in 37 rows (about 5 min).

How to read it:

- Mono WAV, 44.1 or 48 kHz, close mic (~20 cm), a quiet dry room, one input level for every
  file of this voice (set it on the loudest section first, so nothing clips).
- Start each file with **3 s of silence** (room tone).
- Each row left to right, **one item a beat with a clear gap (~0.6 s)** between them.
- **About 2 s of silence between rows.** Each section (## heading) is its own file; if you
  flub a row, just record that section again.
- Keep the pitch level within an effort (no question or statement intonation), except where
  the row says low / high. Pitch is set again at synthesis; what matters is the vowel colour.
- `!` is a vowel cut short with a catch in the throat, `-hh` a breath out after it,
  `n` a hum at the end (lips open). `oo` as in *food*, `ee` as in *feet*, `ah` as in *father*.

Save each section as `assets/sounds/voices/recordings/spectator/<section>.wav`
(`plain.wav`, ...), then check and cut them (it says which rows it couldn't match):

```powershell
.venv-voice\Scripts\python.exe scripts\sound_tool.py bonemes split spectator
```

## plain

*chatter, a neighbour talking: ordinary, a bit quick*  →  `spectator/plain.wav`

- **vowels, held steady:** `ah (held 2 s, steady)` · `eh (held 2 s, steady)` · `ee (held 2 s, steady)` · `oh (held 2 s, steady)` · `oo (held 2 s, steady)`
- **vowels held, LOW in your range:** `ah (low)` · `eh (low)` · `ee (low)` · `oh (low)` · `oo (low)`
- **vowels held, HIGH in your range:** `ah (high)` · `eh (high)` · `ee (high)` · `oh (high)` · `oo (high)`
- **bare vowel, hard start (take 1):** `ah` · `eh` · `ee` · `oh` · `oo`
- **B- syllables (take 1):** `bah` · `beh` · `bee` · `boh` · `boo`
- **D- syllables (take 1):** `dah` · `deh` · `dee` · `doh` · `doo`
- **G- syllables (take 1):** `gah` · `geh` · `gee` · `goh` · `goo`
- **H- syllables (take 1):** `hah` · `heh` · `hee` · `hoh` · `hoo`
- **N- syllables (take 1):** `nah` · `neh` · `nee` · `noh` · `noo`
- **bare vowel, hard start (take 2):** `ah` · `eh` · `ee` · `oh` · `oo`
- **B- syllables (take 2):** `bah` · `beh` · `bee` · `boh` · `boo`
- **D- syllables (take 2):** `dah` · `deh` · `dee` · `doh` · `doo`
- **G- syllables (take 2):** `gah` · `geh` · `gee` · `goh` · `goo`
- **H- syllables (take 2):** `hah` · `heh` · `hee` · `hoh` · `hoo`
- **N- syllables (take 2):** `nah` · `neh` · `nee` · `noh` · `noo`
- **endings: clipped short with a catch:** `ah!` · `eh!` · `ee!` · `oh!` · `oo!`
- **endings: with a breath out after:** `ah-hh` · `eh-hh` · `ee-hh` · `oh-hh` · `oo-hh`
- **endings: ending in a hum:** `ahn` · `ehn` · `een` · `ohn` · `oon`

## cheer

*shouting a cheer, open and loud*  →  `spectator/cheer.wav`

- **vowels, held steady:** `ah (held 2 s, steady)` · `eh (held 2 s, steady)` · `ee (held 2 s, steady)` · `oh (held 2 s, steady)` · `oo (held 2 s, steady)`
- **bare vowel, hard start:** `ah` · `eh` · `ee` · `oh` · `oo`
- **B- syllables:** `bah` · `beh` · `bee` · `boh` · `boo`
- **D- syllables:** `dah` · `deh` · `dee` · `doh` · `doo`
- **G- syllables:** `gah` · `geh` · `gee` · `goh` · `goo`
- **H- syllables:** `hah` · `heh` · `hee` · `hoh` · `hoo`
- **N- syllables:** `nah` · `neh` · `nee` · `noh` · `noo`
- **endings: clipped short with a catch:** `ah!` · `eh!` · `ee!` · `oh!` · `oo!`
- **endings: with a breath out after:** `ah-hh` · `eh-hh` · `ee-hh` · `oh-hh` · `oo-hh`
- **endings: ending in a hum:** `ahn` · `ehn` · `een` · `ohn` · `oon`

## gasp

*a gasp: breathed IN on the vowel, short*  →  `spectator/gasp.wav`

- **vowels, held steady:** `ah (held 2 s, steady)` · `eh (held 2 s, steady)` · `ee (held 2 s, steady)` · `oh (held 2 s, steady)` · `oo (held 2 s, steady)`
- **vowels, short:** `ah` · `eh` · `ee` · `oh` · `oo`
- **vowels, short (second take):** `ah` · `eh` · `ee` · `oh` · `oo`

## ooh

*an impressed ooh / aah: held, sliding down at the end*  →  `spectator/ooh.wav`

- **vowels, held steady:** `ah (held 2 s, steady)` · `eh (held 2 s, steady)` · `ee (held 2 s, steady)` · `oh (held 2 s, steady)` · `oo (held 2 s, steady)`
- **vowels, short:** `ah` · `eh` · `ee` · `oh` · `oo`
- **vowels, short (second take):** `ah` · `eh` · `ee` · `oh` · `oo`

## strings

*connected strings in the plain voice: the joins between syllables*  →  `spectator/strings.wav`

- **string BA-NE-DO-GI (connected, one breath):** `bah-neh-doh-gee`
- **string HA-NA-BO (connected, one breath):** `hah-nah-boh`
- **string O-GE-DA-NI (connected, one breath):** `oh-geh-dah-nee`
