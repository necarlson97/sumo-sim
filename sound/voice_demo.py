"""Voice demo before any recording: a stand-in bank from one speaker's held vowels (marcgascon7, CC0),
syllables faked (B a lip gap, H whispered, N hummed, G a burst), dressed in every family."""
import glob, numpy as np
from pathlib import Path
from scipy.signal import butter, lfilter
from . import audio, bebe, formant
R = audio.RATE
ROOT = Path(__file__).resolve().parents[1]
demo = ROOT / 'runs' / 'sound' / 'voice_demo'
src = str(demo / 'src') + '/'


def main():
    """Needs runs/sound/voice_demo/src/ (marcgascon7's vowels, CC0) and the carriers."""
    bank_root = demo / 'bank'
    rng = np.random.default_rng(1)
    vow = {}
    for v in 'aeiou':
        x = audio.read(glob.glob(src + f'8777*_{v}_wav.ogg')[0]); x = audio.trim(x)
        n = len(x); vow[v.upper()] = x[int(n * .3):int(n * .3) + int(0.2 * R)]
    def env(n, a=0.012, r=0.05):
        e = np.ones(n); na, nr = int(a * R), int(r * R)
        e[:na] = np.linspace(0, 1, na); e[-nr:] *= np.linspace(1, 0, nr); return e
    d = bank_root / 'demo' / 'plain'; d.mkdir(parents=True, exist_ok=True)
    for f in d.glob('*.wav'): f.unlink()
    b, a = butter(2, 400 / (R / 2))
    for V, s in vow.items():
        base = s * env(len(s))
        audio.write(d / f'{V}_1.wav', base)
        audio.write(d / f'B{V}_1.wav', np.concatenate([np.zeros(int(.03 * R)), s * env(len(s), 0.006)]))
        wh = formant.envelope_transfer(rng.normal(0, 0.3, int(.07 * R)), s[:int(.07 * R)], 1.0) * 0.5
        audio.write(d / f'H{V}_1.wav', np.concatenate([wh * np.linspace(.3, 1, len(wh)), base]))
        hum = lfilter(b, a, s[:int(.06 * R)]) * 1.5
        audio.write(d / f'N{V}_1.wav', np.concatenate([hum, base]))
        burst = lfilter(*butter(2, [800 / (R / 2), 3000 / (R / 2)], 'band'), rng.normal(0, .4, int(.012 * R)))
        audio.write(d / f'G{V}_1.wav', np.concatenate([np.zeros(int(.025 * R)), burst, s * env(len(s), 0.008)]))
        audio.write(d / f'D{V}_1.wav', np.concatenate([np.zeros(int(.02 * R)), burst * 0.5, s * env(len(s), 0.005)]))
    bank = bebe.Bank('demo', 'plain', root=bank_root)
    lines = {
        'wrestler': (110, [['HA', 'GE', 'O', 'I'], ['BA', 'DO', 'GE', 'NU'], ['NA', 'BI', 'DA']]),
        'gyoji': (240, [['NO', 'GO', 'DA', 'NO', 'GO', 'DA'], ['HA', 'GE', 'O', 'I'], ['HO', 'BU', 'A', 'DA']]),
        'spectator': (160, [['HA', 'NA', 'BO'], ['BA', 'NE', 'DO', 'GI']]),
    }
    fams = ['realistic', 'cartoon', 'acoustic', 'chiptune']
    sweep = [0.0, 0.15, 0.25, 0.35, 0.5, 0.85]
    out = demo / 'out'; out.mkdir(exist_ok=True)
    for f in out.glob('*.ogg'):
        f.unlink()
    def put(name, y):
        p = out / f'{name}.ogg'; audio.write(p, audio.normalise(y, -20.0)[0]); return p.name
    # the clean sources: each carrier as recorded, and the chip's pulse at each voice's pitch
    clean = []
    for fam, who in bebe.INSTRUMENT.items():
        for voice, inst in who.items():
            note, nf0 = bebe.load_carrier(inst)
            clean.append((fam, voice, f'{inst} ({nf0:.0f} Hz), as recorded', put(f'clean_{fam}_{voice}', note[:int(2.5 * R)])))
    for voice, (f0, _) in lines.items():
        n = int(1.5 * R)
        y = bebe.pulse(np.full(n, f0), np.full(n, 0.5)) * env(n, 0.01, 0.1)
        from .chip import crush
        clean.append(('chiptune', voice, f'pulse at {f0} Hz, crushed', put(f'clean_chiptune_{voice}', crush(y, 11025.0, 6))))
    rows, sweeps = [], []
    for voice, (f0, strings) in lines.items():
        for k, units in enumerate(strings):
            x, times = bebe.utter(bank, units, syll=0.17)
            x = np.concatenate([np.zeros(int(.1 * R)), x, np.zeros(int(.15 * R))])
            times = [(a + .1, b + .1) for a, b in times]
            name = f"{voice}_{'-'.join(units)}"
            cells = [put(f'{name}_{fam}', bebe.dress(x, fam, voice, f0, units, times)) for fam in fams]
            rows.append((voice, '-'.join(units), f0, cells, put(f'{name}_source', x)))
            if k == 0:
                for fam in fams[1:]:
                    sweeps.append((voice, fam, '-'.join(units),
                                   [put(f'{name}_{fam}_amt{int(a * 100):02d}',
                                        bebe.dress(x, fam, voice, f0, units, times, amount=a)) for a in sweep]))
            print(name)
    hiss = []
    for voice, (f0, strings) in lines.items():
        units = strings[0]
        x, times = bebe.utter(bank, units, syll=0.17)
        x = np.concatenate([np.zeros(int(.1 * R)), x, np.zeros(int(.15 * R))])
        times = [(a + .1, b + .1) for a, b in times]
        name = f"{voice}_{'-'.join(units)}"
        bebe.dress.old_crush = True
        before = put(f'{name}_chiptune_oldcrush', bebe.dress(x, 'chiptune', voice, f0, units, times))
        bebe.dress.old_crush = False
        hiss.append((voice, '-'.join(units), before, f'{name}_chiptune.ogg'))
    au = lambda f: f'<audio controls preload=none src="out/{f}"></audio>'
    html = ['<meta charset=utf-8><title>bebebese voice demo</title><style>body{font:14px sans-serif;margin:2em}'
            'td,th{padding:4px 10px;text-align:left}audio{width:170px}th.now{background:#ffe9a8}</style>',
            '<h2>Bebebese voices: stand-in bank (one speaker&#39;s vowels, syllables faked)</h2>',
            '<p>Formanting strength now: ' + ', '.join(f'{k} {v}' for k, v in bebe.AMOUNT.items()) +
            ' (was cartoon 0.85, acoustic 0.75, chiptune 1.0). 0 is the instrument alone, playing only the '
            'syllables&#39; rhythm and loudness; 1 is the full vowel envelope.</p>',
            '<h3>Clean sources</h3><table><tr><th>family</th><th>voice</th><th>source</th><th></th></tr>']
    html += [f'<tr><td>{fam}</td><td>{voice}</td><td>{what}</td><td>{au(f)}</td></tr>' for fam, voice, what, f in clean]
    html.append('</table><h3>Strength sweep</h3><table><tr><th>voice</th><th>family</th><th>string</th>' +
                ''.join(f'<th class="{"now" if False else ""}">{a}</th>' for a in sweep) + '</tr>')
    for voice, fam, s, cells in sweeps:
        html.append(f'<tr><td>{voice}</td><td>{fam}</td><td>{s}</td>' + ''.join(
            f'<td{" style=background:#ffe9a8" if abs(a - bebe.AMOUNT[fam]) < 1e-6 else ""}>{au(c)}</td>'
            for a, c in zip(sweep, cells)) + '</tr>')
    html.append('</table><p>(highlighted: the strength in use now)</p>')
    html.append('<h3>Chiptune hiss: before / after</h3><p>Before: the whole sound sampled-and-held at 11 kHz '
                'and rounded to 6 bits (the pulse&#39;s harmonics over 5.5 kHz folded back between the real ones, '
                'and the quiet parts rounded to a few steps). After: filtered under 5 kHz before the hold, and '
                'the loudness carried by a 4-bit volume register with the waveform crushed at full scale, as a chip '
                'does it. The 11 kHz grit (the hold&#39;s mirror images) stays.</p>'
                '<table><tr><th>voice</th><th>string</th><th>before</th><th>after</th></tr>')
    html += [f'<tr><td>{v}</td><td>{s_}</td><td>{au(b)}</td><td>{au(a)}</td></tr>' for v, s_, b, a in hiss]
    html.append('</table>')
    html.append('<h3>Every string at the strength in use</h3><table><tr><th>voice</th><th>string</th><th>source</th>' +
                ''.join(f'<th>{f}</th>' for f in fams) + '</tr>')
    for voice, s, f0, cells, srcf in rows:
        html.append(f'<tr><td>{voice} ({f0} Hz)</td><td>{s}</td><td>{au(srcf)}</td>' + ''.join(f'<td>{au(c)}</td>' for c in cells) + '</tr>')
    html.append('</table>')
    (demo / 'voices.html').write_text(chr(10).join(html), encoding='utf-8')
    print(demo / 'voices.html')
