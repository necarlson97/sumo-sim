# Bebebese recording sheet: wrestler

244 items in 52 rows (about 7 min).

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

Save each section as `assets/sounds/voices/recordings/wrestler/<section>.wav`
(`plain.wav`, ...), then check and cut them (it says which rows it couldn't match):

```powershell
.venv-voice\Scripts\python.exe scripts\sound_tool.py bonemes split wrestler
```

## plain

*speaking voice: deep, relaxed, from the chest (interviews, asides)*  →  `wrestler/plain.wav`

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

## strain

*pressed and tight, as if pushing a car: low, through the teeth (nngh, hn, ug)*  →  `wrestler/strain.wav`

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

## shout

*the tachiai's kiai: loud, short, forceful (hah!, hup!)*  →  `wrestler/shout.wav`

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

## breath

*breathy, half-whispered, out of breath (huff, haa, oof)*  →  `wrestler/breath.wav`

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

## strings

*connected strings in the plain voice: the joins between syllables*  →  `wrestler/strings.wav`

- **string HA-GE-O-I (connected, one breath):** `hah-geh-oh-ee`
- **string BA-DO-GE-NU (connected, one breath):** `bah-doh-geh-noo`
- **string U-GU-K (connected, one breath):** `oo-goo-(catch)`
- **string NA-BI-DA (connected, one breath):** `nah-bee-dah`
