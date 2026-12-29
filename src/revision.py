"""Pure label generation shared by creation and in-place revision."""


def row_label(index):
    letters = "ABCDEFGHJKLMNPQRSTUVWXY"
    if type(index) is not int or index <= 0:
        raise ValueError("Letter numbering starts at 1.")
    result = ""
    while index:
        index, rem = divmod(index - 1, len(letters))
        result = letters[rem] + result
    return result


def numbering(name, handles, labels=None, expected=None, apply=False, **generation):
    count = len(handles)
    ids = {int(h, 16) for h in handles}
    if len(ids) != count or not 1 <= count <= 256 or min(ids) <= 0 or max(ids) > 0x7fff_ffff_ffff_ffff:
        raise ValueError("Expected 1–256 distinct handles in numbering order.")
    if labels is not None and generation:
        raise ValueError("Use explicit labels or generated numbering, not both.")
    if labels is None:
        axes = name == "renumber_axes"
        letters = generation.get("series", "numeric") == "letter"
        if letters and (not axes or "digits" in generation):
            raise ValueError("Letter series applies to axes only and has no digits.")
        start = generation.get("start", 1)
        digits = generation.get("digits", 1 if axes else 2)
        prefix = generation.get("prefix", "")
        labels = [prefix + (row_label(i) if letters else str(i).zfill(digits))
                  for i in range(start, start + count)]
    if len(labels) != count or len({s.casefold() for s in labels}) != count or any(
        not s.strip() or len(s.encode("utf-16-le")) > 64 or not s.isprintable() for s in labels
    ):
        raise ValueError("Supply a distinct non-empty label (up to 32 UTF-16 units) per host.")
    if expected is not None and len(expected) != count:
        raise ValueError("Expected one previous number per host.")
    return dict(handles=handles, labels=labels, expected=expected, apply=apply)
