"""
Indexing one uploaded document.

Nothing is indexed until somebody uploads it. There is no folder that gets
scanned, because in a real company documents arrive one at a time, from people,
with whatever file name they happened to have.

So a document is identified by what it says, not by what it is called:

    same text, any file name     already indexed, nothing to do, nothing to pay
    same policy and version,
    different text               an edit, so the old chunks are replaced
    new policy or new version    indexed as a new document

That is why the content hash is unique in the database and the file name is
not. policy.md, policy-final.md and policy(2).md with the same text are one
document.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime

from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from assistant import config, repository
from assistant.models import Chunk, SourceDocument, User

REQUIRED_FIELDS = ("title", "department", "visibility", "version", "status", "effective", "updated")

# A typo here would make a document unreadable for everyone, or worse, readable by
# the wrong people, so only known values are accepted.
ALLOWED_VISIBILITY = ("public", "internal", "restricted")
ALLOWED_STATUS = ("active", "superseded")


@dataclass
class UploadResult:
    """What happened to one uploaded file."""

    filename: str
    outcome: str  # added, updated, duplicate
    title: str = ""
    version: int = 0
    chunks: int = 0
    detail: str = ""
    department: str = ""

    def line(self) -> str:
        if self.outcome == "duplicate":
            return f"{self.filename}: already indexed as {self.detail}, skipped"
        return (
            f"{self.filename}: {self.outcome} as {self.title} v{self.version}, "
            f"{self.chunks} chunks"
        )


class UploadError(ValueError):
    """The file cannot be indexed, with a reason a person can act on."""


class UploadDenied(UploadError):
    """The file is fine, but this person is not allowed to add it."""


def check_permission(document: SourceDocument, uploader: User) -> None:
    """Who may add this document. Raises UploadDenied with the reason.

    1. Only employees upload. Guests never do.
    2. An employee uploads only to their own department.
    3. Public documents are visible outside the company, so only the
       departments in config.PUBLIC_UPLOAD_DEPARTMENTS may publish them.
    """
    if not uploader.is_employee:
        raise UploadDenied("only employees can upload documents")

    if document.department != uploader.department:
        raise UploadDenied(
            f"you can only upload to your own department ({uploader.department}), "
            f"but this file says '{document.department}'"
        )

    if document.visibility == "public" and document.department not in config.PUBLIC_UPLOAD_DEPARTMENTS:
        allowed = ", ".join(sorted(config.PUBLIC_UPLOAD_DEPARTMENTS))
        raise UploadDenied(f"public documents can only be published by: {allowed}")


# parse the uplaoded doc,
# parse() --> document metadata, actual doc content, content hash

def parse(text: str, filename: str) -> SourceDocument:
    """Read the header block and the body out of an uploaded markdown file.

    Line endings are normalised before anything else. A file saved on Windows
    carries \\r\\n and the same file from a Mac carries \\n, and without this
    line those two would hash differently and be indexed twice.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    if not text.lstrip().startswith("---"):
        raise UploadError("the file must start with a header block between --- markers")

    _, header, body = text.split("---", 2)

    fields = {}
    for line in header.strip().splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip()

    missing = [field for field in REQUIRED_FIELDS if field not in fields]
    if missing:
        raise UploadError("the header is missing: " + ", ".join(missing))

    if fields["visibility"] not in ALLOWED_VISIBILITY:
        raise UploadError("visibility must be one of: " + ", ".join(ALLOWED_VISIBILITY))

    if fields["status"] not in ALLOWED_STATUS:
        raise UploadError("status must be one of: " + ", ".join(ALLOWED_STATUS))

    try:
        version = int(fields["version"])
        effective = datetime.strptime(fields["effective"], "%Y-%m-%d").date()
        updated = datetime.strptime(fields["updated"], "%Y-%m-%d").date()
    except ValueError as error:
        raise UploadError(
            "version must be a whole number and dates must look like 2026-09-01"
        ) from error

# now we have doc content, metadat, file name... and we convert evcerything into a SourceDocument object
    return SourceDocument(
        source=filename,
        title=fields["title"],
        department=fields["department"],
        visibility=fields["visibility"],
        version=version,
        status=fields["status"],
        effective_from=effective,
        updated_on=updated,
        content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        body=body.strip(),
    )



## split doc into chunks

# In this project, we use TWO levels of splitting.
#
# LEVEL 1:
# Split document based on Markdown headings.
#
# LEVEL 2:
# Split large sections based on chunk size.
#
def split(document: SourceDocument) -> list[Chunk]:
    """Split on headings first, then on size.

    Heading first means a section is never cut in half and the heading travels
    with the chunk, which is what lets an answer cite an exact section.
    """
    by_heading = MarkdownHeaderTextSplitter(headers_to_split_on=[("##", "section")])
    by_size = RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP
    )

    chunks = []
    for section in by_heading.split_text(document.body):
        name = section.metadata.get("section", document.title)
        for piece in by_size.split_text(section.page_content):
            chunks.append(Chunk(section=name, content=piece))

    return chunks




#Storing into vector db

def store(
    connection,
    text: str,
    filename: str,
    expected_department: str | None = None,
    uploader: User | None = None,
) -> UploadResult:
    """Index one uploaded file. The only way documents enter this system.

    expected_department is set when the file comes from data/<department>/. A
    file in the finance folder that says it belongs to hr is a mistake, and
    with access control based on that header it is a dangerous one.

    uploader is set when the file comes from a person through the API. The
    command line passes None, because whoever runs it already controls the
    database.
    """
    document = parse(text, filename)

    if expected_department and document.department != expected_department:
        raise UploadError(
            f"the header says department '{document.department}' but the file is in "
            f"the '{expected_department}' folder"
        )

    # Permission comes before any lookup, so a refused person learns nothing
    # about what is already indexed.
    if uploader is not None:
        check_permission(document, uploader)

    # Same text, under any name. Nothing to do, and nothing to pay for.
    existing = repository.find_by_hash(connection, document.content_hash)
    if existing:
        return UploadResult(
            filename=filename,
            outcome="duplicate",
            title=document.title,
            version=document.version,
            department=document.department,
            detail=f"{existing['title']} v{existing['version']} (from {existing['source']})",
        )

    # Same policy and version, different text. This is an edit, but only inside
    # the department that owns it. Without this check, anyone could overwrite
    # another department's policy by reusing its title and version.
    replacing = repository.find_by_version(connection, document.title, document.version)
    if replacing and replacing["department"] != document.department:
        raise UploadError(
            "a document with this title and version already exists, use a new version number"
        )

    chunks = split(document)
    if not chunks:
        raise UploadError("the document has no content under its headings")

    vectors = OpenAIEmbeddings(model=config.EMBEDDING_MODEL).embed_documents(
        [chunk.content for chunk in chunks]
    )

    # Everything that can fail has already run. Only now is the old version
    # deleted, so a failed upload never costs you the document it would replace.
    if replacing:
        repository.delete_document(connection, replacing["id"])

    document_id = repository.insert_document(connection, document)
    repository.insert_chunks(
        connection,
        document_id,
        [chunk.section for chunk in chunks],
        [chunk.content for chunk in chunks],
        vectors,
    )
    connection.commit()

    return UploadResult(
        filename=filename,
        outcome="updated" if replacing else "added",
        title=document.title,
        version=document.version,
        chunks=len(chunks),
        department=document.department,
    )