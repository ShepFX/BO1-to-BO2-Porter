# BO1 to BO2 Porter

Tools for porting **Call of Duty: Black Ops (BO1 / T5) zombies maps and weapons to Black Ops II (BO2 / T6) on Plutonium**. They were used to port Kino der Toten and the custom map *Stairway to Hell* (Ping998 / HomerJay42) to BO2 zombies.

They're working tools from a real project rather than a polished one-click converter. They carry map-specific tables for those two maps, but the approach and most of the code apply to any BO1 zombies map or weapon.

## What it does

**Maps**
- **Geometry:** from BO1 via a patched [Husky](https://github.com/Scobalula/Husky) exporter (`husky/`), which also works with mod maps.
- **Collision, brush models, materials and vertices:** read from BO1's memory while the map runs in Plutonium T5 (`read_t5_*.py`).
- **Lighting:** baked from BO1's lightmaps, with an optional height tint (`extract_lightmaps.py`, `bake_lighting.py`, `sth_lighting.py`).
- **Gameplay entities** (`gameplay.py`):
  - zones, spawners and rise points
  - windows (BO2 zbarriers and climb nodes)
  - path-node fill-ins and window-closet nodes for BO2's pathing
  - perks, the Mystery Box, wall buys and doors
- **Props and materials:** BO1 techniques mapped to BO2 templates, with DDS fixes (`build_props.py`, `build_materials.py`, `dds_*.py`).
- **Output:** everything goes into glTF/zone files for the [OAT BSP fork](https://github.com/LJW-Dev/OpenAssetTools) linker.

**Weapons** (`build_sth_weapons.py`, `bo1_weapon_sounds.py`, `bo1_sndbank.py`)
- **Weapon files:** each BO1 weapon file is laid over a similar BO2 template weapon. BO1 values are kept for the ~740 shared fields; icons, effects, rumbles and attachments stay BO2's.
- **Animations:** BO1 xanims are used as-is; OAT's T6 linker loads T5 compiled xanims.
- **Models:** view and world models, including BO1 "hero" weapon materials (colour and specular-colour maps combined), scope reticles, and hidden clan-tag and emblem decals.
- **Sounds:** a parser for BO1 sound banks (`SndBank`) inside decompressed `.ff` zones. It resolves aliases, their secondary layers and shared sound files, including names only known by hash. It decodes xWMA (via FFmpeg), MS-ADPCM and PCM, and maps each alias to a BO2 alias row by role (fire, distant, bass, ring-off, Pack-a-Punch, foley).
- **Reload sounds:** BO1 plays them through `sndnt#<alias>` animation notetracks, and these are carried over.
- **Also generated:** English strings (names, wall-buy prompts) and the weapon registration in the map's GSC/CSC.

## Requirements

- **Games:** BO1 and BO2 game files (Plutonium T5 and T6).
- **OAT:** [LJW-Dev OpenAssetTools BSP fork](https://github.com/LJW-Dev/OpenAssetTools), v2.0 release binaries (`Unlinker.exe`, `Linker.exe`).
- **Husky:** built with the patch in `husky/` (see below).
- **Python 3** with `numpy`, `scipy` and `Pillow`.
- **FFmpeg** (e.g. `winget install Gyan.FFmpeg`), for BO1 xWMA sounds.
- **Visual Studio 2022 Build Tools** to build the Husky CLI.

## Layout

```
tools/        the pipeline (Python + shell)
husky/        BlackOps.cs.patch (accept mod maps) + HuskyCli (command-line front end)
```

The tools expect a working folder that looks like this:

```
tools/
husky-cli/                      Husky export output
oat-bsp-2.0/                    OAT binaries
<map>-dump/  <map>-extract/  <map>-build/
```

`<map>` is `kino` or `sth`; pick one with the `PORT_MAP` environment variable (`tools/mapcfg.py`). Point `BO1_DIR` and `BO2_DIR` at your Plutonium BO1/BO2 installs, i.e. the folders with `main/` and `zone/`.

## Rough order

1. **Dump:** run OAT's `Unlinker` on the BO1 map (and mod) fastfiles into `<map>-dump/`.
2. **Extract:** with the map loaded in Plutonium T5, export the geometry with the Husky CLI and run the `read_t5_*.py` readers. Then run `extract_lightmaps.py`.
3. **Convert:** run `build_materials.py`, `build_props.py` and `build_kino.py`.
4. **Sounds and weapons:** run `build_sth_sounds.py` (weapon and perk sounds), then `build_sth_weapons.py`, then `build_props.py` again for the weapon models.
5. **Link and deploy:** `link.sh` links the zones; `deploy.sh` copies the result into a Plutonium T6 mod folder. `release_sth.sh` builds a shareable release.

`gsc_check.py` is a quick syntax sanity check for the generated GSC.

## Husky patch

`husky/BlackOps.cs.patch` applies to [Scobalula/Husky](https://github.com/Scobalula/Husky). It lets Husky find the loaded map when a mod loads other models first. `husky/HuskyCli` is a small console front end that attaches to Plutonium's T5 process. Husky is GPL-3.0, and so is everything in `husky/`.

## Credits

- **Husky:** Scobalula.
- **OpenAssetTools:** Laupetin and contributors; BSP fork by LJW-Dev.
- **Stairway to Hell:** Ping998 (original map) and HomerJay42 (BO1 version).
- **Tools:** Shep.
