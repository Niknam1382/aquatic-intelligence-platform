"""Compile Django .po catalogs to .mo without requiring GNU gettext.

Usage: python tools/compile_messages.py
Supports the simple singular msgid/msgstr catalogs used by this project.
"""

from __future__ import annotations

import ast
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse_po(path: Path) -> dict[str, str]:
    catalog: dict[str, str] = {}
    msgid: list[str] | None = None
    msgstr: list[str] | None = None
    current: list[str] | None = None

    def unquote(line: str) -> str:
        return ast.literal_eval(line)

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("msgid "):
            if msgid is not None and msgstr is not None:
                catalog["".join(msgid)] = "".join(msgstr)
            msgid = [unquote(line[6:].strip())]
            msgstr = None
            current = msgid
        elif line.startswith("msgstr "):
            msgstr = [unquote(line[7:].strip())]
            current = msgstr
        elif line.startswith('"'):
            if current is not None:
                current.append(unquote(line))
        else:
            raise ValueError(f"Unsupported line in {path}: {raw!r}")
    if msgid is not None and msgstr is not None:
        catalog["".join(msgid)] = "".join(msgstr)
    if "" not in catalog and path.parent.parent.name != "en":
        catalog[""] = (
            "Project-Id-Version: Aquatic Intelligence Platform\n"
            "MIME-Version: 1.0\n"
            "Content-Type: text/plain; charset=UTF-8\n"
            "Content-Transfer-Encoding: 8bit\n"
        )
    return catalog


def write_mo(catalog: dict[str, str], out_path: Path) -> None:
    keys = sorted(catalog.keys())
    offsets = []
    ids = b""
    strs = b""
    for key in keys:
        encoded_key = key.encode("utf-8")
        encoded_value = catalog[key].encode("utf-8")
        offsets.append((len(ids), len(encoded_key), len(strs), len(encoded_value)))
        ids += encoded_key + b"\x00"
        strs += encoded_value + b"\x00"
    keystart = 7 * 4 + 16 * len(keys)
    valuestart = keystart + len(ids)
    koffsets = []
    voffsets = []
    for o1, l1, o2, l2 in offsets:
        koffsets += [l1, o1 + keystart]
        voffsets += [l2, o2 + valuestart]
    output = (
        struct.pack("Iiiiiii", 0x950412DE, 0, len(keys), 7 * 4, 7 * 4 + 8 * len(keys), 0, 0)
        + struct.pack(f"{2 * len(keys)}i", *koffsets)
        + struct.pack(f"{2 * len(keys)}i", *voffsets)
        + ids
        + strs
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(output)


def main() -> None:
    for lang in ("fa", "en"):
        po_path = ROOT / "locale" / lang / "LC_MESSAGES" / "django.po"
        if not po_path.exists():
            continue
        catalog = parse_po(po_path)
        mo_path = po_path.with_suffix(".mo")
        write_mo(catalog, mo_path)
        print(f"compiled {po_path.relative_to(ROOT)} -> {mo_path.relative_to(ROOT)} ({len(catalog)} entries)")


if __name__ == "__main__":
    main()
