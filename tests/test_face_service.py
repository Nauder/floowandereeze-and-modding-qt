"""Card faces are found by texture name; stale path IDs must never be written."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from services import face_service
from services.face_service import FaceService, FaceTextureError, find_face_textures


def texture(path_id, name, size=(704, 1024)):
    data = SimpleNamespace(m_Name=name, m_Width=size[0], m_Height=size[1])
    return SimpleNamespace(
        path_id=path_id,
        type=SimpleNamespace(name="Texture2D"),
        peek_name=lambda: name,
        read=lambda: data,
    )


ENV = SimpleNamespace(
    objects=[
        texture(888, "Timer_c001_BaseColor", (512, 512)),
        texture(1002, "card_frame07"),
        texture(1127, "card_frame07", (480, 700)),
        texture(1259, "card_frame01", (480, 700)),
        texture(1292, "card_frame_ext"),
        texture(1300, "card_frame01"),
    ]
)


class FindFaceTests(unittest.TestCase):
    def test_stale_key_resolves_by_name_to_the_full_size_texture(self):
        # 888 was card_frame01 in older data; it is now another texture.
        found = find_face_textures(ENV, {"Effect": 888})
        self.assertEqual(found["Effect"].path_id, 1300)

    def test_key_breaks_ties_between_copies_of_a_texture(self):
        # An edited face can be smaller than the unused copy.
        found = find_face_textures(ENV, {"Effect": 1259, "Spell": 1002})
        self.assertEqual(found["Effect"].path_id, 1259)
        self.assertEqual(found["Spell"].path_id, 1002)

    def test_missing_texture_is_left_out_and_unknown_faces_rejected(self):
        self.assertEqual(find_face_textures(ENV, {"Link": 1142}), {})
        # A face added by newer data is skipped in lists, refused for edits.
        self.assertEqual(find_face_textures(ENV, {"New Frame": 1292}), {})
        service = FaceService()
        service.name, service.key = "New Frame", 1292
        with self.assertRaises(FaceTextureError):
            service._find(ENV)

    def test_service_refuses_to_write_when_the_texture_is_missing(self):
        service = FaceService()
        service.name, service.key = "Link", 888
        with (
            patch.object(face_service, "unity_load", return_value=ENV),
            patch.object(face_service, "unity_file_path", return_value="data"),
            patch("builtins.open") as write,
        ):
            with self.assertRaises(FaceTextureError):
                service.replace_bundle()
        write.assert_not_called()


class FaceBackupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def image(self, name, size):
        path = self.root / name
        Image.new("RGBA", size).save(path)
        return str(path)

    def test_only_face_shaped_backups_are_valid(self):
        self.assertTrue(face_service.is_valid_backup(self.image("a.png", (704, 1024))))
        self.assertTrue(face_service.is_valid_backup(self.image("b.png", (256, 375))))
        self.assertFalse(face_service.is_valid_backup(self.image("c.png", (512, 512))))
        self.assertFalse(face_service.is_valid_backup(str(self.root / "missing.png")))

    def test_restore_rejects_a_backup_of_another_texture(self):
        service = FaceService()
        service.name = "Effect"
        with (
            patch.object(
                face_service, "join", return_value=self.image("e.png", (512, 512))
            ),
            patch.object(service, "replace_bundle") as replace,
        ):
            with self.assertRaises(FaceTextureError):
                service.restore_asset("effect")
        replace.assert_not_called()


if __name__ == "__main__":
    unittest.main()
