from datetime import date
from pathlib import Path

from . import data


def text():
    industries = ", ".join(sorted({m["industry"] for m in data.members().values()}))
    raw = Path(__file__).with_name("CARD.md").read_text(encoding="utf-8")
    return raw.replace("@INDUSTRIES@", industries).replace("@TODAY@", date.today().isoformat())
