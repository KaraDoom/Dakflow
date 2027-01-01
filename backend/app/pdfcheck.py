"""Checks an uploaded PDF and makes a picture of each page.

Reading a file from a stranger is risky, so it runs in a separate program without the app's settings or
passwords, with limits on time and memory: python -m app.pdfcheck MAX_PAGES < file.pdf
"""
import base64
import io
import json
import os
import resource
import subprocess
import sys
from pathlib import Path

from .errors import Problem

SECONDS = 25
MEMORY = 1024 * 1024 * 1024
WIDTH, LONGEST = 1240, 2400  # pixels: sharp on a phone and on a computer

BAD_ACTIONS = {"/JavaScript", "/Launch", "/SubmitForm", "/ImportData", "/GoToE", "/Rendition"}
BAD_KEYS = {"/JS", "/JavaScript", "/EmbeddedFiles", "/EF", "/XFA"}
BAD_PARTS = {"/RichMedia", "/FileAttachment", "/Screen", "/Movie", "/Sound", "/3D"}


def look_for_danger(pdf) -> str:
    import pikepdf
    todo = [*pdf.objects, pdf.trailer]
    while todo:
        x = todo.pop()
        if isinstance(x, pikepdf.Stream):
            x = x.stream_dict
        if isinstance(x, pikepdf.Dictionary):
            keys = set(x.keys())
            name = lambda k: str(x[k]) if k in keys and isinstance(x[k], pikepdf.Name) else ""
            if keys & {"/JS", "/JavaScript", "/XFA"} or name("/S") == "/JavaScript":
                return "scripts"
            if keys & BAD_KEYS or name("/Subtype") in BAD_PARTS and "/Rect" in keys or name("/Type") == "/EmbeddedFile":
                return "attached files or media"
            if name("/S") in BAD_ACTIONS:
                return "actions that start a program or send data"
            children = [x[k] for k in keys]
        elif isinstance(x, pikepdf.Array):
            children = list(x)
        else:
            continue
        # Objects with a number of their own are in pdf.objects already.
        todo += [c for c in children if isinstance(c, pikepdf.Object) and not c.is_indirect]
    return ""


def inspect(data: bytes, max_pages: int) -> dict:
    import pikepdf
    import pypdfium2
    if not data.startswith(b"%PDF-"):
        return {"error": "This is not a PDF file."}
    try:
        with pikepdf.open(io.BytesIO(data)) as pdf:
            if pdf.is_encrypted:
                return {"error": "This PDF is locked with a password or encryption. Save it again without it."}
            count = len(pdf.pages)
            danger = look_for_danger(pdf)
    except pikepdf.PasswordError:
        return {"error": "This PDF is locked with a password or encryption. Save it again without it."}
    except (pikepdf.PdfError, ValueError, RecursionError):
        return {"error": "This PDF is damaged and could not be opened."}
    if danger:
        return {"error": f"This PDF contains {danger}, so it cannot be used. Print it to a new PDF and try again."}
    if not count:
        return {"error": "This PDF has no pages."}
    if count > max_pages:
        return {"error": f"This PDF has {count} pages. The most allowed is {max_pages}."}
    pages = []
    try:
        pdf = pypdfium2.PdfDocument(data)
        pdf.init_forms()  # otherwise the filled-in fields of a form stay empty
        for page in pdf:
            w, h = page.get_size()
            image = page.render(scale=min(WIDTH / w, LONGEST / h)).to_pil().convert("RGB")
            out = io.BytesIO()
            image.save(out, "JPEG", quality=82, optimize=True)
            pages.append({"width": image.width, "height": image.height, "image": base64.b64encode(out.getvalue()).decode()})
            page.close()
    except (pypdfium2.PdfiumError, ValueError, ZeroDivisionError, OSError):
        return {"error": "This PDF is damaged and could not be opened."}
    return {"pages": pages}


def check(data: bytes, max_pages: int) -> list[dict]:
    """The pages as pictures, or a Problem that says what is wrong with the file."""
    unreadable = Problem("This PDF could not be read. Save it as a new PDF and try again.", field="file")
    try:
        done = subprocess.run([sys.executable, "-m", "app.pdfcheck", str(max_pages)], input=data, capture_output=True,
                              timeout=SECONDS + 5, cwd=Path(__file__).parent.parent,
                              env={"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"})
        result = json.loads(done.stdout) if done.returncode == 0 else None
    except (subprocess.TimeoutExpired, ValueError):
        raise unreadable
    if not result:
        raise unreadable
    if "error" in result:
        raise Problem(result["error"], field="file")
    return [p | {"image": base64.b64decode(p["image"])} for p in result["pages"]]


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS))
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # it may not write files
    sys.stdout.write(json.dumps(inspect(sys.stdin.buffer.read(), int(sys.argv[1]))))
