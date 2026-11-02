import re

_CODE = re.compile(r"\b[A-Z]{4}[A-Z0-9]{4}\b")
_ITEM_REF = re.compile(
    r"\b(?:items|item|lines|line|memorandum items|memorandum item|memo)\s+[A-Za-z0-9.()\-/]+",
    re.IGNORECASE,
)
_SPACE = re.compile(r"\s+")

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "has", "have", "had", "not", "but", "its", "into", "over", "than", "then",
    "also", "any", "all", "may", "can", "should", "would", "which", "their",
    "been", "being", "such", "other", "including", "include", "includes",
    "reported", "report", "reporting", "schedule", "item", "items", "line",
    "column", "consolidated", "domestic", "offices", "above", "below",
    "what", "does", "how", "where", "when", "who",
}


def clean_mdrm(text: str) -> str:
    text = (text or "").replace("&#x0D;", " ")
    text = text.replace("\n", " ")
    text = _SPACE.sub(" ", text).strip()
    for marker in ("COMPARABILITY:", "FRBS -"):
        at = text.find(marker)
        if at > 120:
            text = text[:at].strip()
    return text[:700].strip()


def strip_identifiers(text: str) -> str:
    text = _CODE.sub(" ", text or "")
    text = _ITEM_REF.sub(" ", text)
    return _SPACE.sub(" ", text).strip()


def _fold(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def content_tokens(text: str) -> list[str]:
    tokens = []
    for tok in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if tok in STOPWORDS:
            continue
        if len(tok) <= 2 and not tok.isdigit():
            continue
        tokens.append(_fold(tok))
    return tokens


def parse_mdrm_date(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    date = raw.split()[0]
    month, day, year = date.split("/")
    return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"


def split_series(code: str) -> tuple[str, str]:
    code = code.strip()
    if len(code) < 5:
        raise ValueError(f"Not an MDRM code: {code}")
    return code[:4], code[4:]
