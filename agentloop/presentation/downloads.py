"""Human download basenames in the UI cache; business artifacts stay immutable."""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

from ..storage import digest, safe_path


def named_download_path(source, name, checksum, cache):
    source, cache = Path(source), Path(cache)
    if not name or Path(name).name != name or name in {".", ".."} or "/" in name or "\\" in name:
        raise ValueError("Invalid delivery display name")
    if digest(source) != checksum:
        raise ValueError("Delivery checksum mismatch before download")
    key = hashlib.sha256((str(source.resolve()) + "\0" + checksum).encode()).hexdigest()
    target = safe_path(cache, f"agentloop-deliveries/{key}/{name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file() or digest(target) != checksum:
        # Atomic replacement is limited to a disposable, content-keyed UI cache.
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
            staged = Path(temporary.name)
        try:
            shutil.copyfile(source, staged)
            if digest(staged) != checksum:
                raise ValueError("Delivery changed while preparing download")
            os.replace(staged, target)
        finally:
            staged.unlink(missing_ok=True)
    return str(target)
