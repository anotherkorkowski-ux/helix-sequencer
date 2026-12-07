"""Use local mixed-audio lyric candidates on real node-mapped lead/unison faces.

This is not a vocal-separation path and cannot qualify singer identity.
"""
from collections import defaultdict
import json
from pathlib import Path
import re

from core.singing_face_discovery import detect_singing_faces
from core.singing_face_routing import route_singing_faces

_BACKING = re.compile(r'\b(back(?:ing|ground)?|backup|harmony|alto|tenor|soprano|duet|BGV|singer[ _-]*[2-9])\b', re.I)


def candidate_faces(layout):
    choices = defaultdict(list)
    for face in detect_singing_faces(layout, include_external=False):
        if face.type.lower() not in {'noderange', 'singlenode', 'node ranges', 'single nodes'}:
            continue
        roles = ' '.join([face.model, face.name]).replace('_', ' ')
        if _BACKING.search(roles) or any(c in face.name for c in ',=\r\n'):
            continue
        routed = route_singing_faces([face])
        if routed and set(routed[0].phoneme_keys) - {'REST'}:
            choices[face.model].append((face, routed[0].phoneme_keys))
    return {name: rows[0] for name, rows in choices.items() if len(rows) == 1}


def owned_props(parsed_layout, faces):
    if parsed_layout is None:
        return set()
    facial = set(faces)
    # Reserve submodels and containing groups too, so musical beats don't
    # enter the same channels when the mouth has no accepted word.
    facial.update(name for name, model in parsed_layout.models.items()
                  if getattr(model, 'parent_name', None) in faces)
    changed = True
    while changed:
        changed = False
        for name, group in parsed_layout.groups.items():
            if name not in facial and set(group.models) & facial:
                facial.add(name)
                changed = True
    return facial


def load_local_words(path: Path):
    from core.audio_intelligence import LyricEvent
    if path.stat().st_size > 2_000_000:
        raise ValueError('On-device lyric result too large')
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema') != 'helix.android.lyrics.v1':
        raise ValueError('Unexpected on-device lyric format')
    return [LyricEvent(**row) for row in data['words']]


def instructions(faces, words, duration, *, imported=False):
    from core.subtitle_export import spans
    from core.vocal_timeline import LyricWord, build_phoneme_events_for_word
    for text, start, end in spans(words, duration):
        if imported and len(text.split()) != 1:
            # A line-level SRT timestamp doesn't establish mouth timing.
            continue
        if not re.fullmatch(r"[A-Za-z]+(?:['-][A-Za-z]+)*[,.!?;:]*", text):
            continue
        # Only the observed word window may be used; don't push any shape
        # into nearby silence. Existing Helix shape estimation is reused.
        word = LyricWord(text, start / 1000, end / 1000)
        phonemes = build_phoneme_events_for_word(word)
        for j, event in enumerate(phonemes):
            a = max(start, event.start_ms)
            b = min(end, phonemes[j + 1].start_ms if j + 1 < len(phonemes) else end)
            mouth = event.mouth_shape.removeprefix('mouth_').upper()
            if b - a < 30:
                continue
            for name, (face, keys) in faces.items():
                if mouth in keys:
                    target = mouth
                elif mouth in {'MBP', 'FV', 'L'}:
                    target = 'REST' if 'REST' in keys else None
                else:
                    target = next((k for k in ('A', 'O', 'E', 'ETC') if k in keys), None)
                if target:
                    yield dict(target_model=name, mouth_shape='mouth_' + target,
                               face_definition=face.name, start_ms=a, end_ms=b,
                               label='android_shared_vocal', timing_label=target)
