# Resident Evil HD Remaster for Archipelago

An [Archipelago](https://archipelago.gg) multiworld randomiser for **Resident Evil HD Remaster**
(Steam, Windows). Every item pickup in the game is shuffled across the multiworld, and items found
for you by other players are delivered straight into the game while you play. No other tools or
mods are needed.

Supports Jill on Normal difficulty, for the whole game.

You can follow this project and suggest bugs over in the Unofficial Archipelago [Discord](https://discord.gg/ZXMSrpJt2).

You can also follow the discord over in the games own [Discord](https://discord.gg/gqPp8NpquU).

## Features

**Locations**
- Every item pickup in the game: keys, quest items, weapons, ammo, herbs and more.
- Optional: the 8 maps, the files and notes, and the first visit to each room. With maps and files on,
  the maps and files themselves are items too.

**Goals**
- Escape on the helicopter at the end of the game, or a shorter game ending in the Courtyard.
- Boss Rush: the Signal Rockets only come once seven bosses are dead.
- Stars Emblems: emblems replace some filler; collect enough and you're given the Fuse Unit.

**Randomisers**
- Enemy randomiser: enemies become other enemies, by kind or one by one, with extra bosses if you want them.
- Gun stats: every gun gets its own damage, clip size, fire rate and reload speed, and sometimes a bonus ability.
- Random arsenal: only some of the guns are in the seed.
- Random puzzles: new answers for the Laboratory codes, the dog statues, the Armor Room, the Dining Room clock,
  the Large Gallery and the books in Room 003.
- Door locks: which key opens which door (Mansion only, per area, or across the whole game).
- Random starting inventory, random starting room, and ammo amounts.
- Every seed is checked to be beatable, with a way back from every reachable room.

**Abilities as items** (each one optional)
- Gun License, Strength Upgrade (pushing), a second one that pushes faster, Climbing Gear and First Aid Training.
- Boss souls: a boss isn't there until you receive its soul.

**Extra challenges**
- Tyrant stalker: the Tyrant hunts Jill from room to room.
- Manual reload: guns can't be loaded in the inventory.
- Main Hall defence: a zombie wave game to play while you wait for items. Nothing in it touches your seed.
- Traps, harmless fun traps, special items and Death Link.

**Hints**
- Hint files: the files you receive, and Enrico, Kenneth, Forest and Richard, say where one of your items is.

**Quality of life**
- Received items go to the item box, so nothing is lost when the inventory is full.
- Open the item box from save rooms or anywhere (F7, a controller button or `/itembox`), with
  automatic sorting.
- Autosave in save rooms without Ink Ribbons, autoload after a death, and skipping
  of door animations.
- A Key Map of every floor in the client: doors coloured by key, Jill's room from her actual
  position, hover details, boss skulls and instant shortcut buttons to visited save rooms.
- The game's own map shows the same door colours, with a key, and a skull where the Tyrant stalker is.
- A Tracker of the checks you can do now, sorted by area, and an Items tracker with the game's own pictures. The
  Items tracker can pop out into its own window or show beside the inventory.
- Borderless fullscreen with on-screen messages, and a resolution setting.

## Installation

1. Install [Archipelago](https://github.com/ArchipelagoMW/Archipelago/releases) 0.6.7 or newer.
2. Download `re1hd.apworld` from the releases page and put it in Archipelago's `custom_worlds`
   folder.
3. Copy `yamls/Resident Evil HD Remaster.yaml` into Archipelago's `Players` folder, set `name`
   and choose your options.

The full setup and play guide, including every client command, is in
[worlds/re1hd/docs/setup_en.md](worlds/re1hd/docs/setup_en.md).

## Reporting problems

Open an issue with your Archipelago client log (in Archipelago's `logs` folder), your YAML and,
for logic problems, the seed.

## Repository layout

| Path | Contents | Needed to play? |
|---|---|---|
| `worlds/re1hd/` | The Archipelago world and client (built into `re1hd.apworld`) | Yes, as the `.apworld` |
| `worlds/re1hd/docs/` | Game page and setup guide shown by Archipelago | Read online |
| `yamls/` | Player settings template | Yes |

## Building from source

Copy `worlds/re1hd` into an Archipelago source checkout's `worlds` folder, then run the
**Build APWorlds** component from the Archipelago Launcher.

## AI disclosure

This project was made with heavy use of AI. The tool is Claude, by Anthropic.

- **Code and documentation:** Claude wrote nearly all of the world, the client, the automated tests, the option
  descriptions and the documentation.
- **Research into the game:** Claude did most of the work of finding memory addresses and game functions. The project
  also builds on work by other people; see the credits below.
- **Art and sound:** one picture is AI-made: the stalker's skull on the game's map, which Claude drew with code. There are
  no AI-made sounds. The Items tracker and the boss pictures are read from your own copy of the game.
- **What a person does:** TessarionAM sets the goals and features, decides the logic rules, plays the test builds, alone
  and in multiworlds, and reports what is wrong.
- **Human review:** TessarionAM has read parts of the code, not all of it. Automated tests check the logic and the client,
  and test seeds are generated and checked before a release.

The client reads and changes the memory of the running game on your PC. All of its source code is here.

## Credits

- **Benn Powell**, whose RE HD Remaster randomiser inspired this project and served as its
  design reference.
- **eleval**, for BhdTool: game builds, memory addresses, the item table, door skip and the room
  jump method used by the random start room and shortcuts.
- **FluffyQuack**, for the lab elevator sound fix in the door skip (through BhdTool).
- **Evil Resource**, for the room, item and door data and the maps the Key Map is traced from.
- **The Archipelago team and community.**

Full details are in [THIRD_PARTY.md](THIRD_PARTY.md).

## Licence

GPL-3.0. See [LICENSE](LICENSE).
