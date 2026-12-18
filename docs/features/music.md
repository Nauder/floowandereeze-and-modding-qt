# Music Editor

The Music Editor replaces the game's background music with your own audio files, and sets where each new track loops.

![Music editor with a track selected and an audio source loaded](../assets/ui/music.png)

## Find a track

Results show a label for each track, such as **Duel EX 02 · Climax**. The game has no names for its music, so labels come from the track's internal name, which appears in the tooltip and under **Current**. Hover over a track to see both.

- **Duel** tracks play during duels. Most duel music comes in sets that share a label, such as **Duel 05 · Normal**, **Duel 05 · Key Card** and **Duel 05 · Climax**. The game changes between them as the duel progresses. Some sets use **Phase A**, **Phase B** and **Phase C** instead, and some use a single track for the whole duel.
- **Menu** tracks play on the home screen; **Solo** tracks play in Solo Mode; **Other** covers mini-games and events.

Use the category list next to the search bar to show one category. Type at least three characters in the search bar, then press **Enter**, click **Search**, or choose a completion suggestion. **Favorites** shows all favorites independently of the search and category.

Tracks that are not in your game data are hidden; the results show how many. Complete the in-game download to edit them. If no tracks appear at all, use **Check** in [Configuration](config.md) to download the music data.

## Replace a track

1. Open **Music** and select a track from **Results**.
2. Use **Select** or drop an audio file onto the page. MP3, OGG, WAV, FLAC, M4A, AAC, Opus and WMA files are supported.
3. Set the **Loop** (see below) and listen to **Preview**.
4. Choose **Replace**, then check the result in Master Duel.

Close Master Duel before replacing or restoring tracks. Replacement converts your audio to 48 kHz stereo, the format of the game's music, and stores it uncompressed. A replaced track therefore takes more space than the original: about 11 MB per minute before bundle compression.

## Loop points

Like the game's own music, a replaced track plays once from the start, then repeats between its loop points for as long as the screen stays open.

- **From** is where playback jumps back to. Use it to skip an intro that should play only once.
- **to** is where playback jumps from. Audio after it is never played, which can trim an outro or fade-out.
- **Whole track** loops the entire file. This is the default for each new file.

**Current** shows the loop points of the track in the game, and **Preview** those you have chosen. With **Repeat loop** ticked, both players repeat between the loop points as the game does. **Hear loop** plays the last few seconds before the loop end, then the jump back to the loop start, so you can check that it sounds seamless. Preview playback approximates the jump; the game loops at the exact sample.

## Other actions

- **Favorite** marks the track; **Favorites** filters Results.
- **Extract** saves the track currently in the game files as a WAV file under `images\music`.
- **Copy** saves the track's Unity bundle under `bundles\music`.
- **Restore** puts back the original track from `backups\music`.

Enable backups in [Configuration](config.md) before replacing tracks. The first replacement of each track saves its original bundle file, and later replacements keep that first backup. Restore copies the original file back, so the original audio, quality and loop points return exactly. Backups appear in the **Music** category of [Backups](backups.md).

Game updates can restore the original music. Replace the track again after an update if needed.
