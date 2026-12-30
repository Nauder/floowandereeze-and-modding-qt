"""Unity Service Module.

This module provides an abstract base class for Unity asset bundle manipulation.
It includes common functionality for extracting textures, creating backups, and restoring
assets from Unity bundles used in Yu-Gi-Oh! Master Duel.
"""

from abc import ABC, abstractmethod
from os import makedirs
from os.path import join, isfile
from shutil import copyfile

from UnityPy import load as unity_load

from unity.unity_utils import prepare_environment
from util.constants import APP_CONFIG
from util.image_utils import slugify


class UnityService(ABC):
    """
    UnityService class provides methods for fetching and replacing images from Unity asset bundles.
    """

    def __init__(self, subfolder: str) -> None:
        self.bundle = None
        self.subfolder: str = subfolder
        self.image_path: str | None = None

    @abstractmethod
    def replace_bundle(self) -> None:
        """
        Replaces a Unity asset bundle with a new image.

        :return: None
        :raises NotImplementedError: This method is not implemented in the base class.
        """

    def extract_texture(self, name: str, field=False, miss=False) -> None:
        """
        Extracts a texture from a Unity bundle.

        :param name: The name of the texture to extract.
        :param field: If the bundle is a field or not.
        :param miss: A boolean value indicating if the extraction failed to find the bundle in the
        LocalData folder.
        :return: None
        """
        self.extract_asset_texture(name, "images", field, miss)

    def create_backup(self, name: str, field=False, miss=False) -> None:
        """
        Creates a backup of a Unity asset bundle.

        :param name: The name of the texture to extract.
        :param field: If the bundle is a field or not.
        :param miss: A boolean value indicating if the extraction failed to find the bundle in the
        LocalData folder.
        :return: None

        """
        self.extract_asset_texture(name, "backups", field, miss)

    def extract_asset_texture(
        self, name: str, folder: str, field=False, miss=False
    ) -> None:
        """
        Extracts a texture from a Unity bundle.

        :param field: If the bundle is a field or not.
        :param name: The name of the texture to extract.
        :param miss: Skip LocalData and only look in the streaming assets.
        :return: None
        :raises FileNotFoundError: If the texture is in neither place.
        """
        # Some cards are only in the game's streaming assets, not in LocalData.
        for source in (True,) if miss else (False, True):
            for obj in unity_load(prepare_environment(source, self.bundle)).objects:
                if obj.type.name != "Texture2D":
                    continue
                data = obj.read()
                if field and "01_BaseColor_near" not in data.m_Name:
                    continue
                makedirs(join(folder, self.subfolder), exist_ok=True)
                data.image.save(join(folder, self.subfolder, slugify(name) + ".png"))
                return
        raise FileNotFoundError(
            f"No texture found for {name} in your game data. "
            "Complete the in-game download first."
        )

    def has_backup(self, name: str) -> bool:
        """Whether an original is saved; a second backup would overwrite it."""
        return isfile(join("backups", self.subfolder, slugify(name) + ".png"))

    def restore_asset(self, backup_name=None) -> bool:
        """
        Restores a backup of a Unity asset bundle.

        :param backup_name: The name of the backup to restore.
        :return: A boolean value indicating if the backup was restored successfully.
        """

        backup_path = join(
            "backups", self.subfolder, f"{backup_name or self.bundle}.png"
        )
        if isfile(backup_path):
            current_image = self.image_path
            self.image_path = backup_path
            self.replace_bundle()
            self.image_path = current_image
            return True
        return False

    def copy_bundle(self) -> None:
        """
        Copies the current bundle to the bundles folder.
        """
        self.create_bundle_copy("bundles")

    def create_bundle_copy(self, folder="bundles") -> None:
        """
        Creates a copy of the current bundle in the specified folder.

        :param folder: The folder to create the copy in.
        :return: None
        """

        makedirs(join(folder, self.subfolder), exist_ok=True)

        copyfile(
            join(APP_CONFIG.game_path, "0000", self.bundle[:2], self.bundle),
            join(folder, self.subfolder, self.bundle),
        )
