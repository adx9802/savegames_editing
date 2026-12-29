# Kingdom Two Crowns Save File Format & Patcher

Kingdom Two Crowns (Unity / C#) stores all campaign save slots in a single **gzip-compressed UTF-8 JSON** file (`global-v35`) with **no checksum or integrity hash**.

## Save File Locations

| Platform | Path |
| --- | --- |
| Windows | `%USERPROFILE%\AppData\LocalLow\noio\KingdomTwoCrowns\Release\global-v35` |
| WSL | `/mnt/c/Users/<user>/AppData/LocalLow/noio/KingdomTwoCrowns/Release/global-v35` |
| macOS | `~/Library/Application Support/noio/KingdomTwoCrowns/Release/global-v35` |
| Linux | `~/.config/unity3d/noio/KingdomTwoCrowns/Release/global-v35` |
| Steam Cloud | App ID `701160` (`steam_autocloud.vdf` in `Release/`) |

> **Important before patching:**
> 1. **Quit Kingdom Two Crowns first** — the running game keeps state in memory and overwrites `global-v35` on autosave or Save & Quit.
> 2. Backups are written one directory up (outside `Release/`) so Steam Cloud does not sync them.

---

## Format Overview

`global-v35` is a standard gzip stream (`1f 8b 08 ...`) containing compact UTF-8 JSON:

- `serializedSaveDataVersion`: integer schema version (e.g. `16`).
- `_currentCampaign`: 0-indexed active save slot (`5` = Slot 6).
- `campaigns[]`: array of campaign objects (0-indexed; Slot `N` is `campaigns[N - 1]`).
  - `currentLand`: 0-indexed current island.
  - `_islands[]`: array of island objects, each containing `objects[]`.

### Double-Encoded Component Data

Each game object in `_islands[i].objects[]` has a `componentData2[]` array where each component's `"data"` field is itself a **JSON-encoded string**:

- **Player bag (`name`: `"Player 1"` or `"Player 2"`)** → component `name: "Wallet"`, `type: "WalletData"`:
  ```json
  {
    "coins": 0,
    "gems": 0,
    "usesCurrencySystem": true,
    "currency": { "Coins": 50, "Gems": 3, "Crown": 1, "Skulls": 0, "Shades": 0, "Merchandise": 0, "Candle": 0, "Egg": 0 }
  }
  ```
  Modern DLCs/biomes (e.g. Call of Olympus) set `"usesCurrencySystem": true` and read `currency.Coins` / `currency.Gems`; older saves read top-level `coins` / `gems`. Keep bag coins within the physical bag capacity (e.g. `40–50`) so extra coins don't spill out on pickup.

- **Treasury / Banker (`name`: `"Banker(Clone)"`)** → component `name: "Banker"`, `type: "BankerData"`:
  ```json
  { "stashedCoins": 999 }
  ```

- **Day cycle (`name`: `"Director"`)** → component `name: "Director"`:
  ```json
  { "clockSpeedModifier": 1.0, "secondsPerInGameHour": 10.0 }
  ```
  Default is `10.0` seconds per in-game hour (4 min per 24h day). Increasing `secondsPerInGameHour` (e.g. `20.0` = 2× slower / 8-minute days) or lowering `clockSpeedModifier` (e.g. `0.5`) slows the day cycle.

- **Not in `global-v35`:** Mount/horse stamina and speed are defined on Unity prefabs (`GameAssembly.dll`, IL2CPP), not in the save file; `steedStatuses[]` only tracks which mount index is ridden and unlocked.

---

## Usage

```sh
# Inspect all save slots (auto-detects global-v35)
python3 patch_save.py --inspect

# Inspect a specific 1-indexed slot
python3 patch_save.py --inspect --slot 6

# Patch slot 6: set Player 1 bag to 50 coins, current island Banker to 999, other islands' Bankers to at least 500
python3 patch_save.py --slot 6 --bag 50 --treasury 999 --all-islands-treasury 500

# Slow down the day cycle to 2x longer days (20s per in-game hour instead of 10s)
python3 patch_save.py --slot 6 --seconds-per-hour 20

# Rescue stolen Dog and Hermits on the current island back to Player 1
python3 patch_save.py --slot 6 --rescue-stolen

# Preview without writing
python3 patch_save.py --slot 6 --bag 50 --treasury 999 --dry-run
```
