"""Card faces are edited by texture name, in the bundle the game reads."""

import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PIL import Image

from services import face_service
from services.face_service import FaceService, FaceTextureError, find_face_textures


def texture(path_id, name, size=(704, 1024)):
    data = MagicMock(m_Name=name, m_Width=size[0], m_Height=size[1])
    return SimpleNamespace(
        path_id=path_id,
        type=SimpleNamespace(name="Texture2D"),
        peek_name=lambda: name,
        read=lambda: data,
    )


def environment():
    return SimpleNamespace(
        objects=[
            texture(888, "Timer_c001_BaseColor", (512, 512)),
            texture(-5, "card_frame01", (480, 700)),
            texture(7, "card_frame01"),
            texture(9, "card_frame07"),
            texture(1292, "card_frame_ext"),
        ]
    )


class FindFaceTests(unittest.TestCase):
    def setUp(self):
        self.env = environment()
        self.service = FaceService()

    def replace(self):
        with (
            patch.object(face_service, "load_bundle", return_value=self.env),
            patch.object(face_service, "face_bundle_path", return_value="bundle"),
            patch.object(
                face_service,
                "convert_image",
                return_value=Image.new("RGBA", (1408, 2048)),
            ),
            patch.object(face_service, "save_bundle") as save,
        ):
            try:
                self.service.replace_bundle()
            finally:
                self.saved = save.called

    def test_bundle_name_is_the_hash_of_the_asset_path(self):
        path = b"Card/ScriptableObjects/CardPictureSetting"
        self.assertEqual(face_service.FACE_BUNDLE, f"{zlib.crc32(path):08x}")

    def test_faces_come_from_the_downloaded_bundle(self):
        with tempfile.TemporaryDirectory() as folder:
            local, streaming = Path(folder, "local"), Path(folder, "streaming")
            with patch.object(
                face_service,
                "prepare_environment",
                side_effect=lambda miss, _: str(streaming if miss else local),
            ):
                self.assertEqual(face_service.face_bundle_path(), str(local))
                streaming.touch()
                self.assertEqual(face_service.face_bundle_path(), str(streaming))
                local.touch()
                self.assertEqual(face_service.face_bundle_path(), str(local))

    def test_every_copy_is_found_largest_first(self):
        found = find_face_textures(self.env, ["Effect", "Link", "New Frame"])
        self.assertEqual([obj.path_id for obj in found.pop("Effect")], [7, -5])
        self.assertEqual(found, {})

    def test_replace_writes_every_copy_and_nothing_else(self):
        self.service.name = "Effect"
        self.replace()
        self.assertTrue(self.saved)
        sizes = {
            obj.path_id: obj.read().set_image.call_args.kwargs["img"].size
            for obj in self.env.objects
            if obj.read().set_image.called
        }
        # The lower quality copy keeps its size.
        self.assertEqual(sizes, {7: (1408, 2048), -5: (480, 700)})

    def test_service_refuses_to_write_unknown_or_missing_faces(self):
        for name in ("New Frame", "Link"):
            self.service.name = name
            with self.subTest(name), self.assertRaises(FaceTextureError):
                self.replace()
            self.assertFalse(self.saved)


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
