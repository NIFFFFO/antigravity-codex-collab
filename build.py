"""Build a reproducible Windows release from reviewed files only."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parent
PACKAGE = ROOT / "windows"
OUTPUT = ROOT / "antigravity-codex-collab-windows.zip"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build():
    entries = {}
    for path in sorted(PACKAGE.rglob("*")):
        if path.resolve() != path:
            raise ValueError("Links are not packaged")
        if not path.is_file():
            continue
        key = path.relative_to(PACKAGE).as_posix()
        if key == "sha256.json":
            continue
        if (path.suffix not in {".py", ".ps1", ".md", ".yaml", ".json", ".cmd"}
                or any(p.startswith(".") for p in Path(key).parts)):
            raise ValueError("Unexpected file: " + key)
        body = path.read_bytes()
        body.decode("utf-8-sig")
        if path.suffix == ".py":
            compile(body, key, "exec")
        if path.suffix == ".json":
            json.loads(body)
        entries[key] = body
    manifest = {k: digest(v) for k, v in entries.items()}
    entries["sha256.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    (PACKAGE / "sha256.json").write_bytes(entries["sha256.json"])
    with zipfile.ZipFile(OUTPUT, "w") as archive:
        for key, body in sorted(entries.items()):
            info = zipfile.ZipInfo(key, (2026, 1, 1, 0, 0, 0))
            info.create_system = 0
            archive.writestr(info, body, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(OUTPUT) as archive:
        if archive.testzip() or any(archive.read(k) != v for k, v in entries.items()):
            raise ValueError("Archive verification failed")
    checksum = digest(OUTPUT.read_bytes())
    OUTPUT.with_suffix(".zip.sha256").write_bytes(f"{checksum}  {OUTPUT.name}\n".encode())
    print(len(entries), "files", checksum)


if __name__ == "__main__":
    build()

