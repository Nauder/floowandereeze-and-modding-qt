"""Card face editing.

The game reads card faces from the downloaded CardPictureSetting bundle, as
``card_frameNN`` textures. Copies also remain in ``data.unity3d``, but the game
no longer uses them, so editing those changes nothing on screen.

Each texture name appears twice in the bundle, once per quality level, and both
are edited together. The ETL's face keys are path IDs in ``data.unity3d``, so
faces are always found by texture name instead.
"""

from os import makedirs
from os.path import join, isfile

from PIL import Image
from UnityPy.enums import TextureFormat
from typing_extensions import override

from services.unity_service import UnityService
from unity.bundle_io import load_bundle, save_bundle
from unity.unity_utils import prepare_environment
from util.constants import APP_CONFIG
from util.image_utils import convert_image, slugify

# Bundles are named after the CRC32 of their asset path, so this name is stable:
# crc32("Card/ScriptableObjects/CardPictureSetting").
FACE_BUNDLE = "0e5c5d56"

# Face names (as stored in the database) to their texture names.
FACE_TEXTURES = {
    "Normal": "card_frame00",
    "Effect": "card_frame01",
    "Ritual": "card_frame02",
    "Fusion": "card_frame03",
    "Spell": "card_frame07",
    "Trap": "card_frame08",
    "Token": "card_frame09",
    "Synchro": "card_frame10",
    "Xyz": "card_frame12",
    "Normal Pendulum": "card_frame13",
    "Effect Pendulum": "card_frame14",
    "Xyz Pendulum": "card_frame15",
    "Synchro Pendulum": "card_frame16",
    "Fusion Pendulum": "card_frame17",
    "Link": "card_frame18",
    "Ritual Pendulum": "card_frame19",
}

# Original faces are 704x1024; edited ones keep roughly the same shape.
FACE_ASPECT = 704 / 1024
FACE_ASPECT_TOLERANCE = 0.03


class FaceTextureError(ValueError):
    """The face texture can't be found, or a backup doesn't hold a face."""


def face_bundle_path() -> str:
    """Path of the bundle holding the card faces, preferring LocalData."""
    path = prepare_environment(False, FACE_BUNDLE)
    if not isfile(path):
        streaming = prepare_environment(True, FACE_BUNDLE)
        if isfile(streaming):
            return streaming
    return path


def texture_name(face_name: str) -> str:
    """Texture name of a face, rejecting names the editor doesn't know."""
    try:
        return FACE_TEXTURES[face_name]
    except KeyError:
        raise FaceTextureError(f"Unknown card face: {face_name}") from None


def find_face_textures(env, faces) -> dict[str, list]:
    """Map face names to their Texture2D objects, largest copy first.

    Faces this editor doesn't know, and faces whose texture is missing, are
    left out.
    """
    wanted = {FACE_TEXTURES[name]: name for name in faces if name in FACE_TEXTURES}
    found: dict[str, list] = {}
    for obj in env.objects:
        if obj.type.name != "Texture2D":
            continue
        name = obj.peek_name()
        if name in wanted:
            found.setdefault(wanted[name], []).append(obj)

    def area(obj):
        data = obj.read()
        return data.m_Width * data.m_Height

    for objects in found.values():
        if len(objects) > 1:
            objects.sort(key=area, reverse=True)
    return found


def is_face_image(image: Image.Image) -> bool:
    """Whether an image has the shape of a card face."""
    width, height = image.size
    return bool(height) and abs(width / height - FACE_ASPECT) <= (
        FACE_ASPECT * FACE_ASPECT_TOLERANCE
    )


def is_valid_backup(path: str) -> bool:
    """Backups taken with stale keys hold other textures; reject those."""
    if not isfile(path):
        return False
    with Image.open(path) as image:
        return is_face_image(image)


class FaceService(UnityService):
    """Edit card faces in the bundle the game reads them from."""

    def __init__(self):
        super().__init__("faces")
        self.name = None

    def _find(self, env) -> list:
        if self.name is None:
            raise FaceTextureError("No card face selected.")
        objects = find_face_textures(env, [self.name]).get(self.name)
        if not objects:
            raise FaceTextureError(
                f"Could not find the {texture_name(self.name)} texture for the "
                f"{self.name} face. The game files may have changed."
            )
        return objects

    @override
    def replace_bundle(self) -> None:
        """Write image_path into every copy of the selected face."""
        path = face_bundle_path()
        env = load_bundle(path)
        image = convert_image(self.image_path)

        full_size = None
        for obj in self._find(env):
            data = obj.read()
            size = (data.m_Width, data.m_Height)
            full_size = full_size or size
            # Lower quality copies keep their own size.
            copy = (
                image
                if size == full_size
                else image.resize(size, Image.Resampling.LANCZOS)
            )
            data.m_Width, data.m_Height = copy.size
            data.set_image(img=copy, target_format=TextureFormat.RGBA32)
            data.save()

        save_bundle(env, path, APP_CONFIG.packer)

    @override
    def extract_texture(self, name: str, field=False, miss=False, backup=False) -> None:
        """Save the face texture to images/faces, or backups/faces."""
        del field, miss  # Faces are all in one bundle.
        image = self._find(load_bundle(face_bundle_path()))[0].read().image
        folder = join("backups" if backup else "images", self.subfolder)
        makedirs(folder, exist_ok=True)
        image.save(join(folder, slugify(name) + ".png"))

    def backup_path(self, name: str) -> str:
        """Where the original texture of a face is backed up."""
        return join("backups", self.subfolder, slugify(name) + ".png")

    def has_valid_backup(self, name: str) -> bool:
        """Whether the face has a backup that holds a card face."""
        return is_valid_backup(self.backup_path(name))

    @override
    def restore_asset(self, backup_name=None) -> bool:
        """Restore a backup, rejecting ones that do not hold a card face."""
        backup_path = join("backups", self.subfolder, f"{backup_name}.png")
        if not isfile(backup_path):
            return False
        if not is_valid_backup(backup_path):
            raise FaceTextureError(
                f"The {self.name} backup is not a card face; it was taken with "
                "outdated data. Verify the game files in Steam to get the "
                "original face back."
            )
        return super().restore_asset(backup_name)

    def fetch_images(self, faces, size: tuple[int, int]) -> dict:
        """Load resized face images by name, reading the bundle once."""
        found = find_face_textures(load_bundle(face_bundle_path()), faces)
        return {face: obj[0].read().image.resize(size) for face, obj in found.items()}
