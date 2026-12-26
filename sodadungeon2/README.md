# Soda Dungeon 2 Save File Format & Patcher

Soda Dungeon 2 (Unity / C#) stores all save slots in a single uncompressed, unencrypted .NET `BinaryFormatter` (**MS-NRBF**, .NET Remoting Binary Format) file with **no checksum or integrity hash**.

## Save File Locations

| Platform | Path |
| --- | --- |
| macOS | `~/Library/Application Support/com.armorgames.sodadungeon2/soda_dungeon_2_save_data.dat` |
| macOS (in-game backup) | `~/Library/Application Support/com.armorgames.sodadungeon2/BACKUP_soda_dungeon_2_save_data.dat` |
| Windows | `%USERPROFILE%\AppData\LocalLow\AN Productions\Soda Dungeon 2\soda_dungeon_2_save_data.dat` |
| Steam Cloud (macOS) | `~/Library/Application Support/Steam/userdata/<steamid>/946050/remote/soda_dungeon_2_save_main.dat` |

> **Important before patching:**
> 1. **Quit Soda Dungeon 2 first** — the running game keeps state in memory and overwrites `soda_dungeon_2_save_data.dat` on autosave/exit.
> 2. If Steam Cloud reports a sync conflict on next launch, select **Local Files**.

---

## Binary Format Overview (MS-NRBF)

Every save file starts with a standard NRBF header (`00 01 00 00 00 ff ff ff ff 01 00 00 00 00 00 00 00`), followed by a `BinaryLibrary` record (`0x0c`) for `Assembly-CSharp` and the root `ClassWithMembersAndTypes` (`0x05`) record for `SaveObject`.

Key NRBF record type bytes encountered when parsing `SaveObject` / `SaveFile`:

| Record Byte | Name | Meaning |
| --- | --- | --- |
| `0x01` | `ClassWithId` | Subsequent instance of an already-defined class (references schema by `metadataId`) |
| `0x04` | `SystemClassWithMembersAndTypes` | Inline mscorlib struct/class (e.g. `System.Guid`) |
| `0x05` | `ClassWithMembersAndTypes` | First instance of an `Assembly-CSharp` class (embeds full member names & types) |
| `0x06` | `BinaryObjectString` | Length-prefixed UTF-8 string (`7-bit int` length) |
| `0x09` | `MemberReference` | 4-byte `int32` object ID reference to a record later in the stream |
| `0x0a` | `ObjectNull` | Single `null` reference |
| `0x0d` | `ObjectNullMultiple256` | 1-byte count of consecutive `null` references |

Primitive fields are stored **inline** as fixed-width little-endian values (`bool` = 1B, `int32` = 4B, `int64`/`DateTime` = 8B, etc.). Because they are fixed-width, any primitive field can be patched **in-place** without shifting offsets or re-serializing the rest of the file.

---

## Top-Level Struct: `SaveObject`

12 members:

| # | Field | Type |
| --- | --- | --- |
| 0 | `loadCount` | `int32` |
| 1 | `saveFiles` | `List<SaveFile>` (3 slots) |
| 2 | `sfxVolume` | `int32` |
| 3 | `musicVolume` | `int32` |
| 4 | `preferredLanguage` | `Language` (enum) |
| 5 | `latestNewsReadId` | `int32` |
| 6 | `preferredWidth` | `int32` |
| 7 | `preferredHeight` | `int32` |
| 8 | `preferredFullscreen` | `bool` |
| 9 | `globalVolume` | `int32` |
| 10 | `runInBackground` | `bool` |
| 11 | `disableVsync` | `bool` |

---

## Slot Struct: `SaveFile`

`saveFiles` holds 3 `SaveFile` instances:
- **Slot 1**: first instance, encoded as `ClassWithMembersAndTypes` (`0x05`) with full schema (65 members in `r_1.2.2_125`, `fileVersion = 8`).
- **Slot 2 & Slot 3**: encoded immediately after Slot 1 as `ClassWithId` (`0x01`) referencing Slot 1's `objectId` as `metadataId`.

> **Do not hardcode byte offsets.** Inline string fields like `gameVersion`, `curPetId`, and `darkLordSkin` have variable lengths, so offsets shift between saves/versions. Always parse the `SaveFile` schema header dynamically (as `patch_save.py` does).

### `SaveFile` Members (65 fields, `fileVersion = 8`)

| # | Field | Type | Patchable In-Place? | Notes |
| --- | --- | --- | --- | --- |
| 0 | `id` | `int32` | Yes | Slot number (`1`, `2`, `3`) |
| 1 | `guid` | `System.Guid` (inline struct) | — | 11 primitive fields |
| 2 | `gameStartDate` | `DateTime` (`int64`) | Yes | .NET ticks + kind bits |
| 3 | `lastUploadDate` | `DateTime` (`int64`) | Yes | |
| 4 | `freeRefillLastCollectedAt` | `DateTime` (`int64`) | Yes | |
| 5 | `freeCapLastCollectedAt` | `DateTime` (`int64`) | Yes | |
| 6 | `arenaLastEnteredAt` | `DateTime` (`int64`) | Yes | |
| 7 | `fileLastActiveAt` | `DateTime` (`int64`) | Yes | |
| 8 | `gameVersion` | `string` | — | e.g. `"r_1.2.2_125"` |
| 9 | `isNew` | `bool` | Yes | `False` for active slot, `True` for empty slot |
| 10 | `gold` | `ref -> BigInteger` | Via `DigitsArray` | See `BigInteger` below |
| 11 | `essence` | `ref -> BigInteger` | Via `DigitsArray` | See `BigInteger` below |
| 12 | `caps` | `int32` | **Yes** | Soda Caps currency |
| 13 | `capsPurchased` | `int32` | Yes | |
| 14 | `capsSpentOnPurchasesThatWillBeLostNextSoftReset` | `int32` | Yes | |
| 15 | `battleCredits` | `int32` | **Yes** | Battle Credits |
| 16 | `battleCreditsCollectedSinceLastNotification` | `int32` | Yes | |
| 17 | `freeCapsCollectedToday` | `int32` | Yes | |
| 18 | `curDimension` | `int32` | Yes | Current dimension (11 = Warrior's Dimension) |
| 19 | `highestLevelsCompleted` | `ref` | — | |
| 20 | `items` | `ref` | — | Inventory |
| 21 | `seenItems` | `ref` | — | |
| 22 | `seenItemRecipes` | `ref` | — | |
| 23 | `enemyKillCounts` | `ref` | — | |
| 24 | `huntressCaptures` | `ref` | — | |
| 25 | `party` | `ref -> List<PlayerCharacterData>` | — | |
| 26 | `classData` | `ref -> List<ClassData>` | — | |
| 27 | `structureData` | `ref -> List<StructureData>` | — | |
| 28 | `petData` | `ref -> List<PetData>` | — | |
| 29 | `purchases` | `ref -> List<Purchasable>` | — | |
| 30 | `mailMessages` | `ref -> List<MailMessage>` | — | |
| 31 | `relics` | `ref -> List<Relic>` | — | |
| 32 | `sodaScripts` | `ref -> List<SodaScript>` | — | |
| 33 | `hasVisitedIOS` | `bool` | Yes | |
| 34 | `hasVisitedAndroid` | `bool` | Yes | |
| 35 | `hasVisitedSteam` | `bool` | Yes | |
| 36 | `adventuresUntilShowAd` | `int32` | Yes | |
| 37 | `serverMailIdCounter` | `int32` | Yes | |
| 38 | `sodaScriptIdCounter` | `int32` | Yes | |
| 39 | `enchantedItemIdCounter` | `int32` | Yes | |
| 40 | `craftingRecipesCollected` | `int32` | Yes | |
| 41 | `tavernPatronLimit` | `int32` | Yes | |
| 42 | `curPetId` | `string` | — | e.g. `"WHALE"` |
| 43 | `curStorySegment` | `int32` | Yes | |
| 44 | `completedStorySegments` | `ref` | — | |
| 45 | `completedDialogues` | `ref` | — | |
| 46 | `questLog` | `ref` | — | |
| 47 | `gameStats` | `ref` | — | |
| 48 | `options` | `ref` | — | |
| 49 | `flags` | `ref` | — | |
| 50 | `deletedLocalMailMessageIds` | `ref` | — | |
| 51 | `keyAndPathSettings` | `ref` | — | |
| 52 | `craftingRecipesEarned` | `ref` | — | |
| 53 | `townCustomizationSettings` | `ref` | — | |
| 54 | `tavernCustomizationSettings` | `ref` | — | |
| 55 | `teamLastRevivedAt` | `DateTime` (`int64`) | Yes | |
| 56 | `battleCreditsEarnedButNotCollected` | `int32` | Yes | |
| 57 | `blacksmithInventory` | `ref` | — | |
| 58 | `unlockedAchievementIds` | `ref` | — | |
| 59 | `purchaseBundleIdsApplied` | `ref` | — | |
| 60 | `promoClockTripsRemaining` | `int32` | Yes | |
| 61 | `darkLordSkin` | `string` | — | e.g. `"light_lord"` |
| 62 | `allowedChefIngredients` | `ref` | — | |
| 63 | `teamLoadouts` | `ref` | — | |
| 64 | `fileVersion` | `int32` | Yes | `8` |

---

## `BigInteger` / `DigitsArray` (`gold`, `essence`)

`gold` and `essence` are custom `BigInteger` objects (not `System.Numerics.BigInteger`):

```
BigInteger
  └── m_digits: ref -> DigitsArray
                         ├── m_data: ref -> uint32[] (base-2^32 little-endian limbs)
                         └── m_dataUsed: int32 (number of active uint32 limbs)
```

---

## Usage (`patch_save.py`)

Requires Python 3 (stdlib only). Defaults to the macOS save path if `--file` is omitted.

```bash
# Inspect all 3 slots and their primitive fields
python3 patch_save.py --inspect

# Set caps to 2000 on Slot 1 (creates a .bak backup automatically)
python3 patch_save.py --slot 1 --set caps=2000

# Patch multiple fields on a specific save file
python3 patch_save.py --file /path/to/soda_dungeon_2_save_data.dat \
  --slot 1 --set caps=2000 --set battleCredits=5000
```
