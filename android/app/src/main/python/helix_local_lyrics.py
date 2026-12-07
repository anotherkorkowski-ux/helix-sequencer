"""Prepare bounded PCM and retain only Whisper candidate words with valid timing."""
import json
import math
import re
import time
import wave

SAMPLE_RATE = 16000
MAX_SECONDS = 600
MODEL = 'tiny.en-q5_1'
MODEL_SHA256 = 'c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b'
CAPTION = re.compile(rb'^\s*[\[(].*[\])]\s*$')


def prepare_pcm(wav, pcm, limit_seconds=None):
    import numpy as np
    from scipy.signal import resample_poly
    with wave.open(str(wav), 'rb') as src, pcm.open('wb') as dest:
        rate, channels, count = src.getframerate(), src.getnchannels(), src.getnframes()
        if src.getsampwidth() != 2 or channels not in (1, 2) or not 8000 <= rate <= 192000:
            raise ValueError('Unsupported lyric input: expected mono or stereo PCM16')
        frames = min(count, rate * limit_seconds) if limit_seconds else count
        if frames > rate * MAX_SECONDS:
            raise ValueError('Local lyrics support songs of up to 10 minutes')
        gcd = math.gcd(rate, SAMPLE_RATE)
        for start in range(0, frames, rate * 10):
            samples = np.frombuffer(src.readframes(min(rate * 10, frames - start)), dtype='<i2')
            if not len(samples):
                raise ValueError('Incomplete PCM input')
            mono = samples.reshape(-1, channels).mean(axis=1, dtype=np.float32) / 32768.0
            values = resample_poly(mono, SAMPLE_RATE // gcd, rate // gcd)
            values.astype('<f4', copy=False).tofile(dest)
    return (frames * 1000) // rate


def read_words(tokens, pcm, duration_ms):
    import numpy as np
    if tokens.stat().st_size > 4_000_000:
        raise ValueError('Oversized lyric result')
    segments = {}
    with tokens.open(encoding='ascii') as stream:
        if stream.readline().strip() != 'HELIX_LYRIC_TOKENS_V1':
            raise ValueError('Unknown lyric result')
        for line in stream:
            seg, seg_start, seg_end, start, end, prob, hx = line.rstrip('\n').split('\t')
            a, b, lo, hi = (10 * int(x) for x in (start, end, seg_start, seg_end))
            segments.setdefault(int(seg), []).append((bytes.fromhex(hx), max(a, lo, 0), min(b, hi, duration_ms), float(prob), a >= 0 and b > a))
    result = []
    audio = np.memmap(pcm, dtype='<f4', mode='r')
    for pieces in segments.values():
        if CAPTION.fullmatch(b''.join(x[0] for x in pieces)):
            continue
        assembled = []
        for piece, start, end, prob, timed in pieces:
            if not piece:
                continue
            if not assembled or piece[:1].isspace():
                assembled.append((bytearray(), []))
            assembled[-1][0].extend(piece)
            if timed and end > start and math.isfinite(prob):
                assembled[-1][1].append((start, end, prob))
        for word, bounds in assembled:
            text = word.decode('utf-8', 'replace').strip()
            if not re.fullmatch(r"[A-Za-z]+(?:['-][A-Za-z]+)*[,.!?;:]*", text) or not bounds:
                continue
            conf = sum(x[2] for x in bounds) / len(bounds)
            a, b = min(x[0] for x in bounds), max(x[1] for x in bounds)
            if not 0.45 <= conf <= 1.0 or b - a < 45 or b - a > 2200:
                continue
            # Reject quiet frames even if the recognizer hallucinated a word.
            # The loudness check is not evidence of a singer's identity.
            active = []
            for t in range(a, b, 20):
                chunk = audio[t * 16 : min(b, t + 20) * 16]
                if len(chunk) and float(np.mean(np.square(chunk))) >= 1e-5:
                    active.append(t)
            # Do not bridge a 60+ ms quiet break with a single sustained mouth.
            if not active or any(y - x > 60 for x, y in zip(active, active[1:])):
                continue
            first = max(active[0], result[-1]['end_ms'] if result else 0)
            last = min(b, active[-1] + 20)
            if last - first >= 45:
                result.append(dict(start_ms=first, end_ms=last, text=text, confidence=round(conf, 4)))
    return result


def transcribe(job, callback, quick_clip, file_hash):
    input_dir = job / 'input'
    pcm, tokens = job / 'lyrics.pcm', job / 'lyrics.tokens'
    start = time.monotonic()
    receipt = dict(status='unavailable', source='on_device_mixed_audio',
                   identity_verified=False, model=MODEL, model_sha256=MODEL_SHA256)
    try:
        duration = prepare_pcm(input_dir / 'audio.wav', pcm, 10 if quick_clip else None)
        digest = file_hash(pcm)
        status = int(callback.recognizeLyrics(str(pcm), str(tokens)))
        receipt.update(native_status=status, audio_ms=duration, pcm_sha256=digest)
        if status != 0:
            return receipt
        words = read_words(tokens, pcm, duration)
        receipt.update(status='candidate' if words else 'no_reliable_words', words=len(words))
        if words:
            (job / 'local-lyrics.json').write_text(json.dumps(
                {'schema': 'helix.android.lyrics.v1', 'words': words}), encoding='utf-8')
    except (OSError, ValueError, RuntimeError) as exc:
        receipt.update(status='failed', reason=str(exc))
    finally:
        receipt['elapsed_seconds'] = round(time.monotonic() - start, 2)
        pcm.unlink(missing_ok=True)
        tokens.unlink(missing_ok=True)
    return receipt
