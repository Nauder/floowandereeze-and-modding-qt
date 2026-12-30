"""Field replacement uses the board rectangle detected by the ETL."""

import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pandas import DataFrame
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import objects

# Importing the models creates their tables. Keep that away from database.db.
with patch.object(objects, "engine", create_engine("sqlite:///:memory:")):
    from database import models
    from services import update_service

from database.migrations import run_migrations
from util.enums import FieldCoordinates
from util.image_utils import field_board_box

RECTANGLE = {
    "board_left": 0.0,
    "board_top": 0.4448,
    "board_right": 1.0,
    "board_bottom": 0.7935,
}


def make_field(bottom=False, flipped=False, **edges):
    """A field with the given layout and, optionally, a board rectangle."""
    return SimpleNamespace(
        bottom=bottom,
        flipped=flipped,
        **{edge: edges.get(edge) for edge in RECTANGLE},
    )


class FieldBoardBoxTests(unittest.TestCase):
    def test_rectangle_is_used_at_any_resolution(self):
        field = make_field(bottom=True, **RECTANGLE)
        self.assertEqual(field_board_box(field, (2048, 2048)), (0, 911, 2048, 1625))
        self.assertEqual(field_board_box(field, (1024, 1024)), (0, 455, 1024, 813))

    def test_without_rectangle_the_fixed_areas_are_kept_for_2048_textures(self):
        layouts = {
            (False, False): FieldCoordinates.TOP,
            (False, True): FieldCoordinates.FLIPPED,
            (True, False): FieldCoordinates.BOTTOM,
            (True, True): FieldCoordinates.BOTTOM_FLIPPED,
        }
        for (bottom, flipped), preset in layouts.items():
            with self.subTest(bottom=bottom, flipped=flipped):
                field = make_field(bottom, flipped)
                self.assertEqual(field_board_box(field, (2048, 2048)), preset.value)

    def test_without_rectangle_the_fixed_areas_scale_to_the_texture(self):
        field = make_field(flipped=True)
        self.assertEqual(field_board_box(field, (1024, 1024)), (0, 156, 1024, 512))

    def test_incomplete_or_invalid_rectangles_fall_back(self):
        preset = FieldCoordinates.TOP.value
        cases = {
            "partial": {**RECTANGLE, "board_left": None},
            "not a number": {**RECTANGLE, "board_top": float("nan")},
            "empty": {**RECTANGLE, "board_bottom": RECTANGLE["board_top"]},
            "inverted": {**RECTANGLE, "board_left": 1.0, "board_right": 0.0},
        }
        for name, edges in cases.items():
            with self.subTest(name):
                field = make_field(**edges)
                self.assertEqual(field_board_box(field, (2048, 2048)), preset)

    def test_rectangle_is_clamped_to_the_texture(self):
        field = make_field(
            board_left=-0.01, board_top=0.1, board_right=1.01, board_bottom=0.5
        )
        self.assertEqual(field_board_box(field, (2048, 2048)), (0, 205, 2048, 1024))

    def test_models_without_board_attributes_fall_back(self):
        field = SimpleNamespace(bottom=False, flipped=True)
        self.assertEqual(
            field_board_box(field, (2048, 2048)), FieldCoordinates.FLIPPED.value
        )


class UpdateFieldsTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        objects.base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine, autoflush=False)()
        self.patch = patch.object(update_service, "session", self.session)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.session.close()
        self.engine.dispose()

    def update(self, remote: DataFrame):
        with patch.object(
            update_service, "get_github_parquet_file", return_value=remote
        ):
            update_service.update_fields()
        self.session.commit()

    def test_rectangles_are_stored_and_missing_ones_are_null(self):
        self.session.add(models.FieldModel(bundle="aaaaaaaa", favorite=True))
        self.session.commit()
        self.update(
            DataFrame(
                {
                    "bottom": [True, True],
                    "flipped": [False, False],
                    "bundle": ["aaaaaaaa", "bbbbbbbb"],
                    "display_name": ["Detected", "Labelled"],
                    "layout_source": ["detected", "previous"],
                    **{
                        edge: [value, float("nan")] for edge, value in RECTANGLE.items()
                    },
                }
            )
        )
        detected = self.session.query(models.FieldModel).filter_by(bundle="aaaaaaaa")
        detected = detected.one()
        self.assertTrue(detected.favorite)
        self.assertTrue(detected.bottom)
        for edge, value in RECTANGLE.items():
            self.assertAlmostEqual(getattr(detected, edge), value)
        labelled = self.session.query(models.FieldModel).filter_by(bundle="bbbbbbbb")
        labelled = labelled.one()
        for edge in RECTANGLE:
            self.assertIsNone(getattr(labelled, edge))

    def test_metadata_without_rectangles_still_updates(self):
        self.update(
            DataFrame({"bottom": [False], "flipped": [True], "bundle": ["cccccccc"]})
        )
        field = self.session.query(models.FieldModel).one()
        self.assertTrue(field.flipped)
        self.assertIsNone(field.board_left)


class FieldMigrationTests(unittest.TestCase):
    def test_board_columns_are_added_once_and_force_a_metadata_refresh(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "fields.db")
            with closing(sqlite3.connect(path)) as connection:
                connection.execute(
                    "CREATE TABLE app_config (id INTEGER PRIMARY KEY, version VARCHAR(100))"
                )
                connection.execute("INSERT INTO app_config VALUES (1, '2026-12-09')")
                connection.execute(
                    "CREATE TABLE field (id INTEGER PRIMARY KEY, bundle VARCHAR(8), "
                    "bottom BOOLEAN, flipped BOOLEAN)"
                )
                connection.execute("INSERT INTO field VALUES (1, 'aaaaaaaa', 0, 1)")
                connection.commit()

            run_migrations(path)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(
                    connection.execute(
                        "SELECT bundle, flipped, board_left, board_top, board_right, "
                        "board_bottom FROM field"
                    ).fetchone(),
                    ("aaaaaaaa", 1, None, None, None, None),
                )
                self.assertIsNone(
                    connection.execute("SELECT version FROM app_config").fetchone()[0]
                )
                connection.execute("UPDATE app_config SET version = '2026-12-16'")
                connection.commit()

            run_migrations(path)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(
                    connection.execute("SELECT version FROM app_config").fetchone()[0],
                    "2026-12-16",
                )


class FieldReplacementTests(unittest.TestCase):
    def test_image_is_pasted_into_the_board_rectangle(self):
        from services import field_service

        texture = Image.new("RGBA", (1024, 1024), (0, 0, 0, 255))
        data = MagicMock(m_Name="Mat_032_01_BaseColor_near")
        data.image = texture
        obj = MagicMock()
        obj.type.name = "Texture2D"
        obj.read.return_value = data
        env = MagicMock(objects=[obj])
        env.file.save.return_value = b"bundle"
        field = make_field(flipped=True, **RECTANGLE)
        query = MagicMock()
        query.where.return_value.first.return_value = field

        with tempfile.TemporaryDirectory() as folder:
            bundle_path = os.path.join(folder, "bundle")
            image_path = os.path.join(folder, "field.png")
            Image.new("RGBA", (64, 32), (255, 0, 0, 255)).save(image_path)
            with (
                patch.object(
                    field_service, "prepare_environment", return_value=bundle_path
                ),
                patch.object(field_service, "load_bundle", return_value=env),
                patch.object(field_service.session, "query", return_value=query),
            ):
                service = field_service.FieldService()
                service.bundle = "aaaaaaaa"
                service.image_path = image_path
                service.replace_bundle()

        pasted = data.set_image.call_args.kwargs["img"]
        self.assertEqual(pasted.size, (1024, 1024))
        # Inside the rectangle (rows 455..812) the image replaces the texture.
        self.assertEqual(pasted.getpixel((512, 456)), (255, 0, 0, 255))
        self.assertEqual(pasted.getpixel((512, 812)), (255, 0, 0, 255))
        # Outside it the original texture is kept.
        self.assertEqual(pasted.getpixel((512, 454)), (0, 0, 0, 255))
        self.assertEqual(pasted.getpixel((512, 813)), (0, 0, 0, 255))


if __name__ == "__main__":
    unittest.main()
