"""Load and save game bundles without leaving locked or half-written files."""

import gc
from os import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from UnityPy import load as unity_load


def load_bundle(path):
    """Load a bundle for editing, closing the file straight away.

    Given a path, UnityPy keeps the file open until its environment is garbage
    collected, and Windows refuses to replace an open file.

    :raises FileNotFoundError: If the bundle is not in the game data.
    """
    try:
        with open(path, "rb") as file:
            return unity_load(file)
    except FileNotFoundError as error:
        raise FileNotFoundError(
            f"{Path(path).name} is not in your game data. "
            "Complete the in-game download first."
        ) from error


def write_game_file(path, data: bytes) -> None:
    """Replace a game file in one step, so a failure keeps the original."""
    path = Path(path)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
        try:
            replace(temporary, path)
        except PermissionError:
            # Discarded thumbnail environments can still hold the file open.
            gc.collect()
            try:
                replace(temporary, path)
            except PermissionError as error:
                raise PermissionError(
                    f"Could not write {path.name}. Close Master Duel and any other "
                    "program using its files, then try again."
                ) from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def save_bundle(env, path, packer=None) -> None:
    """Pack an edited environment, then replace its game file."""
    write_game_file(path, env.file.save(packer=packer))
