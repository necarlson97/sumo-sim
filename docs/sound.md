# Sound

Status (2026-12-08): the manifest, the tooling and all four families exist (chiptune and acoustic
synthesised, realistic and cartoon from Freesound), and the replay viewer plays them
(`godot_viewer/replay_sound.gd`, below). Voices started (bonemes, below). Not yet: voice playback, venue reverb and props,
embedded viewers. This doc is the catalog of every replay moment that could make a sound,
the clip ids they map to, the tooling, and the playback rules.

## Plan in brief

- **Families.** `assets/sounds/<family>/<clip_id>_<n>.ogg`: realistic, cartoon, chiptune, acoustic. Every
  family uses the same clip ids and n numbers the variants. `assets/sounds/clips.json` is the manifest: each
  clip's role, one-shot or loop, target length, attack and decay, loudness, and variant count. A family missing
  a clip falls back to the default family, and the coverage report names the gap. A viewer key cycles the
  families, the way V cycles venues.
- **Tooling** (`scripts/sound_tool.py`): split at onsets, trim to attack, fade tails, normalise loudness,
  match the manifest's targets, fetch from Freesound, report (waveform and spectrogram sheet, coverage), and
  generators for the synthesised families (an sfxr port for chiptune, modal synthesis for wood).
- **Voices.** Every in-world voice (wrestlers, the gyoji, spectators) is bebebese built from
  **bonemes** (below), in every family; no human words are played in the world, the gyoji's calls
  included ("Hakkeyoi" is HA GE O I). Python bakes a bank per voice: every wrestler (personality
  semitones and rate, pitch from height and weight, as in interviews) and the gyoji. Each utterance is a
  WAV plus a mouth track, cached. The viewer plays them and drives `face.mouth_override` from the track,
  as `interview.gd` does.
- **Credits.** `assets/sounds/<family>/credits.json`: source URL, author and licence per file.

## Tooling (built 2026-12-08)

`sound/` (package) and `scripts/sound_tool.py`, run with `.venv-voice` (numpy, scipy, requests;
ffmpeg on PATH reads and writes every format):

```powershell
.venv-voice\Scripts\python.exe scripts\sound_tool.py report
```

- `report`: the coverage table (clip × family, variants present / wanted) and
  `runs/sound/audition.html`, every variant of every clip with a play button, its envelope drawn,
  length, attack and loudness; ringed where it misses the manifest. Space over a row plays it across
  the families in turn, V over a cell plays its variants. Open it in a browser straight from disk.
- `check [FAMILY]`: every file off its manifest entry. `analyse FILE...`: measure any audio.
- `gen chiptune|acoustic [--only ids] [--seed S] [--keep]`: the synthesised families.
  `sound/chip.py` is an sfxr-style chip synth (square / triangle / clocked-noise voices, slides,
  arpeggios, crushed to 11 kHz 6 bit); `sound/modal.py` is modal synthesis (wood block, mokugyo,
  hyoshigi bar, taiko membrane with its pitch glide, singing bowl, temple bell, bamboo, chimes,
  log / slit drum, claves, castanets, tabla dayan and bayan (its pitch bent up), each struck by a
  mallet click) plus granular noise (shakers, straw, cloth) and a guiro scrape. Since 2026-12-09 the
  acoustic family voices the ground in dry wood only (foot a muffled log, hand claves, knee a temple
  block, body a big slit drum, the win the slit drum low under a clave, out a woodblock's two tones,
  the gyoji's step one soft castanet; the bales stay straw), and takes recordings for blows, as body
  percussion (slap a hand clap, fist a chest thump, body a thigh slap, head a finger snap, light a
  skin pat, clash a body slap, foul the chest thump under a generated bowl note) and for joints past
  their stops (knuckle cracks), from Freesound (`sound/queries.json` "acoustic", picks by hand; CC0 /
  CC-BY, credits.json). Snaps and slaps are peaky, so several land 4-7 dB under their loudness target.
  Tried and set aside: taiko membranes for the ground (cluttered), tabla strokes for blows (the
  objects stay in modal.py; an udu is kept in mind for something subtle later).
  `runs/sound/acoustic_review.html` compares.
  Each has `RECIPES[clip_id](rng)`; variants are seeded by (seed, family, clip, n), so reruns
  repeat. Neither covers the voices or the venue beds; the crowd is `sound/crowd.py`'s (below).
- `fetch QUERY [--n] [--licence cc0,by] [--min-dur] [--max-dur]`: Freesound search, previews
  and their credits into `runs/sound/fetch/<query>/`. Needs a key in `$FREESOUND_KEY` or
  `sound/.freesound_key` (gitignored).
- `source realistic|cartoon [--only ids] [--redo] [--refresh]` (`sound/source.py`): every clip in
  `sound/queries.json` searched on Freesound (CC0 / CC-BY; each query once, cached in
  `runs/sound/fetch/`), each hit cut into candidates (single sounds for a one-shot, a steady middle
  stretch for a loop), ranked by what can be measured (length and attack against the manifest, no
  clipping, a one-shot that falls quiet, a loop that holds steady, then the search's rank and
  downloads), and the best put as variants, one per source file first. Every candidate is kept in
  `runs/sound/candidates/<family>/<clip>/` and shown on `runs/sound/candidates_<family>.html`;
  `pick FAMILY CLIP K [--variant N]` swaps one in. Clips already full are skipped without `--redo`,
  so hand picks survive a rerun. Clips with no queries for a family fall back to the default one.
- `split FILE OUTDIR`: a recording of several sounds cut at its silences (credits follow).
  `trim FILE OUT`.
- `put FAMILY CLIP FILE... [--from S --to S]`: makes files to the manifest (trimmed to onset and
  tail, cut to the longest length, loops crossfaded seamless, normalised) and adds them as the
  clip's next variants, credited from the fetch / split folder's meta.json or `--author / --licence
  / --url`.

Loudness is BS.1770 (K-weighted). A one-shot's is its loudest block as long as the sound itself
(0.1–0.4 s), so short slaps and long thumps compare fairly; a loop's is integrated. Normalising
keeps the sample peak under −1 dBFS, taking up to 6 dB off a recording's sharpest transients with a
look-ahead limiter (`audio.limit`); past that the clip lands short of its target. Attack is
onset (−40 dB) to within 6 dB of the peak; length runs onset to the −50 dB tail.

## Voices: bonemes (started 2026-12-08)

A **boneme** is bebebese's crude stand-in for a phoneme; the **bonetic set** (`sound/bonetics.py`):
vowels A E I O U, onsets - B D G H N (a hard glottal start, lips, tongue, back, breath, nose), endings
- K H N (open, clipped with a catch, a breath tail, a hum). A syllable is onset + vowel (+ ending);
mouths follow from the units (`bonetics.mouths`), so no Rhubarb.

- **Recording.** The user reads one sheet per voice, `docs/voice_sheets/{wrestler,gyoji,spectator}.md`
  (`sound_tool.py bonemes sheets` rewrites them from `bonetics.EFFORTS` / `STRINGS`): each effort
  (wrestler plain / strain / shout / breath; gyoji plain / call / cry; spectator plain / cheer / gasp /
  ooh) a file, `assets/sounds/voices/recordings/<voice>/<effort>.wav`, plus `strings.wav` (connected
  strings, for the joins). Rows are read one item a beat with ~2 s between rows; `bonemes split [VOICE]`
  cuts each file by its silences into `assets/sounds/voices/bonemes/<voice>/<effort>/<unit>_<take>.wav`,
  checking every row's count (a bad row is reported and skipped: re-record that section). Tested on a
  synthetic section; not yet on a real reading.
- **Families** (`sound/bebe.py`): `Bank(voice, effort)` loads the bonemes (falling back to plain),
  `utter(bank, units)` joins syllables with short crossfades, `dress(x, family, voice, f0)`:
  - realistic: the recording repitched to the voice's f0 with its formants kept (`formant.repitch`);
  - cartoon / acoustic: an instrument's sustained note (`assets/sounds/voices/carriers/<name>_<hz>.wav`,
    VSCO 2 CE samples, CC0, `credits.json`) read at a varying rate to follow the recording's own
    intonation (`bebe.contour`, `bend`), wearing the recording's spectral envelope
    (`formant.envelope_transfer`, `AMOUNT` per family: 0.35 cartoon and acoustic, 0.45 chiptune since 2026-12-08, down from 0.85 / 0.75 / 1.0, which sounded like speech; the instrument should stay dominant). Cartoon: wrestler trombone, gyoji trumpet, crowd
    horn (a trombone stands in until a French horn is found); acoustic: cello, oboe, flute (`INSTRUMENT`; the spectators had violins until 2026-12-14);
  - chiptune: Q*bert's way (a speech chip fed random phonemes): a pulse wave in coarse pitch steps, its
    duty set by the vowel (`DUTY`), wearing the envelope, crushed to 11 kHz 6 bit by `chip.crush_volume`:
    filtered under 5 kHz before the hold (unfiltered, the pulse's harmonics folded back as a hiss between
    its own) and its loudness carried by a 4-bit volume register with the waveform crushed at full scale
    (rounding the quiet parts directly was the rest of the hiss). Harmonics-to-noise at 2-5 kHz: 3.0 dB
    with plain `crush`, 9.4 dB now, 11.6 uncrushed.
- **Formants** (`sound/formant.py`): LPC formant tracking (`formant_track`, `mean_formants`: right on a
  real speaker's five vowels; unreliable below ~120 Hz f0 and on instruments' dense spectra, so treat
  `vowel_likeness` as a hint), cepstral envelopes (lifter 140: parts F1 from F2, harmonics kept out under
  ~300 Hz f0; floored 60 dB down and reshaping capped at ~43 dB, or a pulse's empty bins blow it up),
  `envelope_transfer`, `vowel_filter` (a textbook vowel's envelope), `formant_shift`, `repitch`,
  `time_stretch`. `sound_tool.py bonemes vowel FILE...` prints F1 / F2 and the likeness.
- **Demo** (`bonemes demo`, `sound/voice_demo.py`): a stand-in bank faked from one speaker's held vowels
  (marcgascon7, CC0, in `runs/sound/voice_demo/src/`), a few strings per voice in every family:
  `runs/sound/voice_demo/voices.html` (the clean carriers, a strength sweep 0 to 0.85 per voice and family, every string at the strength in use). Spectrograms show the vowel bands carried onto every carrier.
- **Baked voices** (built 2026-12-09, `sound/voices.py`, `sound_tool.py voices bake [--families] [--only]
  [--procs 12]`, ~2 min for all): every utterance as a RECIPE (`WRESTLER`, `GYOJI`: boneme units, effort,
  syllable length, a pitch shape start / middle / end in semitones, dB), 3 variants, per family, for each
  wrestler pitch band (`BANDS`: 80 to 202 Hz, 2 semitones apart, folders `w<hz>`) and the gyoji (`GYOJI_HZ`
  230): `assets/sounds/voices/baked/<family>/<voice>/<utt>_<n>.ogg` (1284 files, 13 MB) and `index.json`
  (bands, variants, lengths, mouth tracks per `role/utt_n`, the same in every family and band, and each
  roster wrestler's pitch from interview.py `pitch_of`). Bonemes come from the voice's bank, else the
  stand-in (`assets/sounds/voices/bonemes/_standin/plain`, voice_demo.py's faked bank); an effort the
  bank lacks is put on by `effort_fx` (shout bright and pressed, strain squeezed with a tremble, breath
  mostly air, call bright, cry a vibrato), an ending by `ending_fx` (K cut short, H a breath tail, N a
  hum). Re-bake after the recordings land. Not yet: a personality's speaking rate (utterances are a
  syllable or few), formant shift for body size, spectators' voices (the crowd is still its clips).
- **In the viewer** (`replay_sound.gd` `_plan_voices`, derived from the replay, so old replays speak too):
  wrestlers: the kiai `hah` just before the clash, `oof` / `ug` (`ow` / `eh` on the head) for blows taken
  from `HIT_VOICE` 800 N, `hn` / `hup` on their strikes, `uh` / `oof` on body thuds from `FALL_VOICE`
  2.5 kN, `nngh` through drives, `haa` while stamina is under 0.1, and after the result the winner's
  short `hah` and the loser's `huff`; the gyoji (dohyo replays): `hakkeyoi` 0.45 s before the clash,
  `nokotta` every 0.8 s while a pelvis is by the bales or someone drives, `yoi_hakkeyoi` after 1.5 s of a
  close, still stalemate (every 2.5 s), `hansoku` after a kinjite strike, then `shobu_ari` (bouts: meta
  "winner") or `shobu_atta` (training). One utterance per speaker at a time (`_resolve_turns`: a higher
  priority cuts the speaker off, else it's dropped). A player rides each head; the mouth tracks become
  each face's `mouth_spans` (the gyoji's replace its seeded talking), so the mouths move whether the
  sound is on or not, in stills too. Since 2026-12-14: only half the wrestlers' reactions are voiced
  (`GRUNT_KEEP`; the kiai and the after-result lines always), every utterance's pitch moves up to a
  semitone either way (`VOICE_JITTER`), and the gyoji's repeats (nokotta, yoi hakkeyoi) are spaced
  0.7-1.6 x their period at random (`_spread`). The gyoji's calls have six takes each, written as
  bebebese text in `sound/voices.py` `TAKES` ("NO~ | GO DA": `~` held x1.6, `~~` x2.3, `.` clipped
  x0.75, `|` a breath), so their timing varies from call to call. `--sound-log` lists the voices and each speaker's band. Checked
  2026-12-09: the gyoji's nokotta stand 10-13 dB over the bed in a `--write-movie` render, and the
  faces' mouth art follows the tracks (ai, tween, e, o through hakkeyoi). Not yet: `matta` (no trigger),
  the gyoji's `ow` when knocked, the shikiri calls.

- **Lines** (the interview, the announcer without a recording; 2026-12-09): `announce/voices.py`
  `BebebeseVoice` keeps its timing (a syllable per vowel group, word and punctuation gaps, a question's
  rise) but each word becomes boneme units (`sound/speech.py units_of`: the consonant before each vowel
  group the onset, the group's first vowel, the word's last consonant an ending), rendered from the bank
  like the viewer's voices, one WAV per family (`Take.families`; `Take.audio` is the default family's),
  mouths from the units (`speech.mouth_track`, shared with voices.py). `role` picks the instruments:
  "wrestler" for the interviewee, "gyoji" (the default) for the announcer, who has the gyoji's body.
  The training `.venv` has no scipy, so it renders through `.venv-voice` (`python -m sound.speech JOB`);
  without either, the old sine blips, with a warning. interview.json carries `audio_families` (line and
  question), timeline clips `files`; `interview.tscn` and `announcer.tscn` play the one `--sound-family=`
  names, else the default (realistic). Cached by text, pitch, rate, role and `speech.VERSION`.

- **The crowd as bebebese** (in use since 2026-12-14, every family; `sound/crowd.py`, `sound_tool.py crowd [--families]
  [--only murmur,cheer_tachiai,gasp_edge,ooh_thud,roar_win] [--procs 4]`): every crowd clip layered from
  spectator voices like a film's walla, in every family. A pool of 24 single utterances per family and
  kind (chat, cheer, gasp, ooh, roar; from the spectator bank, else the stand-in; each its own pitch,
  95-240 Hz, and vocal tract, a formant shift 0.85-1.2, so one speaker reads as many), dressed like the
  wrestlers' voices, then layered: low 5, medium 14, high 34 people (the murmur's talkers a third of that)
  at their own onsets, levels and slight pitch bends, made to the manifest. Written to
  `runs/sound/crowd_bebe/<family>/` (`index.html` compares) and, with `--install` (or `--install-only`), into
  the families' folders, the clips they replace moved to `runs/sound/crowd_replaced/<family>/` (realistic's
  Freesound crowd, chiptune's generated one). Acoustic's spectators are flutes (VSCO 2 CE, CC0, bent down
  from C4). `crowd.knocked` stays a recording. If it sits too loud: `replay_sound.gd` `CROWD_DB` (reactions),
  `MURMUR_DB` (the bed). The win roar's attack measures 120-170 ms against "quick".
  Run with few processes while training runs: 12 ran the machine out of memory.

## Playback on the replay clock

Godot's `AudioStreamPlayer(3D).pitch_scale` changes speed and pitch together (resampling).
`Engine.time_scale` does not touch audio. `AudioServer.playback_speed_scale` exists but is global, so it
would also slow the announcer's own voice; we use per-player `pitch_scale` instead. The replay clock is
`replay_viewer.gd` `play_time += delta * speed` (`speed` 0.05–8, +/- keys); embedded hosts write
`play_time` themselves.

- **One-shots** fire when the playhead crosses their time going forward: `prev_t < t_ev <= t` and
  `0 < t - prev_t < 0.25` s. A jump (scrub drag, restart, load) or going backwards fires nothing and re-arms
  everything after the playhead. ← / → frame steps fire what they cross, so stepping through a moment can
  audit its sounds.
- **Speed.** Every replay player gets `pitch_scale = speed`: slow motion drops in pitch (it reads as
  cinematic) and voices stay on their mouth tracks for free. A switch can instead hold pitch with
  `AudioEffectPitchShift` (1/speed) on the replay bus, if that sounds wrong. Below ~0.2x: voices and
  ambience beds keep `pitch_scale` 1 (beds) or are muted (voices), since a 5x-stretched voice is mud.
  Speed changes retune what is already playing.
- **Pause.** In-flight players get `stream_paused`. Loops hold. Resuming carries on.
- **Beds** (the venue's ambience, the crowd's murmur; at -6 / -9 dB since 2026-12-14, half what they were)
  run on the replay clock too: each loop's position is a fixed offset plus the playhead, so a scrub or
  restart seeks them, a pause (or the clock standing at the end) holds them, and the speed retunes them.
- **Loops** (slides, grip strain, drive, ambience) read their level from the clock each frame and play at
  that gain and pitch. They never fire.
- **Seek drift.** Long clips (gyoji calls, utterances, the whale's blow) are re-seeked when they drift more
  than 0.12 s from the clock, as `announcer_director.gd` `_sync_audio` does.
- **Determinism.** The variant and the small random pitch jitter are hashed from (event kind, index),
  so a replay sounds the same every time it is played.
- **Budget.** Each source (a wrestler's hands, their feet, their voice, the gyoji, a crowd section) has a
  polyphony cap and a minimum spacing between triggers. Below a force floor nothing plays: a bout logs
  dozens of ripples and thuds.
- **Silent contexts.** `--shot` stills (planned for the mouths, never played), and every replay-grid cell except the hovered or full-window one
  (`SubViewport.audio_listener_enable_3d`). `--write-movie` captures the mix.
- **Spatial.** `AudioStreamPlayer3D` pools. The listener sits on the camera, possibly pulled partway
  toward the ring so far views don't go quiet. Each venue sets a reverb bus through an Area3D.

## In the viewer (`replay_sound.gd`)

A child of the standalone replay viewer (not stills, not embedded viewers). `plan()` runs in
`replay_viewer.gd _build` and lays out, from the replay and the icons' derived events:

- one-shots: the clash, hand strikes (slap / fist, foul), impacts not by a hand (body / head; a
  hand's head blow adds the head's crack 6 dB down), light pats (ripples, one a wrestler per 0.15 s,
  none within 0.1 s of a blow on that body), thuds by part (foot / hand / knee / body), steps out,
  parts onto the bales (recorded since 2026-12-09: events "bales", each new contact of a part with a
  ring bale, its peak force and closing speed, from `BALE_FORCE` 150 N, one a part per 0.4 s; older
  replays derive it: a low foot crossing into the band −0.12..+0.25 m of the ring), grips
  taken (belt or skin) / slipping / released / torn, joint limits ≥ 5 J, the win touch, knocks,
  lifts, hooks, drill verdicts, and the crowd's cheer, edge gasps, oohs at hard falls and the win
  roar (only while a crowd sits);
- loops by level: foot slides (load × speed), belt holds (grip force), drives (push N), dazes;
- beds: the venue's (`venue.<id>`, else `venue.bare`) and the crowd's murmur.

The crowd's clips (murmur, cheer, gasp, ooh, roar) come in tiers by the heads seated
(`crowd.gd head_count()`, shimpan left out): `<id>.low` under 40, `.medium` 40–299, `.high` 300 and
up (`TIERS`; Throne Hall seats 9 / 46 / 92 at 10 / 50 / 100%, Caldera Hall 78 / 388 / 776), each
tier also a few dB louder (−6 / −2 / 0). None plays with nobody or only the shimpan seated. A
family missing a tier plays its nearest. The tier is read as each sound plays, so the A key's
crowd setting carries straight through (the murmur switches over).

Force maps to −18..0 dB over a per-clip range (`RANGE`), log scaled; below its floor a sound is
silent. One-shots come from a 32-player pool (oldest cut off), loops from 10. Playback follows the
rules above. Sound starts off: `M`, or the "M sound" button beside the venue's under the progress
bar, cycles off → acoustic → chiptune → realistic → cartoon (clips.json `families`) → off;
`--sound-family=NAME` starts on one, `--sound=0` leaves it out, `--sound-volume=DB`, `--sound-log`
(prints the plan and crowd tier changes). To hear a replay offline:
`--write-movie F:\abs\out.avi --fixed-fps 30 --quit-after FRAMES` before `--path`, then ffmpeg.

## Catalog

Key: **R** recorded in the replay, **D** derived by the viewer now, **H** needs a small hook (state exists but
no event is exposed), **N** new (nothing records it).
Kind: **1** one-shot, **L** loop driven by a level.
"Where" is the 3D emitter.

### Blows and body contact

| clip id | when | drives it | where | kind | src | notes |
|---|---|---|---|---|---|---|
| `hit.clash` | the tachiai: first impact with `by` set and peak ≥ 1000 N | peak N | midpoint of the struck points | 1 | D `event_icons.clash_t` | the biggest hit of most bouts |
| `hit.slap` | `hand_strikes` with `fist` false | `smack` N, `speed` m/s | `at` | 1 | R `events[].hand_strikes` | from 200 N over average; the open-hand tsuppari |
| `hit.fist` | `hand_strikes` with `fist` true | smack | `at` | 1 | R | a separate clip, since a fist reads differently |
| `hit.foul` | `hand_strikes` with `kinjite` set (fist to head ≥ 800 N) | — | `at` | 1 | R / D `_add_foul` | plus the gyoji, see below |
| `hit.body` | `impacts` with `with` not a hand (head, chest, shoulder…) | peak, region | body + `local` | 1 | R `events[].impacts` | from 500 N |
| `hit.head` | `impacts` with region `head` | peak | head + `local` | 1 | R | layered over `hit.body`/`slap` |
| `hit.light` | `ripples` not part of an impact | smack 40–500 N | body + `local` | 1 | R `events[].ripples` | soft pats and leans. Probably too dense: one per source per 0.15 s at most |
| `hit.daze` | head impact ≥ 800 N | 800–3200 N | over the head | L | D daze icon | cartoon birds or bells, family-specific; realistic: none |
| `hit.knock` | head impact with drain ≥ 0.8 | — | head | 1 | D `_add_knock` | cartoon bonk / bell |
| `head.jolt` | `signals.head` | lin m/s², ang rad/s² | head | 1 | R | probably unneeded: the hit already sounds |
| `joint.limit` | `signals.limit`, energy ≥ ~5 J | energy J | the joint | 1 | R | a creak or crack; 15 J is an injury and gets a louder one |
| `push.drive` | a `motion` drive span (drive > 0.25 m/s, push > 60 N, the other backing) | push N, drive m/s | between the chests | L | D `_add_drives` | feet scuffing plus body strain under a push-out |
| `push.lean` | `motion.push` without drive (a chest-to-chest lean) | push N | between the chests | L | R motion rows | a low creak of bodies; family-dependent, maybe silent |

### Ground and feet

| clip id | when | drives it | where | kind | src | notes |
|---|---|---|---|---|---|---|
| `thud.foot` | `thuds` part foot_* | smack | `at` | 1 | R `events[].thuds` | footfalls and stomps; from 150 N over average. Light ones (< ~300 N) as quiet steps or nothing |
| `thud.hand` | `thuds` part hand_* | smack | `at` | 1 | R | hands slapping the clay (the shikiri touch too) |
| `thud.knee` | `thuds` part knee / shin | smack | `at` | 1 | R | |
| `thud.body` | `thuds` on pelvis / torso / head | smack | `at` | 1 | R | falls; dust from 2 kN, ring from 8 kN |
| `thud.win` | the bout-ending touch | its thud's smack, else fixed | `at` | 1 | D `win_touch` | a ringing accent in every family, even for a light touch |
| `step.out` | `touches` kind `out` | — | `at` | 1 | R `events[].touches` | a foot down outside the ring; usually the win touch too |
| `slide.foot` | foot slide spans | load × speed (clean < 0.06, full 1.2) | the sole's leading edge | L | D `_add_foot_slides` / R head `slides` | scraping on clay |
| `step.bale` | a foot on the tawara (the straw bales) | foot load | the foot | 1 | **N** | the bales are excluded from `touches`; derive from frames (foot within the bale band) or record from `is_ring_bale` contact. Straw crunch at the edge sells a near escape |
| `lift.up` / `lift.land` | lift span start / end | — | lifted pelvis | 1 | D `_add_lifts` | `lift.land` usually coincides with foot thuds; maybe only `lift.up` |
| `leg.hook` | trip / hook span start | leg force | the hooking ankle | 1 | D `_add_trips` | |

### Grips and the mawashi

| clip id | when | drives it | where | kind | src | notes |
|---|---|---|---|---|---|---|
| `grip.take.belt` | `grips` row body −1 → held, held body is a pelvis | — | the hand | 1 | D from R rows | cloth grab / slap on the belt |
| `grip.take.skin` | the same, held on skin | — | the hand | 1 | D | |
| `grip.strain` | while held | grip `force` 0..1 | the hand | L | R rows | cloth creak under load. Belt holds only |
| `grip.slip` | `slip_mm` above a few mm in a frame | slip_mm | the hand | 1 | R rows | squeak / cloth rasp |
| `grip.release` | `grip_ends` why `release` | — | the hand | 1 | R `events[].grip_ends` | soft |
| `grip.break` | `grip_ends` why `break` | — | the hand | 1 | R / D pop icon | torn away: a pop |
| `sagari.tear` | a tassel torn off | — | the tassel | 1 | **H** `sagari.gd _step` | needs a tear-time list. The sim isn't recorded ahead: fire it live as it happens |
| `sagari.clack` | tassels hitting each other or a leg | closing speed | the tassel | 1 | **H** `_collide_tassels` | stiff sagari only; may be too fussy |

### Wrestler voices (bebebese utterances, with mouth tracks)

Utterance bank per voice: `uh`, `ug`, `eh`, `oof`, `hn`, `hup`, `nngh` (held strain), `hah` (a shout),
`haa` (pant), `ow`, `huff` (exhale). Each is a few variants. One utterance per mouth at a time,
higher priority interrupts. The emitter is the head plus a mouth offset.

| clip id | when | drives it | src | notes |
|---|---|---|---|---|
| `voice.kiai` (`hah`) | the tachiai, just before `clash_t` | — | D | the charge's shout; both wrestlers |
| `voice.hit_taken` (`oof`, `ug`) | impact taken on torso ≥ ~800 N | peak | R impacts | replaces face.gd's "gritted" mouth timing |
| `voice.hit_head` (`ow`, `eh`) | head impact ≥ 800 N | peak | R | |
| `voice.strike` (`hn`, `hup`) | own `faces.strikes` times (struck or grabbed) | — | R `faces[].strikes` | rate-limited (0.5 s); face.gd already opens "o_shout" here |
| `voice.strain` (`nngh`) | effort above ~0.6 for > 0.4 s, or a lift / a drive | `faces.effort`, `reach` limb effort | R | held, rising with effort |
| `voice.fall` (`uh`, `oof`) | own body thud or `touches` kind down | smack | R | |
| `voice.breath` (`huff`) | exhale peaks | rate from stamina | D `breath.gd` | quiet; only when nothing else is speaking |
| `voice.pant` (`haa`) | stamina < 0.1 | stamina | R `faces.stamina` | face.gd's "wavy" mouth span |
| `voice.win` (`hah`, short) / `voice.lose` (`ug`, sigh) | after `result.t` | personality | R result + meta | quiet. The showman might crow, the stoic stays silent: per personality |

### The gyoji

The gyoji's mouth today is a seeded "open" every 1–2 s while the bout is on, then "o_shout" for
0.8 s from `result.t` (`gyoji.gd` `_build_face`). The calls replace those with real timing and the bank's
mouth tracks. Emitter: the gyoji's head (its sim is recorded ahead, so the position is known).

| clip id | when | logic (new, viewer-derived so old replays get it) |
|---|---|---|
| `gyoji.hakkeyoi` | the charge | at `clash_t` (or the first contact if there is no clash), starting ~0.3 s before |
| `gyoji.nokotta` | someone survives under pressure | during edge alert spans and drive spans, "nokotta, nokotta" every ~0.7 s; stops when the span ends |
| `gyoji.yoi_hakkeyoi` | a stalemate | both holding (`grips` rows) with little drive (< 0.1 m/s) for > 1.5 s; then every ~2.5 s while it lasts. "eh" variant as a tail |
| `gyoji.shobu_ari` | a bout decided | at `result.t` + ~0.15 s (the point pose's delay) |
| `gyoji.shobu_atta` | training episode end | at `result.t` in training replays (no `meta.winner`); pass and fail alike |
| `gyoji.matta` | false start | no trigger yet. Bank only |
| `gyoji.hansoku` (optional) | a foul (kinjite) | at the foul strike |
| `gyoji.knocked` (`ow`) | knocked over | gyoji `snap.knocked` flip | 
| `gyoji.step` | footfalls | **H**: `_phase` crosses 0 / π; needs storing in the snap. Quiet; maybe skip |
| `gunbai.drop` | the gunbai landing after a knock | **H**: its free body's first floor contact |

Real gyoji also call "kamaete" and "te wo tsuite" during the shikiri, if the shikiri ever gets played out.

### The crowd (venues with `crowd_mode`)

| clip id | when | drives it | where | kind | src |
|---|---|---|---|---|---|
| `crowd.murmur` | always | head count (crowd setting) | a few emitters round the stands | L | — |
| `crowd.cheer_tachiai` | `clash_t` | share cheering | each section, delayed by the wave (20 m/s) | 1 | D `_plan_reactions` |
| `crowd.gasp_edge` | an edge cue (pelvis within 0.5 m of the bales) | — | the slice toward the edge | 1 | D `_find_edges` |
| `crowd.ooh_thud` | a hard body thud (≥ ~4 kN) | smack | the stands | 1 | R thuds | **N** reaction, sound only |
| `crowd.roar_win` | the win wave | — | each section by its wave delay | 1 | D win wave |
| `crowd.knocked` | a spectator hit by a wrestler | knock | that spectator | 1 | D `pp["touch"]` / `point_body.knock` |
| `crowd.yelp` | the same, their voice | — | their head | 1 | D |

Spectator-on-spectator knocks aren't logged (**H**), and are probably not needed.

### Bout and training markers

| clip id | when | src | notes |
|---|---|---|---|
| `bout.start` | replay start in a honbasho bout | meta basho/day | hyoshigi clap; optional |
| `drill.pass` / `drill.fail` | `result.t`, training replays | D `_add_verdict` | non-spatial UI sound; quiet |
| `drill.timeout` | truncated / stalled result | D `_add_timeout` | |
| `drill.helped` | the helped thumbs | D | maybe silent |
| `hold.assist` | assist / press / control overlays | R `assist.level`, `press.force` | probably silent: these are training overlays |

### Venue ambience

Each venue: a non-spatial bed (quiet, under −30 LUFS-ish) plus a few positioned emitters on its parts, and
its reverb bus. Reactions hang off `venue.plan(data, win, thuds)`, which every part already gets.

| venue | bed | emitters | reactive |
|---|---|---|---|
| bare dohyo | quiet room tone | — | — |
| Throne Hall (`royal_bloods`) | large hall, wood, murmur | taiko (an occasional low beat before the bout) | fusa tassels swish on hard thuds (`tsuriyane.gd`) |
| Caldera Hall (`volcanics`) | stadium murmur, wind over the oculus, distant rumble | fire pits crackle (`fire_pit.gd`), spot truss hum | ash puffs: none; a far rumble on the win? |
| Tide Hall (`oceaneers`) | open sea, light wind | water lapping at each raft (`float_deck.gd`), rope and fender creaks | the whale's blow at `win.t` and its dive splash (`whale.gd`) |
| Sunstone Hall (`ancient_lizards`) | forest: birds, leaves | tōrō flames, a stream? | leaves rustle on stirs (`forest_kit.gd plan_stirs`) |
| Lantern Hall (`lost_spirits`) | night: crickets, a little wind | incense, tōrō flames | a distant temple bell on the win? moths and fireflies: silent |
| Cyclone Hall (`wind_walkers`) | high wind, gusting | hearth fires in the pavilions, cairn flags | hawk cries at their flap bursts (`hawks.gd`), twisters' whoosh as they pass near |
| Prism Hall (`angular_solids`) | dome interior hum, muffled lawn outside | aquarium bubbles and filter (`aquarium.gd`), barrel fires, broadcast camera servo (from its `_path` angular speed) | the mobile's prisms tinkle on hard thuds (`prism_mobile.gd`) |

## Gaps and hooks

Not recorded or not exposed, in rough order of value:

1. **Bale contact** (`step.bale`). Derivable in the viewer from the frames (a foot over the bale band with
   load), or recorded in Python from `is_ring_bale` contacts as a new `events[].bales` list. The viewer route
   works for old replays.
2. **Grip onset events.** Derivable from the per-frame `grips` rows (body −1 → held); no recording needed.
3. **Gyoji call times.** Viewer-derived (above). `gyoji.gd` `_build_face` becomes their consumer for the mouth.
4. **Sagari tears.** A tear list in `sagari.gd`, fired live (its sim is not recorded ahead).
5. **Gyoji footfalls and the gunbai's landing.** Add to the gyoji's snap; low value.
6. **Matta.** Needs a false-start rule in the sumo stage first.

Everything else in the catalog is in the replay or derived already. Velocities are not stored, but the
frames difference at 0.02 s if a whoosh (a fast swing that misses) is ever wanted.
