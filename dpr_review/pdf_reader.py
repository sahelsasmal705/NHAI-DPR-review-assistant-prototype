"""Page-aware PDF text reader with an on-disk cache.

Every line keeps its page number so that each finding can cite its source page.
Only text-layer PDFs are handled here; scanned pages need OCR (see README, 'Limitations').
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

import pdfplumber


@dataclass
class PdfDoc:
    name: str                 # short label used in citations, e.g. 'Schedule A'
    path: str
    pages: List[List[str]]    # pages[i] = lines of page i+1

    @property
    def n_pages(self) -> int:
        return len(self.pages)

    def full_text(self) -> str:
        return "\n".join("\n".join(p) for p in self.pages)

    def lines(self) -> List[Tuple[int, str]]:
        return [(pn, ln) for pn, pg in enumerate(self.pages, 1) for ln in pg]

    def section(self, start: str, end: Optional[str] = None,
                start_page_min: int = 1) -> List[Tuple[int, str]]:
        """Lines after the first line matching `start` until a line matching `end`."""
        out, on = [], False
        for pn, ln in self.lines():
            if pn < start_page_min:
                continue
            if not on:
                if re.search(start, ln):
                    on = True
                continue
            if end and re.search(end, ln):
                break
            out.append((pn, ln))
        return out

    def find(self, pattern: str):
        """Yield (page, line, match) for every line matching the regex."""
        rx = re.compile(pattern)
        for pn, ln in self.lines():
            m = rx.search(ln)
            if m:
                yield pn, ln, m


def _cache_path(path: str, cache_dir: str) -> str:
    st = os.stat(path)
    key = hashlib.md5(f"{os.path.abspath(path)}|{st.st_size}|{st.st_mtime}".encode()).hexdigest()
    return os.path.join(cache_dir, f"{key}.json")


def load_pdf(path: str, name: str, cache_dir: str = ".cache") -> PdfDoc:
    os.makedirs(cache_dir, exist_ok=True)
    cp = _cache_path(path, cache_dir)
    if os.path.exists(cp):
        with open(cp, encoding="utf-8") as f:
            return PdfDoc(name=name, path=path, pages=json.load(f))
    pages: List[List[str]] = []
    with pdfplumber.open(path) as pdf:
        for pg in pdf.pages:
            txt = pg.extract_text() or ""
            pages.append([l.strip() for l in txt.split("\n") if l.strip()])
    with open(cp, "w", encoding="utf-8") as f:
        json.dump(pages, f)
    return PdfDoc(name=name, path=path, pages=pages)
