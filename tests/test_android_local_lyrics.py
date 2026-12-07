from pathlib import Path
import struct
from types import SimpleNamespace
import wave

import pytest

from core import local_lyric_faces as faces
from core.audio_intelligence import LyricEvent
from core.native_face_instructions import face_template
from core.singing_face_discovery import detect_singing_faces


@pytest.fixture
def mobile(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'android/app/src/main/python'))
    import helix_local_lyrics, helix_mobile, helix_mouth_preview
    return helix_local_lyrics, helix_mobile, helix_mouth_preview


def test_quiet_hallucination_and_invalid_token_times_do_not_drive_mouths(mobile, tmp_path):
    local, _, _ = mobile
    pcm, ts = tmp_path/'mono.raw', tmp_path/'words.tsv'
    pcm.write_bytes(struct.pack('<f', .1)*16000 + bytes(16000*4))
    header = 'HELIX_LYRIC_TOKENS_V1\n'
    ts.write_text(header + '0\t0\t200\t10\t24\t0.9\t204865\n'
                  '0\t0\t200\t24\t39\t0.8\t6c6c6f\n'
                  '0\t0\t200\t39\t53\t0.1\t206c6f77\n'
                  '0\t0\t200\t-1\t-1\t1\t20756e6b6e6f776e\n'
                  '0\t0\t200\t130\t180\t1\t207175696574\n'
                  '1\t50\t80\t50\t70\t1\t205b6d757369635d\n')
    assert local.read_words(ts, pcm, 2000) == [
        dict(start_ms=100, end_ms=390, text='Hello', confidence=.85)]


def test_pcm_conversion_keeps_quick_clip_clock(mobile, tmp_path):
    local, _, _ = mobile
    wav, pcm = tmp_path/'mixed.wav', tmp_path/'pcm'
    with wave.open(str(wav), 'wb') as f:
        f.setparams((2, 2, 44100, 0, 'NONE', 'not compressed'))
        f.writeframes(struct.pack('<hh', 5000, 5000)*44100*2)
    assert local.prepare_pcm(wav, pcm, 1) == 1000
    assert pcm.stat().st_size == 16000 * 4


def test_subtitles_off_still_uses_words_for_mouths(mobile, tmp_path):
    _, bridge, _ = mobile
    (tmp_path/'local-lyrics.json').touch()
    args = bridge.build_args({'subtitles': False, '_shared_lyric_faces': True}, tmp_path, tmp_path)
    assert {'--no-subtitles','--local-lyrics-file','--shared-lyric-faces'} <= set(args)
    without_both = bridge.build_args({'subtitles': False}, tmp_path, tmp_path)
    assert '--local-lyrics-file' not in without_both
    (tmp_path/'input').mkdir()
    (tmp_path/'input/lyrics.srt').touch()
    assert '--subtitles-file' in bridge.build_args(
        {'subtitles': False, '_shared_lyric_faces': True}, tmp_path, tmp_path)


def test_routes_only_actual_unambiguous_lead_faces_and_preserves_gaps(tmp_path):
    layout = tmp_path/'xlights_rgbeffects.xml'
    markup = '<faceInfo Type="NodeRange" Name="Main" Mouth-AI="1-4" Mouth-MBP="5" Mouth-O="6-7" />'
    layout.write_text('<xrgb><models>'
        f'<model name="Front Lead">{markup}</model>'
        f'<model name="HX_SNOW_HARMONY">{markup}</model>'
        f'<model name="Singing Face Backup">{markup}</model>'
        f'<model name="Ambiguous">{markup}{markup.replace("Main", "Other")}</model>'
        '<model name="Ordinary Prop"/>'
        '</models></xrgb>')
    selected = faces.candidate_faces(layout)
    assert list(selected) == ['Front Lead']
    words = [LyricEvent(100, 500, 'pop'), LyricEvent(800, 1000, 'I')]
    cues = list(faces.instructions(selected, words, 980))
    assert cues
    assert all(c['target_model'] == 'Front Lead' for c in cues)
    assert all(c['end_ms'] <= 500 or c['start_ms'] >= 800 for c in cues)
    assert max(c['end_ms'] for c in cues) == 980
    assert {c['mouth_shape'] for c in cues} == {'mouth_I','mouth_O','mouth_MBP'}
    assert all(face_template(c, detect_singing_faces(layout), None) is not None for c in cues)
    assert list(faces.instructions(selected, [LyricEvent(0, 300, 'line here')], 400, imported=True)) == []


def test_reserved_face_groups_are_transitive():
    mock = SimpleNamespace(models={'Model/Mouth': SimpleNamespace(parent_name='Model')},
        groups={'Head club': SimpleNamespace(models=['Model/Mouth']), 'All': SimpleNamespace(models=['Head club'])})
    assert faces.owned_props(mock, {'Model'}) == {'Model', 'Model/Mouth', 'Head club', 'All'}


def test_preview_draws_distinct_mouth_shape_not_whole_prop(mobile):
    from PIL import Image
    from tools.preview_renderer import EffectRecord, SequenceData
    _, _, preview = mobile
    seq = SequenceData(500, {'Lead': [
        EffectRecord('Faces', 100, 300, 'E_CHOICE_Faces_Phoneme=O'),
        EffectRecord('On', 0, 500),
    ]}, {})
    overlay = preview.collect(seq)
    assert [e.name for e in seq.model_effects['Lead']] == ['On']
    rest = preview.draw_shapes(Image.new('RGB', (640, 360)), overlay, 70)
    active = preview.draw_shapes(Image.new('RGB', (640, 360)), overlay, 250)
    assert rest.tobytes() != active.tobytes()
