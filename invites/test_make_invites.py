"""Run with: uv run test_make_invites.py"""

import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import openpyxl

import make_invites as m

m.BASE_URL = "https://example.com/rsvp/"


def row(**changes):
    return {"id": "", "label": "Novákovci", "guests": "Jana Nováková, Peter Novák", "overnight": "", **changes}


def run(excel: Path) -> None:
    sys.argv = ["make_invites.py", str(excel)]
    m.main()


def test_validate():
    assert m.validate([(2, row()), (3, row(overnight="Yes"))]) == []
    bad = [row(label=""), row(guests="Jana,,Peter"), row(guests=""), row(overnight="maybe"), row(id="abc")]
    for v in bad:
        assert len(m.validate([(2, v)])) == 1, v
    assert "duplicate" in m.validate([(2, row(id="ABCDEFGH")), (3, row(id="ABCDEFGH"))])[0]


def test_build_url():
    url = m.build_url(row(id="ABCDEFGH", guests="Ľubomír Žďárský ,Jana", overnight="Yes"))
    assert parse_qs(urlsplit(url).query) == {"id": ["ABCDEFGH"], "guests": ["Ľubomír Žďárský, Jana"], "n": ["1"]}
    assert "n=" not in m.build_url(row(id="ABCDEFGH", overnight="no"))


def test_full_run():
    with tempfile.TemporaryDirectory() as tmp:
        excel, qr = Path(tmp) / "guests.xlsx", Path(tmp) / "qr"
        m.init_template(excel)
        wb = openpyxl.load_workbook(excel)
        wb.active.append(list(row().values()))
        wb.save(excel)

        run(excel)
        [first] = qr.glob("*.png")
        assert first.name.endswith("_novakovci.png")
        invite_id = first.name[: m.ID_LENGTH]
        assert m.decode(first) == m.build_url(row(id=invite_id))

        (qr / "mine.png").touch()
        wb = openpyxl.load_workbook(excel)
        wb.active["B2"] = "Horváthovci"
        wb.save(excel)
        run(excel)
        # same id, old file gone, unrelated file kept
        assert {p.name for p in qr.glob("*.png")} == {f"{invite_id}_horvathovci.png", "mine.png"}


if __name__ == "__main__":
    test_validate()
    test_build_url()
    test_full_run()
    print("ok")
