# Card Face Editor

The Card Face Editor changes the frame/face textures that surround card artwork.

![Card Face Editor](../assets/ui/face.png)

## Replace a face

1. Select a face from the list.
2. Choose a portrait PNG or JPEG with **Select**, or drag it onto the page.
3. Compare **Current** and **Preview**.
4. Choose **Replace**.

Use the extracted original as a template when alignment and transparent regions matter.

## Extract and restore

- **Extract** saves the selected texture under `images\faces` with a filesystem-safe version of its name.
- **Restore** writes the automatic backup back to the selected face.

Enable backups before the first replacement if you want Restore to work.

## Important limitation

A game update can download the card faces again, which removes your changes. Replace the faces again after an update if needed.

Faces replaced with versions of the app up to 1.4.0 no longer appear in the game, because Master Duel now reads them from another file. Replace them again to see them. Existing face backups still work with **Restore**.
