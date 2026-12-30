"""Card face editing.

Faces live in ``data.unity3d`` as ``card_frameNN`` textures. The ETL records
their path IDs as keys, but those IDs shift when the game updates, so a stale
key can point at an unrelated texture (the duel timer, effects, UI). Faces are
therefore always resolved by texture name; the key only breaks ties.
"""

from os import makedirs
from os.path import join, isfile

from PIL import Image
from UnityPy import load as unity_load
from UnityPy.enums import TextureFormat
from typing_extensions import override

from services.unity_service import UnityService
from util.constants import APP_CONFIG, FILE
from util.image_utils import convert_image, slugify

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


def unity_file_path() -> str:
    """Path of data.unity3d for the selected installation."""
    return join(APP_CONFIG.game_path[:-18], "masterduel_Data", FILE["UNITY"])


def texture_name(face_name: str) -> str:
    """Texture name of a face, rejecting names the editor doesn't know."""
    try:
        return FACE_TEXTURES[face_name]
    except KeyError:
        raise FaceTextureError(f"Unknown card face: {face_name}") from None


def find_face_textures(env, faces: dict[str, int | None]) -> dict:
    """Map face names to their Texture2D object readers in a loaded env.

    ``faces`` maps face names to their recorded keys. Each texture name has a
    full size copy and a smaller one, so prefer the recorded key when it is
    one of the matches and otherwise take the largest copy. Faces this editor
    doesn't know, and faces whose texture is missing, are left out.
    """
    wanted = {FACE_TEXTURES[name]: name for name in faces if name in FACE_TEXTURES}
    candidates: dict[str, list] = {}
    for obj in env.objects:
        if obj.type.name != "Texture2D":
            continue
        name = obj.peek_name()
        if name in wanted:
            candidates.setdefault(wanted[name], []).append(obj)

    found = {}
    for face, objects in candidates.items():
        by_key = [obj for obj in objects if obj.path_id == faces[face]]
        if by_key:
            found[face] = by_key[0]
        else:
            found[face] = max(
                objects, key=lambda obj: obj.read().m_Width * obj.read().m_Height
            )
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
    """Edit card faces in data.unity3d, located by texture name."""

    def __init__(self):
        super().__init__("faces")
        self.key = None
        self.name = None

    def _find(self, env):
        if self.name is None:
            raise FaceTextureError("No card face selected.")
        obj = find_face_textures(env, {self.name: self.key}).get(self.name)
        if obj is None:
            raise FaceTextureError(
                f"Could not find the {texture_name(self.name)} texture for the "
                f"{self.name} face. The game files may have changed."
            )
        return obj

    @override
    def replace_bundle(self) -> None:
        """Write image_path into the face texture, refusing stale lookups."""
        path = unity_file_path()
        env = unity_load(path)

        data = self._find(env).read()
        img = convert_image(self.image_path)
        data.m_Width, data.m_Height = img.size
        data.set_image(img=img, target_format=TextureFormat.RGBA32)
        data.save()

        with open(path, "wb") as f:
            f.write(env.file.save())

    @override
    def extract_texture(self, name: str, field=False, miss=False, backup=False) -> None:
        """Save the face texture to images/faces, or backups/faces."""
        del field, miss  # Faces live in data.unity3d, never in bundles.
        image = self._find(unity_load(unity_file_path())).read().image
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

    def fetch_images(self, faces: dict[str, int | None], size: tuple[int, int]):
        """Load resized face images by name, reading data.unity3d once."""
        found = find_face_textures(unity_load(unity_file_path()), faces)
        return {face: obj.read().image.resize(size) for face, obj in found.items()}
