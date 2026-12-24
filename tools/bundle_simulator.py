"""Build a deterministic, source-only SimuHome fallback for offline startup."""
import argparse
from pathlib import Path
import zipfile


def bundle_simulator(source: Path, output: Path):
    source = source.resolve()
    files = {}
    for directory in ("domain", "application"):
        for path in sorted((source / "src/simulator" / directory).rglob("*.py")):
            if any(part.startswith(".") or part == "__pycache__" for part in path.relative_to(source).parts):
                continue
            files[path.relative_to(source).as_posix()] = path.read_bytes()
    for required in ("src/simulator/domain/home.py", "src/simulator/application/home_initializer.py"):
        if required not in files:
            raise ValueError(f"Missing SimuHome core file: {required}")
    # zipimport needs regular packages; synthesize empty initializers for upstream
    # namespace directories, preserving every initializer that upstream supplies.
    for name in list(files):
        for parent in Path(name).parents:
            if parent == Path("."):
                continue
            init = parent / "__init__.py"
            original = source / init
            files.setdefault(init.as_posix(), original.read_bytes() if original.is_file() else b"")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bundle_simulator(args.source, args.output)
