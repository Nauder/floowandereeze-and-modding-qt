"""
This module provides functionality to update the database with the latest data from the remote
source.
"""

import requests
from requests.exceptions import RequestException, Timeout, HTTPError
from pandas import read_parquet, DataFrame, isna
from pandas.errors import EmptyDataError

from database.models import (
    AppConfig,
    SleeveModel,
    SleeveOcgModel,
    CardModel,
    CardOcgModel,
    CardIconModel,
    FaceModel,
    WallpaperModel,
    FieldModel,
    IconModel,
    DeckBoxModel,
    CardMetadataModel,
    CoinModel,
    MusicModel,
)
from database.objects import session
from util.enums import FIELD_BOARD_EDGES
from util.music_names import track_label
from util.metadata_source import (
    DEFAULT_METADATA_REPOSITORY,
    DEFAULT_METADATA_BRANCH,
    normalize_metadata_source,
)


def _github_source(owner=None, repo=None, branch=None):
    """Read persisted settings for version text and every metadata dataset."""
    config = session.query(AppConfig).first()
    repository, selected_branch = normalize_metadata_source(
        getattr(config, "metadata_repository", None) or DEFAULT_METADATA_REPOSITORY,
        getattr(config, "metadata_branch", None) or DEFAULT_METADATA_BRANCH,
    )
    selected_owner, selected_repo = repository.split("/")
    owner = selected_owner if owner is None else owner
    repo = selected_repo if repo is None else repo
    _, branch = normalize_metadata_source(
        f"{owner}/{repo}", selected_branch if branch is None else branch
    )
    return owner, repo, {"ref": branch} if branch else {}


def get_github_raw_file(path: str, owner=None, repo=None, branch=None) -> str:
    """
    Fetch a raw file from a private GitHub repository using GitHub REST API.

    :param owner: GitHub username or organization name that owns the repository.
    :param repo: Repository name.
    :param path: Path to the file in the repository.
    :param branch: Branch/ref override; blank follows the repository default.
        Omitted source arguments use saved Configuration settings.

    :return: The raw content of the file.
    :raises HTTPError: If the GitHub API request fails
    :raises Timeout: If the request times out
    :raises RequestException: For other request-related errors
    :raises ValueError: If the response doesn't contain a download URL
    """
    owner, repo, params = _github_source(owner, repo, branch)
    # GitHub API URL for repository contents
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"

    # Headers for authentication
    headers = {"Accept": "application/vnd.github.v3+json"}

    try:
        # Send a GET request to fetch file metadata
        response = requests.get(url, headers=headers, params=params, timeout=10)
        response.raise_for_status()  # Raises HTTPError for bad responses

        file_data = response.json()

        # Extract the download URL from the response
        if "download_url" not in file_data:
            raise ValueError("No download URL found in the response.")

        raw_url = file_data["download_url"]

        # Send a second GET request to fetch the raw file content
        raw_response = requests.get(raw_url, headers=headers, timeout=10)
        raw_response.raise_for_status()

        return raw_response.text

    except Timeout as e:
        raise Timeout(f"Request timed out: {str(e)}") from e
    except HTTPError as e:
        raise HTTPError(
            f"GitHub API request failed: {str(e)}", response=e.response
        ) from e
    except RequestException as e:
        raise RequestException(f"Request failed: {str(e)}") from e


def get_github_parquet_file(path: str, owner=None, repo=None, branch=None) -> DataFrame:
    """
    Fetch a raw file from a private GitHub repository using GitHub REST API.

    :param owner: GitHub username or organization name that owns the repository.
    :param repo: Repository name.
    :param path: Path to the file in the repository.
    :param branch: Branch/ref override; blank follows the repository default.
        Omitted source arguments use saved Configuration settings.

    :return: The raw content of the file as a pandas DataFrame.
    :raises HTTPError: If the GitHub API request fails
    :raises Timeout: If the request times out
    :raises RequestException: For other request-related errors
    :raises ValueError: If the response doesn't contain a download URL
    :raises EmptyDataError: If the parquet file is empty or invalid
    """
    owner, repo, params = _github_source(owner, repo, branch)
    # GitHub API URL for repository contents
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"

    # Headers for authentication
    headers = {"Accept": "application/vnd.github.v3+json"}

    try:
        # Send a GET request to fetch file metadata
        response = requests.get(url, headers=headers, params=params, timeout=10)
        response.raise_for_status()

        file_data = response.json()

        # Extract the download URL from the response
        if "download_url" not in file_data:
            raise ValueError("No download URL found in the response.")

        raw_url = file_data["download_url"]

        return read_parquet(raw_url)

    except Timeout as e:
        raise Timeout(f"Request timed out: {str(e)}") from e
    except HTTPError as e:
        raise HTTPError(
            f"GitHub API request failed: {str(e)}", response=e.response
        ) from e
    except RequestException as e:
        raise RequestException(f"Request failed: {str(e)}") from e
    except EmptyDataError as e:
        raise EmptyDataError(f"Failed to read parquet file: {str(e)}") from e


def _merge_metadata(model, remote_data: DataFrame, key: str, columns: dict) -> None:
    """Refresh remote-owned columns, preserving local state and missing records.

    Keys identify assets independently of their database IDs. Include pending
    inserts because the shared session has autoflush disabled and the caller
    controls when updates are committed.
    """
    records = {getattr(record, key): record for record in session.query(model).all()}
    records.update(
        (getattr(record, key), record)
        for record in session.new
        if isinstance(record, model)
    )
    for _, row in remote_data.iterrows():
        metadata = {attribute: row[column] for attribute, column in columns.items()}
        if hasattr(model, "display_name"):
            column = (
                "name" if model in (SleeveModel, SleeveOcgModel) else "display_name"
            )
            if column in remote_data.columns:
                value = row[column]
                metadata["display_name"] = None if isna(value) else value
        identity = metadata[key]
        record = records.get(identity)
        if record is None:
            record = model(**metadata)
            session.add(record)
            records[identity] = record
        else:
            for attribute, value in metadata.items():
                setattr(record, attribute, value)


def update_sleeves() -> None:
    """Merge TCG and OCG sleeves while preserving local asset state."""
    datasets = (
        (SleeveModel, get_github_parquet_file("data/sleeves.parquet")),
        (SleeveOcgModel, get_github_parquet_file("data/sleeves_ocg.parquet")),
    )
    for model, remote_data in datasets:
        _merge_metadata(model, remote_data, "bundle", {"bundle": "bundle"})


def update_cards() -> None:
    """Refresh original TCG/OCG card text and indices, keeping saved edits."""
    datasets = (
        (CardModel, get_github_parquet_file("data/cards.parquet")),
        (CardOcgModel, get_github_parquet_file("data/cards_ocg.parquet")),
    )
    for model, remote_data in datasets:
        _merge_metadata(
            model,
            remote_data,
            "bundle",
            {
                "bundle": "bundle",
                "name": "name",
                "description": "description",
                "data_index": "data_index",
            },
        )


def update_faces() -> None:
    """Refresh face keys by name, keeping local state.

    Keys are Unity path IDs inside data.unity3d and shift when the game
    updates, while names stay stable. Both columns are unique, so release
    every key that is about to move or be claimed before applying the new
    ones; otherwise the flush can collide with a key still held by another row.
    """
    remote_data = get_github_parquet_file("data/faces.parquet")
    if len(remote_data):
        remote_keys = dict(zip(remote_data["name"], remote_data["key"]))
        claimed = set(remote_keys.values())
        moving = [
            face
            for face in session.query(FaceModel).all()
            if face.key != remote_keys.get(face.name, face.key)
            or (face.name not in remote_keys and face.key in claimed)
        ]
        for face in moving:
            face.key = -face.id
        if moving:
            session.flush()
    _merge_metadata(FaceModel, remote_data, "name", {"name": "name", "key": "key"})


def update_wallpapers() -> None:
    """Refresh wallpaper bundles by name, keeping local state."""
    _merge_metadata(
        WallpaperModel,
        get_github_parquet_file("data/wallpapers.parquet"),
        "name",
        {
            "name": "name",
            "bundle_icon": "icon",
            "bundle_background": "back",
            "bundle_foreground": "front",
        },
    )


def update_fields() -> None:
    """Refresh field orientation and board metadata by bundle, keeping local state.

    Older metadata has no board rectangle columns; missing values are stored
    as null so replacement falls back to the fixed crop areas.
    """
    remote_data = get_github_parquet_file("data/fields.parquet")
    columns = {"bundle": "bundle", "flipped": "flipped", "bottom": "bottom"}
    edges = [edge for edge in FIELD_BOARD_EDGES if edge in remote_data.columns]
    if edges:
        remote_data = remote_data.copy()
        for edge in edges:
            values = remote_data[edge].astype(object)
            remote_data[edge] = values.where(values.notna(), None)
            columns[edge] = edge
    _merge_metadata(FieldModel, remote_data, "bundle", columns)


def update_icons() -> None:
    """Refresh player icon bundles by name, keeping local state."""
    _merge_metadata(
        IconModel,
        get_github_parquet_file("data/icons.parquet"),
        "name",
        {
            "name": "name",
            "bundle_small": "small",
            "bundle_medium": "medium",
            "bundle_big": "large",
        },
    )


def update_boxes() -> None:
    """Refresh deck box bundles by name, keeping local state."""
    _merge_metadata(
        DeckBoxModel,
        get_github_parquet_file("data/deck_boxes.parquet"),
        "name",
        {
            "name": "name",
            "small": "small",
            "medium": "medium",
            "o_medium": "o_medium",
            "r_medium": "r_medium",
            "large": "large",
            "o_large": "o_large",
            "r_large": "r_large",
        },
    )


def update_card_metadata() -> None:
    """Refresh metadata file bundles by name, preserving cached file data."""
    _merge_metadata(
        CardMetadataModel,
        get_github_parquet_file("data/metadata.parquet"),
        "name",
        {"name": "name", "bundle": "bundle"},
    )


def update_coins() -> None:
    """Refresh coin bundles by name, keeping local state."""
    _merge_metadata(
        CoinModel,
        get_github_parquet_file("data/coins.parquet"),
        "name",
        {
            "name": "name",
            "bundle_small": "small",
            "bundle_medium": "medium",
            "bundle_big": "large",
        },
    )


def update_card_icons() -> None:
    """Refresh card icon atlas coordinates by name, keeping local state.

    The ETL exports sub-pixel sprite rectangles; Pillow needs whole pixels.
    """
    remote_data = get_github_parquet_file("data/card_icons.parquet")
    coordinates = [c for c in ("x", "y", "width", "height") if c in remote_data]
    if len(remote_data) and coordinates:
        remote_data = remote_data.copy()
        # Half-up, matching SQLite ROUND() in the startup migration.
        remote_data[coordinates] = (
            (remote_data[coordinates] + 0.5).floordiv(1).astype(int)
        )
    _merge_metadata(
        CardIconModel,
        remote_data,
        "name",
        {"name": "name", "x": "x", "y": "y", "width": "width", "height": "height"},
    )


def _optional_parquet(path: str):
    """Download an ETL file that older metadata sources do not publish."""
    try:
        return get_github_parquet_file(path)
    except HTTPError as error:
        if error.response is not None and error.response.status_code == 404:
            return None
        raise


def update_music() -> bool:
    """Refresh music tracks by bundle, keeping favorites and backups.

    Lengths and loop points arrive in samples and are stored in seconds.
    Returns False when the metadata source has no music file yet.
    """
    remote_data = _optional_parquet("data/music.parquet")
    if remote_data is None:
        return False
    rows = []
    for row in remote_data.to_dict("records"):
        values = {k: None if isna(v) else v for k, v in row.items()}
        rate = values.get("sample_rate") or 48000
        loop_start, loop_end = values.get("loop_start"), values.get("loop_end")
        has_loop = loop_start is not None and loop_end is not None
        rows.append(
            {
                "bundle": str(values["bundle"]),
                "name": str(values["name"]),
                "display_name": track_label(
                    str(values["name"]), values.get("track_set"), values.get("stage")
                ),
                "category": values.get("category"),
                "stage": values.get("stage"),
                "track_set": values.get("track_set"),
                "duration": (
                    None
                    if values.get("duration") is None
                    else float(values["duration"])
                ),
                "loop_start": float(loop_start) / rate if has_loop else None,
                "loop_end": (float(loop_end) + 1) / rate if has_loop else None,
            }
        )
    columns = [
        "bundle",
        "name",
        "category",
        "stage",
        "track_set",
        "duration",
        "loop_start",
        "loop_end",
    ]
    _merge_metadata(
        MusicModel,
        DataFrame(rows, columns=columns + ["display_name"]).astype(object),
        "bundle",
        {column: column for column in columns},
    )
    return True


def update_summon_animations(remote_data=None, db_session=None) -> bool:
    """Atomically merge composite identities without touching local edit records.

    A missing optional ETL file is supported; malformed existing data is an error.
    The caller owns the outer transaction, like other metadata refresh functions.
    """
    from database.models import SummonAnimationAssetModel
    from unity.summon_metadata import COLUMNS, identity, validate_row

    target = db_session if db_session is not None else session
    if remote_data is None:
        try:
            remote_data = get_github_parquet_file("data/summon_animations.parquet")
        except HTTPError as error:
            if error.response is not None and error.response.status_code == 404:
                return False
            raise
    if set(COLUMNS) - set(remote_data.columns):
        raise ValueError("Summon animation dataset has missing columns.")
    rows, seen = [], set()
    for values in remote_data.to_dict("records"):
        row = validate_row({k: None if isna(values[k]) else values[k] for k in COLUMNS})
        key = identity(row)
        if key in seen:
            raise ValueError("Duplicate summon component identity in dataset.")
        seen.add(key)
        rows.append(row)
    connection = target.connection()
    if (
        connection.dialect.name == "sqlite"
        and not connection.connection.driver_connection.in_transaction
    ):
        # SQLite otherwise commits an outermost SAVEPOINT on release.
        connection.exec_driver_sql("BEGIN")
    with target.begin_nested():
        records = {
            identity({k: getattr(record, k) for k in COLUMNS}): record
            for record in target.query(SummonAnimationAssetModel).all()
        }
        for row in rows:
            record = records.get(identity(row))
            if record is None:
                target.add(SummonAnimationAssetModel(**row))
            else:
                for key, value in row.items():
                    setattr(record, key, value)
    return True
