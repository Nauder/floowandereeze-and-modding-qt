"""Read and change the shared overframe gate without changing other cards."""

from pathlib import Path
from hashlib import sha256
from tempfile import NamedTemporaryFile
import json
import os

from UnityPy import load as unity_load

from util.card_art import decode_full_art_entries, set_full_art_entry


class FullArtService:
    """Use verified live TextAssets; keep the original pairs for per-card undo."""

    # Fallbacks for data without the bundle; the ETL records the current one.
    KNOWN_BUNDLES = ("99f84cce", "22817d01", "a589d3b5")
    METADATA_NAME = "of_card_asset.bytes"
    # The gate is ~1.3 KB; leave generous room for many more overframe cards.
    MAX_GATE_BUNDLE_SIZE = 64 * 1024
    # Newest-first bundles checked automatically; about a second of work.
    QUICK_SEARCH_LIMIT = 300

    def __init__(self):
        self.path = None
        self.game_path = None
        self._searched = set()

    @staticmethod
    def _read(path):
        # Load bytes so UnityPy cannot keep a Windows file handle open during replace.
        env = unity_load(Path(path).read_bytes())
        for obj in env.objects:
            if obj.type.name == "TextAsset":
                asset = obj.read()
                if asset.m_Name.casefold() == "of_card_asset":
                    script = asset.m_Script
                    data = (
                        script.encode("utf-8", "surrogateescape")
                        if isinstance(script, str)
                        else bytes(script)
                    )
                    decode_full_art_entries(data)
                    return env, asset, data
        raise RuntimeError("The bundle does not contain the of_card_asset TextAsset.")

    @staticmethod
    def _roots(game_path):
        local = Path(game_path) / "0000"
        streaming = (
            Path(game_path).parent.parent
            / "masterduel_Data"
            / "StreamingAssets"
            / "AssetBundle"
        )
        return local, streaming

    def _valid(self, path):
        try:
            self._read(path)
        except (OSError, ValueError, RuntimeError):
            return False
        return True

    @classmethod
    def recorded_bundle(cls):
        """The gate bundle named in the ETL metadata, if it lists one."""
        # pylint: disable=import-outside-toplevel
        from database.models import CardMetadataModel
        from database.objects import session

        try:
            entry = (
                session.query(CardMetadataModel)
                .filter(CardMetadataModel.name == cls.METADATA_NAME)
                .first()
            )
        except Exception:  # pylint: disable=broad-exception-caught
            return None
        return entry.bundle if entry is not None else None

    def locate(self, game_path):
        """Find the gate: cached, recorded, known, remembered, then a search.

        Game updates move of_card_asset to new bundle names, so a hard-coded
        list alone goes stale. The bounded search keeps selecting a card fast
        even when the data is missing; search() covers the whole install.
        """
        if self.game_path != game_path:
            self.path = None
            self.game_path = game_path
        if self.path is not None:
            if self._valid(self.path):
                return self.path
            self.path = None
        bundles = dict.fromkeys((self.recorded_bundle(), *self.KNOWN_BUNDLES))
        candidates = [
            root / bundle[:2] / bundle
            for bundle in bundles
            if bundle
            for root in self._roots(game_path)
        ]
        remembered = self._remembered_location(game_path)
        if remembered is not None:
            candidates.append(remembered)
        for path in candidates:
            if path.is_file() and self._valid(path):
                return self._remember(path, game_path)
        if game_path not in self._searched:
            # Only once per session: a miss would otherwise repeat on every card.
            self._searched.add(game_path)
            found = self.search(game_path, limit=self.QUICK_SEARCH_LIMIT)
            if found is not None:
                return found
        raise RuntimeError(
            "Overframe data could not be located. Use Locate overframe data to "
            "search the game files or select the of_card_asset bundle."
        )

    def search(self, game_path, limit=None):
        """Scan small bundles, newest first, for the of_card_asset TextAsset.

        The gate is a tiny bundle and is rewritten by the update that moves
        it, so newest-first usually finds it within the first few dozen files.
        Returns the remembered path, or None when no bundle matches.
        """
        candidates = []
        for root in self._roots(game_path):
            if not root.is_dir():
                continue
            for path in root.glob("*/*"):
                try:
                    info = path.stat()
                except OSError:
                    continue
                if path.is_file() and info.st_size <= self.MAX_GATE_BUNDLE_SIZE:
                    candidates.append((info.st_mtime, path))
        candidates.sort(key=lambda item: item[0], reverse=True)
        for _, path in candidates[:limit]:
            if self._valid(path):
                return self._remember(path, game_path)
        return None

    def select_path(self, path, game_path):
        """Validate a user-selected bundle before remembering its location."""
        self._read(path)
        self._remember(Path(path), game_path)

    @staticmethod
    def _location_path(game_path):
        account = sha256(str(Path(game_path).resolve()).encode()).hexdigest()[:16]
        return Path("local") / "full_art" / f"{account}.location"

    def _remembered_location(self, game_path):
        location = self._location_path(game_path)
        try:
            return Path(location.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None

    def _remember(self, path, game_path):
        """Keep the location for this session and across restarts."""
        self.path = Path(path)
        self.game_path = game_path
        location = self._location_path(game_path)
        try:
            if self._remembered_location(game_path) != self.path:
                location.parent.mkdir(parents=True, exist_ok=True)
                location.write_text(str(self.path), encoding="utf-8")
        except OSError:
            pass  # Remembering is a convenience; the located path still works.
        return self.path

    @staticmethod
    def _path_key(game_path):
        """Older key: a hash of the full Game Path, lost when the game moves."""
        return sha256(str(Path(game_path).resolve()).encode()).hexdigest()[:16]

    @classmethod
    def _account_key(cls, game_path):
        """The account folder (LocalData/<account>), which survives moves."""
        name = Path(game_path).resolve().name
        return f"account-{name}" if name else cls._path_key(game_path)

    @classmethod
    def _keyed_path(cls, folder, game_path, suffix=""):
        """Path for this account, moving data saved under the older key.

        Data saved before a move used another path's hash, so when the
        current one has nothing, adopt the only hash-named entry if there
        is exactly one.
        """
        target = folder / f"{cls._account_key(game_path)}{suffix}"
        if target.exists():
            return target
        legacy = folder / f"{cls._path_key(game_path)}{suffix}"
        if not legacy.exists():
            # Other accounts in this install keep their own data.
            local_data = Path(game_path).resolve().parent
            siblings = {
                cls._path_key(entry)
                for entry in (local_data.iterdir() if local_data.is_dir() else ())
                if entry.is_dir()
            }
            orphans = (
                [
                    entry
                    for entry in folder.iterdir()
                    if len(entry.name) == 16 + len(suffix)
                    and entry.name.endswith(suffix)
                    and entry.name[:16] not in siblings
                    and all(c in "0123456789abcdef" for c in entry.name[:16])
                    and (entry.is_dir() if not suffix else entry.is_file())
                ]
                if folder.is_dir()
                else []
            )
            if len(orphans) != 1:
                return target
            legacy = orphans[0]
        try:
            os.replace(legacy, target)
        except OSError:
            return legacy  # Keep using the old data rather than losing it.
        return target

    def _backup_path(self):
        folder = Path("backups") / "cards" / "full_art"
        return self._keyed_path(folder, self.game_path) / f"{self.path.name}.bytes"

    @classmethod
    def _settings_path(cls, game_path):
        return cls._keyed_path(Path("local") / "full_art", game_path, ".json")

    def saved_settings(self, game_path):
        """Read per-profile choices independently of bundle names and backups."""
        path = self._settings_path(game_path)
        if not path.is_file():
            return {}
        settings = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            raise ValueError("Invalid saved overframe settings.")
        for key, entry in settings.items():
            art_id = int(key)
            if str(art_id) != key or not 0 < art_id <= 65535:
                raise ValueError("Invalid saved overframe art ID.")
            if entry is not None and (
                not isinstance(entry, list)
                or len(entry) != 2
                or any(
                    type(value) is not int or not 0 <= value <= 65535 for value in entry
                )
                or entry[0] != art_id
            ):
                raise ValueError("Invalid saved overframe mapping.")
        return settings

    @staticmethod
    def _write_settings(path, settings):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, delete=False) as output:
                temporary = Path(output.name)
                output.write(json.dumps(settings, sort_keys=True).encode("utf-8"))
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def reapply_all(self, game_path, packer):
        """Merge saved choices into the live gate and write the bundle once."""
        settings = self.saved_settings(game_path)
        if not settings:
            return 0
        self.locate(game_path)
        env, asset, data = self._read(self.path)
        changed = data
        for key, entry in settings.items():
            changed = set_full_art_entry(changed, int(key), entry)
        if changed != data:
            self._write_bundle(env, asset, changed, packer)
        return len(settings)

    def status(self, game_path, art_id):
        """Return live membership and whether this texture ID can be edited."""
        self.locate(game_path)
        _, _, data = self._read(self.path)
        full_art = any(t == art_id for t, _ in decode_full_art_entries(data))
        return full_art, isinstance(art_id, int) and 0 < art_id <= 65535

    def set_enabled(self, game_path, art_id, enabled, packer):
        """Re-read live data before each edit and atomically replace the bundle."""
        settings = self.saved_settings(game_path)
        self.locate(game_path)
        env, asset, data = self._read(self.path)
        backup = self._backup_path()
        saved = backup.read_bytes() if backup.is_file() else b""
        saved_entries = decode_full_art_entries(saved)
        live_entries = decode_full_art_entries(data)
        original = next((e for e in live_entries if e[0] == art_id), None)
        if enabled:
            entry = next(
                (e for e in saved_entries if e[0] == art_id),
                original if original is not None else (art_id, art_id),
            )
            changed = set_full_art_entry(data, art_id, entry)
        else:
            changed = set_full_art_entry(data, art_id)
            if original and not any(e[0] == art_id for e in saved_entries):
                backup.parent.mkdir(parents=True, exist_ok=True)
                backup.write_bytes(set_full_art_entry(saved, art_id, original))
        if changed != data:
            self._write_bundle(env, asset, changed, packer)
        # Save even when live data already matches, so a choice can be remembered.
        settings[str(art_id)] = list(original or entry) if enabled else None
        self._write_settings(self._settings_path(game_path), settings)

    def _write_bundle(self, env, asset, changed, packer):
        """Verify and atomically replace a complete gate bundle."""
        asset.m_Script = changed.decode("utf-8", "surrogateescape")
        asset.save()
        payload = env.file.save(packer=packer.casefold())
        temporary = None
        try:
            with NamedTemporaryFile(dir=self.path.parent, delete=False) as output:
                temporary = Path(output.name)
                output.write(payload)
            _, _, verified = self._read(temporary)
            if verified != changed:
                raise RuntimeError(
                    "Overframe bundle verification failed; no changes saved."
                )
            os.replace(temporary, self.path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()
