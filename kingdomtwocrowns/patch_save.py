#!/usr/bin/env python3
"""Kingdom Two Crowns (global-v35) save inspector and patcher.

Reads and patches the gzip-compressed JSON save file (`global-v35`) in place
with automatic backups and round-trip verification.
"""

from __future__ import annotations

import argparse
import datetime
import gzip
import json
import os
import platform
import shutil
import sys
from pathlib import Path
from typing import Any


def find_default_save() -> Path | None:
    candidates: list[Path] = []
    system = platform.system()
    if system == "Windows":
        local_low = Path(os.environ.get("USERPROFILE", "")) / "AppData" / "LocalLow"
        candidates.append(local_low / "noio" / "KingdomTwoCrowns" / "Release" / "global-v35")
    elif system == "Darwin":
        candidates.append(
            Path.home() / "Library" / "Application Support" / "noio" / "KingdomTwoCrowns" / "Release" / "global-v35"
        )
    else:
        # Native Linux
        candidates.append(
            Path.home() / ".config" / "unity3d" / "noio" / "KingdomTwoCrowns" / "Release" / "global-v35"
        )
        # WSL -> Windows AppData\LocalLow
        users_dir = Path("/mnt/c/Users")
        if users_dir.is_dir():
            for user_dir in sorted(users_dir.iterdir()):
                p = user_dir / "AppData" / "LocalLow" / "noio" / "KingdomTwoCrowns" / "Release" / "global-v35"
                try:
                    if p.is_file():
                        candidates.append(p)
                except OSError:
                    continue

    for c in candidates:
        try:
            if c.is_file():
                return c
        except OSError:
            continue
    return None


def load_save(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def save_atomic(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    # Round-trip verification before replacing original
    with gzip.open(tmp, "rt", encoding="utf-8") as f:
        verified = json.load(f)
    if "campaigns" not in verified:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Round-trip verification failed: missing 'campaigns'")
    os.replace(tmp, path)


def get_wallet_coins(wallet: dict[str, Any]) -> int:
    if wallet.get("usesCurrencySystem") and isinstance(wallet.get("currency"), dict):
        return int(wallet["currency"].get("Coins", 0))
    return int(wallet.get("coins", 0))


def set_wallet_coins(wallet: dict[str, Any], value: int) -> int:
    if wallet.get("usesCurrencySystem") and isinstance(wallet.get("currency"), dict):
        old = int(wallet["currency"].get("Coins", 0))
        wallet["currency"]["Coins"] = value
        return old
    old = int(wallet.get("coins", 0))
    wallet["coins"] = value
    return old


def get_wallet_gems(wallet: dict[str, Any]) -> int:
    if wallet.get("usesCurrencySystem") and isinstance(wallet.get("currency"), dict):
        return int(wallet["currency"].get("Gems", 0))
    return int(wallet.get("gems", 0))


def set_wallet_gems(wallet: dict[str, Any], value: int) -> int:
    if wallet.get("usesCurrencySystem") and isinstance(wallet.get("currency"), dict):
        old = int(wallet["currency"].get("Gems", 0))
        wallet["currency"]["Gems"] = value
        return old
    old = int(wallet.get("gems", 0))
    wallet["gems"] = value
    return old


def inspect_save(data: dict[str, Any], slot: int | None = None) -> None:
    campaigns = data.get("campaigns", [])
    cur_idx = data.get("_currentCampaign", 0)
    print(f"Save version: {data.get('serializedSaveDataVersion')} | Campaigns: {len(campaigns)} | Active slot: {cur_idx + 1}")
    indices = [slot - 1] if slot is not None else list(range(len(campaigns)))
    for idx in indices:
        if idx < 0 or idx >= len(campaigns):
            print(f"  Slot {idx + 1}: out of range")
            continue
        c = campaigns[idx]
        cur_land = c.get("currentLand", 0)
        islands = c.get("_islands", [])
        marker = " *" if idx == cur_idx else ""
        print(
            f"\nSlot {idx + 1}{marker}: currentLand={cur_land}, islands={len(islands)}, "
            f"days={c.get('totalGameDays')}, biomeIndex={c.get('biomeIndex')}, storedGems={c.get('storedGems')}"
        )
        for li, isl in enumerate(islands):
            objs = isl.get("objects", [])
            p1_str = p2_str = bank_str = dir_str = None
            for o in objs:
                name = o.get("name", "")
                if name in ("Player 1", "Player 2"):
                    for cd in o.get("componentData2", []):
                        if cd.get("name") == "Wallet":
                            w = json.loads(cd["data"])
                            s = f"coins={get_wallet_coins(w)}, gems={get_wallet_gems(w)}"
                            if name == "Player 1":
                                p1_str = s
                            else:
                                p2_str = s
                elif "banker" in name.lower():
                    for cd in o.get("componentData2", []):
                        if cd.get("name") == "Banker":
                            b = json.loads(cd["data"])
                            bank_str = f"stashedCoins={b.get('stashedCoins', 0)}"
                elif name == "Director":
                    for cd in o.get("componentData2", []):
                        if cd.get("name") == "Director":
                            dir_d = json.loads(cd["data"])
                            dir_str = (
                                f"secPerHr={dir_d.get('secondsPerInGameHour')}, "
                                f"clockMod={dir_d.get('clockSpeedModifier')}"
                            )
            cur_tag = " <-- current" if li == cur_land else ""
            if any((p1_str, p2_str, bank_str, dir_str)) or li == cur_land:
                parts = []
                if p1_str:
                    parts.append(f"P1({p1_str})")
                if p2_str:
                    parts.append(f"P2({p2_str})")
                if bank_str:
                    parts.append(f"Banker({bank_str})")
                if dir_str:
                    parts.append(f"Director({dir_str})")
                print(f"  Island {li}{cur_tag}: " + (", ".join(parts) if parts else "no player/banker"))


def patch_slot(
    data: dict[str, Any],
    slot: int,
    island_override: int | None,
    bag_coins: int | None,
    bag_gems: int | None,
    player: str,
    treasury: int | None,
    all_islands_treasury: int | None,
    seconds_per_hour: float | None = None,
    clock_speed: float | None = None,
    rescue_stolen: bool = False,
) -> list[str]:
    campaigns = data.get("campaigns", [])
    idx = slot - 1
    if idx < 0 or idx >= len(campaigns):
        raise ValueError(f"Slot {slot} out of range (1..{len(campaigns)})")

    c = campaigns[idx]
    islands = c.get("_islands", [])
    target_land = island_override if island_override is not None else c.get("currentLand", 0)
    if target_land < 0 or target_land >= len(islands):
        raise ValueError(f"Island {target_land} out of range (0..{len(islands) - 1})")

    player_names = {"1": {"Player 1"}, "2": {"Player 2"}, "both": {"Player 1", "Player 2"}}[player]
    changes: list[str] = []

    if bag_coins is not None or bag_gems is not None:
        for o in islands[target_land].get("objects", []):
            name = o.get("name", "")
            if name in player_names:
                for cd in o.get("componentData2", []):
                    if cd.get("name") == "Wallet":
                        w = json.loads(cd["data"])
                        if bag_coins is not None:
                            old = set_wallet_coins(w, bag_coins)
                            changes.append(f"Slot {slot} Island {target_land} {name} bag coins: {old} -> {bag_coins}")
                        if bag_gems is not None:
                            old = set_wallet_gems(w, bag_gems)
                            changes.append(f"Slot {slot} Island {target_land} {name} bag gems: {old} -> {bag_gems}")
                        cd["data"] = json.dumps(w, separators=(",", ":"))

    if treasury is not None or all_islands_treasury is not None:
        for li, isl in enumerate(islands):
            desired: int | None = None
            if li == target_land and treasury is not None:
                desired = treasury
            elif all_islands_treasury is not None:
                desired = all_islands_treasury
            if desired is None:
                continue
            for o in isl.get("objects", []):
                if "banker" in o.get("name", "").lower():
                    for cd in o.get("componentData2", []):
                        if cd.get("name") == "Banker":
                            b = json.loads(cd["data"])
                            old = int(b.get("stashedCoins", 0))
                            new_val = desired if li == target_land and treasury is not None else max(old, desired)
                            b["stashedCoins"] = new_val
                            cd["data"] = json.dumps(b, separators=(",", ":"))
                            changes.append(f"Slot {slot} Island {li} Banker treasury: {old} -> {new_val}")

    if seconds_per_hour is not None or clock_speed is not None:
        for o in islands[target_land].get("objects", []):
            if o.get("name") == "Director":
                for cd in o.get("componentData2", []):
                    if cd.get("name") == "Director":
                        dir_d = json.loads(cd["data"])
                        if seconds_per_hour is not None:
                            old = dir_d.get("secondsPerInGameHour")
                            dir_d["secondsPerInGameHour"] = float(seconds_per_hour)
                            changes.append(
                                f"Slot {slot} Island {target_land} Director secondsPerInGameHour: {old} -> {float(seconds_per_hour)}"
                            )
                        if clock_speed is not None:
                            old = dir_d.get("clockSpeedModifier")
                            dir_d["clockSpeedModifier"] = float(clock_speed)
                            changes.append(
                                f"Slot {slot} Island {target_land} Director clockSpeedModifier: {old} -> {float(clock_speed)}"
                            )
                        cd["data"] = json.dumps(dir_d, separators=(",", ":"))

    if rescue_stolen:
        objs = islands[target_land].get("objects", [])
        # Place rescued dog/hermits near Player 1 (fallback x=3.0)
        p1_x = 3.0
        for o in objs:
            if o.get("name") == "Player 1":
                p1_x = float(o.get("localPosition", {}).get("x", 3.0))
                break

        rescued_ids: set[str] = set()
        offset = 1.2
        for o in objs:
            name = o.get("name", "")
            parent_id = o.get("parentObject", {}).get("linkedObjectID", "")
            if name == "Dog(Clone)" and parent_id:
                o["parentObject"]["linkedObjectID"] = ""
                o["hierarchyPath"] = "Level/GameLayer/"
                o["localPosition"] = {"x": p1_x - offset, "y": 0.8799998760223389, "z": 0.6000000238418579}
                o["localScale"] = {"x": 1.0, "y": 1.0, "z": 1.0}
                offset += 1.0
                if o.get("uniqueID"):
                    rescued_ids.add(o["uniqueID"])
                dog_status = c.get("dogStatus")
                if isinstance(dog_status, dict) and dog_status.get("position") == 2:
                    dog_status["position"] = 1
                changes.append(f"Slot {slot} Island {target_land} rescued {name} from {parent_id} -> x={p1_x - offset + 1.0:.2f}")
            elif name.startswith("Hermit ") and "House" not in name:
                hermit_comp = None
                for cd in o.get("componentData2", []):
                    if cd.get("name") == "Hermit":
                        hermit_comp = cd
                        break
                if hermit_comp is not None:
                    hd = json.loads(hermit_comp["data"])
                    if parent_id or hd.get("state") == 3:
                        o["parentObject"]["linkedObjectID"] = ""
                        o["hierarchyPath"] = "Level/GameLayer/"
                        o["localPosition"] = {"x": p1_x - offset, "y": 0.8799997568130493, "z": 0.605}
                        o["localScale"] = {"x": 1.0, "y": 1.0, "z": 1.0}
                        offset += 1.0
                        hd["state"] = 0
                        hermit_comp["data"] = json.dumps(hd, separators=(",", ":"))
                        if o.get("uniqueID"):
                            rescued_ids.add(o["uniqueID"])
                        changes.append(f"Slot {slot} Island {target_land} rescued {name} from {parent_id or 'stolen state'} -> x={p1_x - offset + 1.0:.2f}")

        # Reset any stolen hermitStatuses (position == 3 -> 2) on target_land
        for hi, hs in enumerate(c.get("hermitStatuses", [])):
            if isinstance(hs, dict) and hs.get("land") == target_land and hs.get("position") == 3:
                hs["position"] = 2
                changes.append(f"Slot {slot} hermitStatuses[{hi}]: position 3 (stolen) -> 2 (free)")

        # Clear loot references on any Troll holding the rescued objects
        if rescued_ids:
            for o in objs:
                for cd in o.get("componentData2", []):
                    if cd.get("name") == "Troll":
                        td = json.loads(cd["data"])
                        loot_id = td.get("loot", {}).get("linkedObjectID", "")
                        if loot_id in rescued_ids:
                            td["loot"]["linkedObjectID"] = ""
                            cd["data"] = json.dumps(td, separators=(",", ":"))
                            changes.append(f"Slot {slot} Island {target_land} cleared loot ref on {o.get('name')} ({loot_id})")

    return changes


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect and patch Kingdom Two Crowns global-v35 saves.")
    parser.add_argument("--save", type=Path, help="Path to global-v35 (auto-detected if omitted)")
    parser.add_argument("--inspect", action="store_true", help="Inspect save slots and exit without writing")
    parser.add_argument("--slot", type=int, help="1-indexed save slot (default: active campaign)")
    parser.add_argument("--island", type=int, help="0-indexed island to patch (default: slot's currentLand)")
    parser.add_argument("--bag", type=int, help="Set player bag coins on the target island (e.g. 50)")
    parser.add_argument("--gems", type=int, help="Set player bag gems on the target island")
    parser.add_argument("--player", choices=("1", "2", "both"), default="1", help="Which player wallet to edit (default: 1)")
    parser.add_argument("--treasury", type=int, help="Set Banker stashedCoins on the target island (e.g. 999)")
    parser.add_argument(
        "--all-islands-treasury",
        type=int,
        help="Ensure Bankers on all other islands in the slot have at least N stashedCoins",
    )
    parser.add_argument(
        "--seconds-per-hour",
        type=float,
        help="Set Director secondsPerInGameHour on the target island (default in game is 10.0; 20.0 = 2x slower days)",
    )
    parser.add_argument(
        "--clock-speed",
        type=float,
        help="Set Director clockSpeedModifier on the target island (default in game is 1.0; 0.5 = half speed)",
    )
    parser.add_argument(
        "--rescue-stolen",
        action="store_true",
        help="Rescue stolen Dog and Hermits on the target island back to Player 1",
    )
    parser.add_argument("--no-backup", action="store_true", help="Skip creating a backup before writing")
    parser.add_argument("--dry-run", action="store_true", help="Show planned changes without writing")
    args = parser.parse_args()

    save_path = args.save or find_default_save()
    if save_path is None or not save_path.is_file():
        print("Error: Could not find global-v35 save file. Pass --save <path>.", file=sys.stderr)
        return 1

    data = load_save(save_path)
    slot = args.slot if args.slot is not None else int(data.get("_currentCampaign", 0)) + 1

    want_patch = any(
        x is not None
        for x in (args.bag, args.gems, args.treasury, args.all_islands_treasury, args.seconds_per_hour, args.clock_speed)
    ) or args.rescue_stolen
    if args.inspect or not want_patch:
        inspect_save(data, slot=args.slot)
        return 0

    changes = patch_slot(
        data=data,
        slot=slot,
        island_override=args.island,
        bag_coins=args.bag,
        bag_gems=args.gems,
        player=args.player,
        treasury=args.treasury,
        all_islands_treasury=args.all_islands_treasury,
        seconds_per_hour=args.seconds_per_hour,
        clock_speed=args.clock_speed,
        rescue_stolen=args.rescue_stolen,
    )
    if not changes:
        print("No matching objects found to patch.")
        return 0

    for line in changes:
        print(" ", line)

    if args.dry_run:
        print("Dry run: no files written.")
        return 0

    if not args.no_backup:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        # Place backup outside Release/ so Steam Cloud does not sync it
        bak_dir = save_path.parent.parent if save_path.parent.name == "Release" else save_path.parent
        bak_path = bak_dir / f"{save_path.name}.bak-{stamp}"
        shutil.copy2(save_path, bak_path)
        print(f"Backup written: {bak_path}")

    save_atomic(save_path, data)
    print(f"Patched and verified: {save_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
