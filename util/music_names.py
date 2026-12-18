"""Readable labels for music tracks, which have no names in the game's text."""

import re

CATEGORY_LABELS = {
    "duel": "Duel",
    "menu": "Menu",
    "solo": "Solo",
    "other": "Other",
}
STAGE_LABELS = {
    "normal": "Normal",
    "keycard": "Key Card",
    "climax": "Climax",
    "phase_a": "Phase A",
    "phase_b": "Phase B",
    "phase_c": "Phase C",
}
WORDS = {
    "dc": "DC",
    "dicerally": "Dice Rally",
    "ex": "EX",
    "md": "MD",
    "rate": "Rate",
}


def _word(token: str) -> str:
    match = re.fullmatch(r"([a-z]{2,})(\d+)", token)
    if match:
        prefix, number = match.groups()
        return f"{WORDS.get(prefix, prefix.title())} {number}"
    if re.fullmatch(r"[a-z]\d+", token):
        return token.upper()
    return WORDS.get(token, token.title())


def track_label(name: str, track_set=None, stage=None) -> str:
    """Label a track, such as ``BGM_DUEL_EX_02_CLIMAX`` as "Duel EX 02 · Climax".

    Args:
        name: The clip name, used when the set is unknown.
        track_set: The ETL's name of the set without the stage.
        stage: The ETL's duel stage; "all" tracks play through a whole duel.
    """
    base = track_set or re.sub(r"^bgm_", "", name.lower())
    label = " ".join(_word(token) for token in base.split("_") if token)
    if stage in STAGE_LABELS:
        label += f" · {STAGE_LABELS[stage]}"
    return label or name
