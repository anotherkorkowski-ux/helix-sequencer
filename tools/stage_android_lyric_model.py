"""Fetch the public pinned checkpoint at build time, never during a user job."""
import hashlib
from pathlib import Path
import sys
import tempfile
from urllib.request import urlopen

REVISION = '5359861c739e955e79d9a303bcbc70fb988958b1'
NAME = 'ggml-tiny.en-q5_1.bin'
SHA256 = 'c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b'
SIZE = 32166155


def stage(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    url = f'https://huggingface.co/ggerganov/whisper.cpp/resolve/{REVISION}/{NAME}'
    with tempfile.NamedTemporaryFile(dir=output) as tmp, urlopen(url, timeout=60) as source:
        h = hashlib.sha256()
        size = 0
        while chunk := source.read(65536):
            size += len(chunk)
            if size > SIZE:
                raise ValueError('Unexpected lyric checkpoint size')
            h.update(chunk)
            tmp.write(chunk)
        if size != SIZE or h.hexdigest() != SHA256:
            raise ValueError('Lyric checkpoint did not match the pinned size and digest')
        tmp.flush()
        # Gradle consumes only the completed, checksum-verified asset.
        Path(tmp.name).chmod(0o644)
        import shutil
        shutil.copyfile(tmp.name, output / NAME)


if __name__ == '__main__':
    stage(Path(sys.argv[1]))
