"""Read-only media inspection. The reviewed observations contain no campaign decisions."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess

from PIL import Image
from data.retrieval import DATA

CACHE = json.loads(Path(__file__).with_name("observations.json").read_text(encoding="utf8"))["by_sha256"]


def ffmpeg():
    tool = shutil.which("ffmpeg")
    if not tool:
        from imageio_ffmpeg import get_ffmpeg_exe
        tool = get_ffmpeg_exe()
    return tool


def frame(path, ms):
    output = subprocess.run([ffmpeg(), "-nostdin", "-loglevel", "error", "-ss", str(ms/1000),
                             "-i", str(path), "-frames:v", "1", "-f", "image2pipe",
                             "-vcodec", "png", "-"], capture_output=True, check=True, timeout=20)
    with Image.open(BytesIO(output.stdout)) as im:
        return im.convert("RGB")


@lru_cache(maxsize=128)
def decode(path, size, modified):
    digest = sha256(path.read_bytes()).hexdigest()
    if path.suffix.lower() == ".mp4":
        points = {0} | {r["ms"] for r in CACHE.get(digest, [])}
        for ms in sorted(points):
            shape = frame(path, ms).size
    else:
        with Image.open(path) as im:
            im.load()
            shape = im.size
    return digest, shape


def inspect(path):
    try:
        meta = path.stat()
        digest, shape = decode(path, meta.st_size, meta.st_mtime_ns)
        return dict(sha256=digest, dimensions=shape, observations=CACHE.get(digest, []))
    except (OSError, ValueError, ImportError, subprocess.SubprocessError, Image.DecompressionBombError) as exc:
        return dict(error=f"{path.name} unreadable ({type(exc).__name__})", observations=[])


def inventory():
    paths = sorted(p for p in (DATA/"media").rglob("*") if p.is_file())
    results = {str(p.relative_to(DATA)): inspect(p) for p in paths}
    hashes = {r["sha256"] for r in results.values() if "sha256" in r}
    return dict(files=len(paths), types=dict(Counter(p.suffix for p in paths)), distinct=len(hashes),
                reviewed=len(hashes & CACHE.keys()), errors=[r["error"] for r in results.values() if "error" in r])
