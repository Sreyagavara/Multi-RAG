"""
PROJECT: Secure Multi-Department RAG Assistant

FILE: upload.py

PURPOSE:
Upload company documents into the database from the terminal.

    uv run upload.py data                        everything in data/
    uv run upload.py data/hr                     one department
    uv run upload.py data/hr/leave-policy.md     one file

A file inside data/<department>/ must say the same department in its header.
That check matters because access control reads the header: a finance file
labelled hr would be readable by the wrong people.

This file does not chunk or embed anything itself. It calls ingestion.store(),
which handles: parse -> duplicate check -> chunk -> embed -> store.
"""

import sys
from pathlib import Path

from assistant import config, ingestion, repository

sys.stdout.reconfigure(encoding="utf-8")

SUPPORTED = {".md", ".txt"}


def collect(arguments: list[str]) -> list[Path]:
    """Turn the command line into a list of files. Folders are searched deeply."""
    paths = []
    for argument in arguments:
        path = Path(argument)
        if path.is_dir():
            paths.extend(sorted(p for p in path.rglob("*") if p.suffix in SUPPORTED))
        else:
            paths.append(path)
    return paths


def expected_department(path: Path) -> str | None:
    """A file in data/<department>/ must declare that department."""
    resolved = path.resolve()
    if config.DATA_DIR in resolved.parents and resolved.parent != config.DATA_DIR:
        return resolved.parent.name
    return None


paths = collect(sys.argv[1:])

if not paths:
    print(__doc__)
    raise SystemExit(1)

with repository.connection() as connection:
    repository.create_schema(connection)

    for path in paths:
        try:
            result = ingestion.store(
                connection,
                path.read_text(encoding="utf-8"),
                path.name,
                expected_department(path),
            )
            print(result.line())
        except ingestion.UploadError as error:
            print(f"{path.name}: rejected, {error}")

    counts = repository.counts(connection)

    # What the router will see: documents and chunks per department.
    by_department: dict[str, list[int]] = {}
    for row in repository.list_documents(connection):
        totals = by_department.setdefault(row["department"], [0, 0])
        totals[0] += 1
        totals[1] += row["chunks"]

print()
print(
    f"indexed: {counts['documents']} documents "
    f"({counts['active_documents']} active), {counts['chunks']} chunks"
)
for department, (documents, chunks) in sorted(by_department.items()):
    print(f"  {department}: {documents} documents, {chunks} chunks")
