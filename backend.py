from __future__ import annotations

import base64
import hashlib
import tarfile
import zipfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib


ROOT = Path(__file__).parent.resolve()
PACKAGE_NAME = "frappe_growops"
COMPAT_PACKAGE_NAMES = ("frappe_growops",)
TAG = "py3-none-any"


def _project() -> dict:
    with (ROOT / "pyproject.toml").open("rb") as f:
        return tomllib.load(f)["project"]


def _version() -> str:
    namespace: dict[str, str] = {}
    exec((ROOT / "frappe_growops" / "__init__.py").read_text(), namespace)
    return namespace["__version__"]


def _dist_info_name() -> str:
    return f"{PACKAGE_NAME}-{_version()}.dist-info"


def _wheel_name() -> str:
    return f"{PACKAGE_NAME}-{_version()}-{TAG}.whl"


def _metadata() -> str:
    project = _project()
    author = project["authors"][0]
    lines = [
        "Metadata-Version: 2.1",
        f"Name: {project['name']}",
        f"Version: {_version()}",
        f"Summary: {project['description']}",
        f"Author: {author['name']}",
        f"Author-email: {author['email']}",
        f"Requires-Python: {project['requires-python']}",
    ]
    readme = project.get("readme")
    if readme:
        lines.append("Description-Content-Type: text/markdown")
        lines.append("")
        lines.append((ROOT / readme).read_text())
        return "\n".join(lines)
    lines.append("")
    return "\n".join(lines)


def _wheel_file() -> str:
    return "\n".join(
        [
            "Wheel-Version: 1.0",
            "Generator: frappe_growops.backend",
            "Root-Is-Purelib: true",
            f"Tag: {TAG}",
            "",
        ]
    )


def _hash_bytes(data: bytes) -> tuple[str, str]:
    digest = hashlib.sha256(data).digest()
    return f"sha256={base64.urlsafe_b64encode(digest).decode().rstrip('=')}", str(len(data))


def _write_dist_info() -> list[tuple[str, bytes]]:
    dist_info = _dist_info_name()
    metadata = _metadata().encode()
    wheel = _wheel_file().encode()
    top_level = "".join(f"{package_name}\n" for package_name in COMPAT_PACKAGE_NAMES).encode()
    return [
        (f"{dist_info}/METADATA", metadata),
        (f"{dist_info}/WHEEL", wheel),
        (f"{dist_info}/top_level.txt", top_level),
    ]


def _record(entries: list[tuple[str, bytes]], record_path: str) -> bytes:
    rows = []
    for path, data in entries:
        digest, size = _hash_bytes(data)
        rows.append((path, digest, size))
    rows.append((record_path, "", ""))
    output = []
    for row in rows:
        output.append(",".join(row))
    output.append("")
    return "\n".join(output).encode()


def _build_archive(
    wheel_directory: str,
    entries: list[tuple[str, bytes]],
) -> str:
    wheel_directory_path = Path(wheel_directory)
    wheel_directory_path.mkdir(parents=True, exist_ok=True)
    filename = _wheel_name()
    archive_path = wheel_directory_path / filename
    dist_info = _dist_info_name()
    record_path = f"{dist_info}/RECORD"
    record = _record(entries, record_path)
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, data in entries:
            zf.writestr(path, data)
        zf.writestr(record_path, record)
    return filename


def _package_entries() -> list[tuple[str, bytes]]:
    entries = _write_dist_info()
    for package_name in COMPAT_PACKAGE_NAMES:
        package_root = ROOT / package_name
        if not package_root.exists():
            continue
        for path in sorted(package_root.rglob("*")):
            if path.is_dir() or path.suffix == ".pyc":
                continue
            relative = path.relative_to(ROOT).as_posix()
            entries.append((relative, path.read_bytes()))
    return entries


def _editable_entries() -> list[tuple[str, bytes]]:
    entries = _write_dist_info()
    pth_name = f"{PACKAGE_NAME}.pth"
    pth_data = f"{ROOT}\n".encode()
    entries.append((pth_name, pth_data))
    return entries


def get_requires_for_build_wheel(config_settings=None):
    return []


def get_requires_for_build_editable(config_settings=None):
    return []


def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None):
    return _prepare_metadata(metadata_directory)


def prepare_metadata_for_build_editable(metadata_directory, config_settings=None):
    return _prepare_metadata(metadata_directory)


def _prepare_metadata(metadata_directory: str) -> str:
    metadata_root = Path(metadata_directory)
    dist_info = metadata_root / _dist_info_name()
    dist_info.mkdir(parents=True, exist_ok=True)
    for path, data in _write_dist_info():
        target = metadata_root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (dist_info / "RECORD").write_text("")
    return dist_info.name


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    return _build_archive(wheel_directory, _package_entries())


def build_editable(wheel_directory, config_settings=None, metadata_directory=None):
    return _build_archive(wheel_directory, _editable_entries())


def build_sdist(sdist_directory, config_settings=None):
    project = _project()
    sdist_dir = Path(sdist_directory)
    sdist_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{project['name']}-{_version()}.tar.gz"
    archive_path = sdist_dir / filename
    with tarfile.open(archive_path, "w:gz") as tar:
        for path in sorted(ROOT.rglob("*")):
            if path.name == "__pycache__" or any(part == "__pycache__" for part in path.parts):
                continue
            tar.add(path, arcname=f"{project['name']}-{_version()}/{path.relative_to(ROOT)}")
    return filename
