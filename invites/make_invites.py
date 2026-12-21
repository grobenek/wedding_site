#!/usr/bin/env python3
"""One RSVP QR code per invitation, driven by an Excel list.

  uv run make_invites.py --init guests.xlsx           # create an empty template
  uv run --env-file .env make_invites.py guests.xlsx  # validate, assign ids, write QR codes

Settings come from environment variables, see .env.example.

Columns (row 1 is the header, one invitation per row):
  id        filled in by the script, keep it empty for new rows
  label     who the card belongs to, e.g. "Novákovci" (only for you)
  guests    names separated by commas, e.g. "Jana Nováková, Peter Novák"
  overnight yes / no (empty = no)
"""

import argparse
import csv
import os
import re
import secrets
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlencode

import cv2
import openpyxl
import qrcode
from PIL import ImageColor
from qrcode.image.styledpil import StyledPilImage
from qrcode.image.styles.colormasks import SolidFillColorMask
from qrcode.image.styles.moduledrawers.pil import RoundedModuleDrawer

BASE_URL = os.environ.get("BASE_URL", "")
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I, easy to read on a card
ID_LENGTH = 8
QR_COLOR = ImageColor.getcolor(os.environ.get("QR_COLOR") or "#000000", "RGB")
PAPER = (0xFF, 0xFF, 0xFF)
ID_RE = re.compile(rf"^[{ALPHABET}]{{{ID_LENGTH}}}$")
COLUMNS = ["id", "label", "guests", "overnight"]


def init_template(path: Path) -> None:
    if path.exists():
        sys.exit(f"{path} already exists, not overwriting")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "invites"
    ws.append(COLUMNS)
    for col, width in zip("ABCD", (12, 24, 60, 12)):
        ws.column_dimensions[col].width = width
    wb.save(path)
    print(f"Created template {path}")


def read_rows(ws):
    header = [str(c.value).strip() if c.value is not None else "" for c in ws[1]]
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        sys.exit(f"Missing columns in header: {', '.join(missing)}")
    idx = {name: header.index(name) for name in COLUMNS}
    rows = []
    for r, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        vals = {k: ("" if row[i] is None else str(row[i]).strip()) for k, i in idx.items()}
        if any(vals.values()):
            rows.append((r, vals))
    return rows, idx


def validate(rows) -> list[str]:
    errors, seen_ids = [], set()
    for r, v in rows:
        if not v["label"]:
            errors.append(f"row {r}: label is empty")
        names = [n.strip() for n in v["guests"].split(",")]
        if not v["guests"] or any(not n for n in names):
            errors.append(f"row {r}: guests must be names separated by commas")
        if v["overnight"] and v["overnight"].lower() not in ("yes", "no"):
            errors.append(f"row {r}: overnight must be yes or no")
        if v["id"]:
            if not ID_RE.match(v["id"]):
                errors.append(f"row {r}: id {v['id']!r} is not a valid generated id")
            if v["id"] in seen_ids:
                errors.append(f"row {r}: duplicate id {v['id']}")
            seen_ids.add(v["id"])
    return errors


def assign_ids(ws, rows, idx) -> None:
    used = {v["id"] for _, v in rows if v["id"]}
    for r, v in rows:
        if v["id"]:
            continue
        while True:
            new = "".join(secrets.choice(ALPHABET) for _ in range(ID_LENGTH))
            if new not in used:
                break
        used.add(new)
        v["id"] = new
        ws.cell(row=r, column=idx["id"] + 1, value=new)


def build_url(v) -> str:
    names = ", ".join(n.strip() for n in v["guests"].split(","))
    params = [("id", v["id"]), ("guests", names)]
    if v["overnight"].lower() == "yes":
        params.append(("n", "1"))
    return BASE_URL + "?" + urlencode(params)


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-") or "invite"


def make_qr(url: str, path: Path) -> None:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=12, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(
        image_factory=StyledPilImage,
        module_drawer=RoundedModuleDrawer(),
        color_mask=SolidFillColorMask(back_color=PAPER, front_color=QR_COLOR),
    )
    img.save(path)


def decode(path: Path) -> str | None:
    img = cv2.imread(str(path))
    if img is None:
        return None
    # the default detector misses some codes that phones read, so fall back to the aruco one
    for detector in (cv2.QRCodeDetector(), cv2.QRCodeDetectorAruco()):
        text, _, _ = detector.detectAndDecode(img)
        if text:
            return text
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("excel", nargs="?", type=Path, help="Excel file with the invitation list")
    parser.add_argument("--init", type=Path, metavar="PATH", help="create an empty template and exit")
    args = parser.parse_args()

    if args.init:
        init_template(args.init)
        return
    if not args.excel:
        parser.error("give the Excel file, or --init PATH")
    if not BASE_URL.startswith(("https://", "http://")):
        sys.exit("BASE_URL is not set to a web address: copy .env.example to .env and run with uv run --env-file .env")

    wb = openpyxl.load_workbook(args.excel)
    ws = wb.active
    rows, idx = read_rows(ws)
    if not rows:
        sys.exit("No invitations in the file")

    errors = validate(rows)
    if errors:
        print("Fix these rows first, nothing was written:")
        print("\n".join(f"  - {e}" for e in errors))
        sys.exit(1)

    assign_ids(ws, rows, idx)
    try:
        wb.save(args.excel)  # ids are saved first, so reruns keep the same ids
    except PermissionError:
        sys.exit(f"Cannot save {args.excel}: close it in Excel and run again")

    out_dir = args.excel.parent / "qr"
    out_dir.mkdir(exist_ok=True)
    # a renamed label or removed row would leave an old code behind that could get printed
    for old in out_dir.glob(f"[{ALPHABET}]" * ID_LENGTH + "_*.png"):
        old.unlink()
    manifest, failures = [], []
    for _, v in rows:
        url = build_url(v)
        path = out_dir / f"{v['id']}_{slug(v['label'])}.png"
        make_qr(url, path)
        if decode(path) != url:
            failures.append(path.name)
        manifest.append({"id": v["id"], "label": v["label"], "guests": v["guests"], "url": url, "file": path.name})

    with open(out_dir / "manifest.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["id", "label", "guests", "url", "file"])
        writer.writeheader()
        writer.writerows(manifest)

    if failures:
        sys.exit("These codes do not decode to their own URL, do not print them: " + ", ".join(failures))
    print(f"{len(manifest)} QR codes verified in {out_dir}")
    print(f"Manifest: {out_dir / 'manifest.csv'}")


if __name__ == "__main__":
    main()
