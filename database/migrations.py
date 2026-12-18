"""
Database migration utilities for handling schema changes between versions.
This module ensures that database schema changes are applied automatically
when users update to a new version of the application.
"""

import logging
import sqlite3
from typing import List

logger = logging.getLogger(__name__)


def get_columns(cursor, table_name: str) -> List[str]:
    """Get list of column names for a table."""
    cursor.execute(f"PRAGMA table_info({table_name})")
    return [column[1] for column in cursor.fetchall()]


def run_migrations(db_path: str = "database.db") -> None:
    """
    Run all necessary database migrations.

    This function checks the current database schema and applies
    any missing migrations to bring it up to the latest version.
    """
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Migration 1: Add background_mode column to app_config
        columns = get_columns(cursor, "app_config")
        if "background_mode" not in columns:
            logger.info("Migrating database: Adding background_mode column")
            cursor.execute(
                "ALTER TABLE app_config ADD COLUMN background_mode VARCHAR(10) DEFAULT 'stretched'"
            )
            conn.commit()
            logger.info("Migration completed: background_mode column added")

        # Migration 2: Persist the selected card/sleeve data region.
        columns = get_columns(cursor, "app_config")
        if "asset_region" not in columns:
            logger.info("Migrating database: Adding asset_region column")
            cursor.execute(
                "ALTER TABLE app_config ADD COLUMN asset_region VARCHAR(3) DEFAULT 'tcg'"
            )
            conn.commit()
            logger.info("Migration completed: asset_region column added")

        # Migration 3: Human-readable names, separate from stable asset codes.
        for table in ("sleeve", "sleeve_ocg", "icon", "card_icon", "coin", "deck_box"):
            columns = get_columns(cursor, table)
            if columns and "display_name" not in columns:
                cursor.execute(
                    f"ALTER TABLE {table} ADD COLUMN display_name VARCHAR(255)"
                )
        conn.commit()

        # Metadata sources are configurable without resetting existing databases.
        columns = get_columns(cursor, "app_config")
        for name, definition in (
            (
                "metadata_repository",
                "VARCHAR(150) DEFAULT 'Nauder/floowandereeze-and-modding-etl'",
            ),
            ("metadata_branch", "VARCHAR(255) DEFAULT ''"),
            ("metadata_last_source", "TEXT"),
        ):
            if name not in columns:
                cursor.execute(f"ALTER TABLE app_config ADD COLUMN {name} {definition}")
        conn.commit()

        # Older card icon tables predate persisted atlas coordinates. Keep their
        # IDs and local state, then force Check to fetch real atlas dimensions
        # even when the saved metadata version already matches the remote one.
        columns = get_columns(cursor, "card_icon")
        missing_coordinates = [
            name for name in ("width", "height", "x", "y") if name not in columns
        ]
        if columns and missing_coordinates:
            logger.info("Migrating database: Adding card icon atlas coordinates")
            cursor.execute("BEGIN")
            for name in missing_coordinates:
                cursor.execute(
                    f"ALTER TABLE card_icon ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0"
                )
            cursor.execute("UPDATE app_config SET version = NULL")
            conn.commit()

        # Fields gained the board rectangle detected by the ETL. Reset the
        # saved metadata version so the next Check downloads the rectangles.
        columns = get_columns(cursor, "field")
        missing_edges = [
            name
            for name in ("board_left", "board_top", "board_right", "board_bottom")
            if name not in columns
        ]
        if columns and missing_edges:
            logger.info("Migrating database: Adding field board rectangles")
            cursor.execute("BEGIN")
            for name in missing_edges:
                cursor.execute(f"ALTER TABLE field ADD COLUMN {name} FLOAT")
            cursor.execute("UPDATE app_config SET version = NULL")
            conn.commit()

        # UnityPy only writes "none", "lz4" and "lzma". Databases created
        # before the default was corrected stored "LZ4", and older versions
        # offered LZ4HC and LZHAM, which made every bundle write fail.
        if "packer" in get_columns(cursor, "app_config"):
            cursor.execute(
                "UPDATE app_config SET packer = CASE "
                "WHEN lower(packer) IN ('none', 'lzma', 'lz4') THEN lower(packer) "
                "ELSE 'lz4' END "
                "WHERE packer IS NULL OR packer NOT IN ('none', 'lzma', 'lz4')"
            )
            conn.commit()

        # Atlas coordinates are sub-pixel floats in the ETL data, but Pillow
        # needs whole pixels to crop, resize and paste card icons.
        columns = get_columns(cursor, "card_icon")
        coordinates = [c for c in ("x", "y", "width", "height") if c in columns]
        if coordinates:
            cursor.execute(
                "UPDATE card_icon SET "
                + ", ".join(f"{c} = CAST(ROUND({c}) AS INTEGER)" for c in coordinates)
                + " WHERE "
                + " OR ".join(f"typeof({c}) = 'real'" for c in coordinates)
            )
            conn.commit()

        # New tables are additive and preserve existing assets and local edits.
        from database.models import (
            MusicModel,
            SummonAnimationAssetModel,
            SummonAnimationEditModel,
        )
        from sqlalchemy.schema import CreateTable
        from sqlalchemy.dialects.sqlite import dialect

        for model in (SummonAnimationAssetModel, SummonAnimationEditModel, MusicModel):
            cursor.execute(
                str(
                    CreateTable(model.__table__, if_not_exists=True).compile(
                        dialect=dialect()
                    )
                )
            )
        conn.commit()

        # Add future migrations here following the same pattern
        # Migration 3: Example for future use
        # if "some_future_column" not in get_columns(cursor, "some_table"):
        #     cursor.execute("ALTER TABLE some_table ADD COLUMN some_future_column ...")
        #     conn.commit()

        conn.close()
    except sqlite3.Error:
        logger.exception("Database migration failed")
        if "conn" in locals():
            conn.close()
        # Don't re-raise the exception - we want the app to continue even if migration fails
        # The user might not be able to use new features, but at least the app will run
