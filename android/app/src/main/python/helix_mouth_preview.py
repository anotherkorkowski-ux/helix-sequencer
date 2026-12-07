"""Small, explicitly schematic overlay for native Faces cues in phone previews."""
from bisect import bisect_right
import re

_PHONEME = re.compile(r'(?:^|,)E_CHOICE_Faces_Phoneme=([^,]+)')
_SHAPES = {
    'AI': (18, 13), 'A': (18, 13), 'I': (18, 7), 'E': (24, 7), 'O': (11, 14),
    'U': (8, 9), 'WQ': (9, 7), 'L': (14, 8), 'FV': (13, 3), 'ETC': (13, 6),
    'MBP': (12, 2), 'REST': (12, 1), 'OFF': (12, 1),
}


def collect(sequence):
    tracks = {}
    for name, effects in sequence.model_effects.items():
        rows, ordinary = [], []
        for e in effects:
            if e.name.casefold() != 'faces':
                ordinary.append(e)
                continue
            m = _PHONEME.search(e.settings or '')
            if m and m.group(1).upper() in _SHAPES:
                rows.append((e.start_ms, e.end_ms, m.group(1).upper()))
            # Never represent a mouth change as flashing the entire prop.
        if rows:
            rows.sort()
            tracks[name] = ([r[0] for r in rows], rows)
        sequence.model_effects[name] = ordinary
    return tracks


def draw_shapes(image, tracks, t_ms):
    if not tracks:
        return image
    from PIL import ImageDraw
    draw = ImageDraw.Draw(image)
    names = sorted(tracks)[:5]
    x0, y = 14, image.height - 65
    draw.rectangle((x0, y, x0 + 100 * len(names), y + 53), fill='#101825')
    draw.text((x0+5, y+3), 'Singing face cues (schematic)', fill='#d3e3ff')
    for i, name in enumerate(names):
        starts, rows = tracks[name]
        pos = bisect_right(starts, t_ms) - 1
        mouth = rows[pos][2] if pos >= 0 and t_ms < rows[pos][1] else 'REST'
        w, h = _SHAPES[mouth]
        x = x0 + 50 + 100 * i
        draw.ellipse((x-w//2, y+26-h//2, x+w//2, y+26+h//2), fill='#acd7ff')
        draw.text((x-42, y+39), name.encode('ascii', 'replace').decode()[:12], fill='#d3e3ff')
    return image
