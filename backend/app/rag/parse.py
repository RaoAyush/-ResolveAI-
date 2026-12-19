import io
import json
import sys
import zipfile
from pathlib import PurePosixPath


def extract(data, ext):
    if ext == "pdf":
        from pypdf import PdfReader

        if not data.startswith(b"%PDF-"):
            raise ValueError
        pdf = PdfReader(io.BytesIO(data), strict=True)
        if pdf.is_encrypted or len(pdf.pages) > 100:
            raise ValueError
        return [page.extract_text() for page in pdf.pages]
    if ext == "docx":
        from docx import Document

        with zipfile.ZipFile(io.BytesIO(data)) as f:
            if (
                len(f.infolist()) > 500
                or sum(i.file_size for i in f.infolist()) > 30000000
            ):
                raise ValueError
            for i in f.infolist():
                if (
                    ".." in PurePosixPath(i.filename).parts
                    or i.filename.startswith("/")
                    or "vbaproject" in i.filename.lower()
                    or i.file_size > 200 * max(1, i.compress_size)
                ):
                    raise ValueError
                if (
                    i.filename.endswith((".xml", ".rels"))
                    and b"<!DOCTYPE" in f.read(i).upper()
                ):
                    raise ValueError
        return ["\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)]
    if b"\0" in data or data.startswith((b"PK", b"%PDF")):
        raise ValueError
    return [data.decode("utf-8-sig")]


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (12, 12))
    pages = extract(sys.stdin.buffer.read(), sys.argv[1])
    if sum(map(len, pages)) > 500000:
        raise ValueError
    print(json.dumps(pages))
