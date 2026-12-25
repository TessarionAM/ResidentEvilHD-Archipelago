# Changelog

## 0.9.37

Seeds made with 0.9.36 work with this version. Everyone playing Resident Evil HD Remaster should update.

**Fixed**
- **No more self-destruct.** The Laboratory's three-minute countdown started on the way to the Heliport and followed you everywhere. It
  never runs out now, so you can always go back for what is left.
- **The Visual Data Room's code could have a 0 in it, and the keypad has no 0.** New seeds only use 1 to 9. In seeds made with
  0.9.36, a 0 is now a 9, and the Visual Data Room Hint shows it.
- A crash: opening the item box anywhere and using a Key Map shortcut before closing it could close the game.
- Saves that load to a black screen: the fix from 0.9.36 didn't switch on if the client was open before the game.
- X-Ray Room A only needs the Lab Login Hint, not the Lab Password Hint.
- The Key Map no longer shows the Cell and the Passage to Heliport as closed when beating the Tyrant has opened them.
- With both daggers and stun gun charges, Jill could be left with nothing equipped.

**New: the game's own map**
- Doors have the Key Map's colours: red if you can't open it yet, the key's colour once you have it, dark green for one-way
  doors. A key on the map names the colours. `/gamemap off` turns it off.
- With the Tyrant stalker on, a skull shows where he is.

## 0.9.36

Make a new seed with this version. Item and location numbers from 0.9.35 are unchanged.

**New options** (all off by default)
- **Enemy randomiser** (`enemy_randomiser`): `grouped`, `ungrouped`, or `ungrouped_bosses`, which adds extra bosses. A room keeps the same
  enemies for the whole seed. Bosses and story scenes stay as they are.
- **Tyrant stalker** (`tyrant_stalker`, `tyrant_stalker_down_time`): the Tyrant hunts Jill from room to room.
- **Main Hall defence** (`main_hall_defence`): a zombie wave game with points and a shop, for while you wait for items. Your own items are
  put away and given back.
- **Random gun stats** (`random_gun_stats`): damage, clip size, fire rate and reload speed from 70% to 150%, and a 15% chance of a bonus
  ability: Extra Pierce, Spread, Critical Hits, Ammo Saver, Vampire, Last Round, Boss Hunter or Slug. Point at a gun in the
  inventory to see its stats, and examine it for the details.
- **Random arsenal** (`random_arsenal`): only some of the guns are in the seed.
- **Manual reload** (`manual_reload`): no loading guns in the inventory or the item box.
- **Abilities as items:** `gun_license`, `strength_upgrade`, `second_strength_upgrade`, `climbing_gear`, `first_aid_training`.
- **Boss souls** (`boss_souls`): a boss isn't there until you receive its soul.
- **Random puzzles** (`random_puzzles`): new answers for the Laboratory codes, dog statues, Armor Room, Dining Room clock, Large
  Gallery and Room 003 books. Set each one to true or false.
- **Hint files** (`hint_files`): files, and Enrico, Kenneth, Forest and Richard, say where one of your items is, and add the hint to
  Archipelago's list for free.
- **Crimson Head Trap**, 0 by default because it has had little testing.

**Options**
- The option descriptions are much shorter. The details are in the setup guide.
- New defaults: `door_skip` is on and `key_map_shortcuts` is off.

**Locations and items**
- Maps and files are items as well as checks: you see a map or read a file once you receive it.
- New items: the Samurai Edge and the Closet Key, which opens the Hidden Wardrobe. New check: the Attic's Assault Shotgun.
- The Cerberus Collar on the Outside Balcony is no longer a check of its own.
- "Dining Room 2F - File" is now called "First Self-Defence Item - Note": it appears with the first dagger, battery pack or flash
  grenade, wherever that is.

**Client**
- New Items tab with the game's own pictures, in its own window or beside the inventory, with a death counter.
- The Tracker tab lists the checks you can do now by area and room.
- The Key Map shows the bosses' pictures.
- Notes and maps tell you in the game's own text box what was hidden there.
- Upside Down, Mirror and 1996 are drawn by the game itself, turn the controls too and leave Steam's overlay alone.
- Blue herbs cure Yawn's poison.
- Crimson Heads and an enemy you left alive are still there when you come back.
- The autosave waits until a scene is over. A save made during a scene loaded to a black screen; such saves load again now.
- The client no longer writes whole pictures into its log, and its research commands are hidden until `/research on`.

**Logic**
- Door locks can no longer trap Jill in the Concrete Passage.
- Barry's Magnum and photograph in Jessica's Tomb can always be taken after Lisa Trevor.
- After the Tyrant the Laboratory's lift goes to Jessica's Tomb, so the way back is open.

**Removed options:** `danger_flash_trap_weight`, `window_shake_trap_weight`, `self_destruct_trap_weight` and
`black_and_white_trap_weight`. An old YAML with these lines only gives a warning.

## 0.9.35

From players' reports (TessarionAM, 2026-12-15):
- **Logic: door_lock_randomisation let you into the Courtyard without the Stone & Metal Object.**
  The gate is two one-way links (into the Garden Shed needs the object, out of it doesn't), and
  with door locks on, the free one also made the way in free. Seeds with door locks on could put
  the Stone & Metal Object behind its own gate (TessarionAM's seed did: it was in the Residence).
  Fixed in the logic and the tracker; a test checks every lock mode.
- **Door lock randomisation no longer changes the game's own one-way doors** (TessarionAM):
  Graveyard -> Large Gallery, the three Mirror Corridor doors, the East Wing doorknob door and
  Concrete Passage 2 -> Kitchen keep their normal one-way locks. Before, a seed could open them both
  ways, which isn't how the game plays. Fewer doors can carry a lock now: vanilla is 18 with
  mansion_only and 24 otherwise, at most 34 and 56. The door randomiser tries more lock layouts (40)
  so coupled doors with regional/full locks still always generate.
- **Defensive items auto-equip again:** with daggers or batteries but nothing equipped, the client
  equips one with the game's own equip request, as the game does. After you use one, the same kind
  goes back on (a stun gun stays a stun gun while you have batteries); otherwise a dagger first.
- **Window Shake trap** lasts 1.5 s longer (2.7 s); its message now comes after the shake.
- **Tracker / logic: keys before the Sword Key.** With `item_box_anywhere` on (the default,
  `save_rooms`), the item box opens at any typewriter - the Dining Room's is reachable from the
  start with nothing. The logic and the tracker only knew the real item boxes, which all need the
  Sword Key, so they thought received keys couldn't be used before it (the tracker showed 0 checks
  with almost every other key). Both now count the typewriter rooms (`save_rooms`) or any room
  (`anywhere`). New seeds have more varied early items; the tracker is right for old seeds too.
- **Unlimited defensive items.** A dagger or stun gun left equipped with a count of 0 never ran
  out (the game only takes one off when the count is above 0). The client now puts an equipped
  defensive item away when its count is 0, with the game's own function - the same thing the game
  does when you use the last one.
- **Duplicate weapons.**
  - Barry's Magnum and the Assault Shotgun: the game's own copy is taken back the moment you pick
    it up, like every other check, so you never hold more than you received.
  - Barry's Lock Pick and Wesker's Master Key: these arrive at the end of their scene, which could
    be after the client stopped watching, so you kept the game's copy as well as the one you were
    sent. The client now waits for the scene to end, and a safety check removes any extra copy.
  - Random starting inventory: a starting weapon (e.g. the Magnum) was given on top of the pool's
    copy. It's now the pool's copy (that spot gets junk instead).
  - The Rocket Launcher Brad drops at the Heliport is still never taken back (it's how you beat the
    final Tyrant).
- **New option `ammo_amounts`** (default `vanilla`): each ammo item can give a random amount, rolled
  once per item so it never changes (after a reload too).
  - `vanilla`: the game's amount (Handgun Magazine 15, shells and rounds 6).
  - `varied`: 1 up to that (Shotgun Shells 1-6, Handgun Magazine 1-15).
  - `scarce`: 1 up to a third of it (Shotgun Shells 1-2, Handgun Magazine 1-5).
  - `custom`: your own [lowest, highest] for each ammo type in `custom_ammo_amounts` (1 to 100),
    e.g. plentiful handgun ammo and scarce magnum ammo.
  - On-screen messages show the amount, e.g. "Bob sent you Shotgun Shells (2)".
- **Filler odds** (TessarionAM): Magnum Rounds 5 -> 3%, Grenade Shells 6 -> 4%, Acid and Incendiary
  Shells 4 -> 2% each, Green Herb 20 -> 25%, First Aid Spray 6 -> 9%. The template YAML lists them.
- **Template YAML rewritten in Archipelago's standard format** (TessarionAM): it's now made by
  Archipelago's own template generator, like every other game's. Each option lists all of its
  choices with a weight (e.g. `complete_game: 50`, `mansion_escape: 0`), with a description above
  it. Every option description was rewritten in plain English, and the options are grouped:
  Victory Conditions, Locations, Items, Start Room, Doors, Death Link, Quality of Life, Traps, Fun
  Traps (also on the website's options page). `dev/tools/make_template.py` makes it again from
  options.py. Old-style YAMLs (`goal: complete_game`) still work.
  In every option the default is the top choice, and ammo types are listed from most common to
  rarest (Handgun Magazine, Shotgun Shells, Grenade Shells, Magnum Rounds, Acid, Incendiary).
- **No longer marked experimental:** Boss Rush, the random start room and autoload after death,
  all confirmed in play. The door randomiser is still marked as being tested.

Logic audit before release (2026-12-16):
- **The Heliport needs the Fuse Unit.** The Heliport elevator runs on it, but the logic let the
  Heliport be reached without it, so the Fuse Unit could be placed on the Heliport check itself
  (2 unbeatable seeds in 150). Fixed; the logic also asks for the Fuse Unit before the Tyrant, so
  the timed self-destruct escape can always be finished.
- **No autosave during the self-destruct escape.** Autosave could save in the Lab Item Box Room
  after the Tyrant, and autoload could then put you back into a countdown you can't finish.
- **Aqua Ring:** once the water is drained, the door from Aqua Ring Storage to the Aqua Ring Entry
  is the only way out, and the lock randomiser could lock it from the other side. It's never
  locked now (older seeds are fixed by the client too). The Aqua Ring Exit door unlocks as soon as
  you've been in the Control Room or Storage, so leaving by a shortcut after the drain can't cut
  the area off.
- **The Cell (Lab)** is only in logic with what the end of the lab needs (it opens during the
  escape), and one-way links always stay one-way under door locks.

Logic and items (2026-12-16/17):
- **Bosses need a gun** when `random_starting_inventory` is on: Plant 42, Black Tiger, the Crypt,
  the Tyrant (Main Laboratory) and Boss Rush. Jill's own Handgun counts otherwise.
- **`random_start_guaranteed_gun` is now `random_start_guaranteed_weapon`**, and the Combat Knife
  counts as a weapon. YAMLs with the old name keep working - no need to edit them.
- **The Heliport check always holds a junk item** and the Signal Rockets are always found
  elsewhere. The Heliport lift only goes up once, so nothing up there is worth riding it early for.
  Entering the Passage to Heliport without the Signal Rockets shows a warning.
- **Skippable checks** (the Greenhouse herbs, Barry's items, the Collar, the Heliport...) always hold
  plain junk: never a trap or a Stars Emblem.
- **The Marble Room's two doors are never locked** by the lock randomiser: taking the Living Room's
  shotgun starts the ceiling-trap scene, which needs those doors as the game has them.
- **Visual Data Room:** when the lock randomiser puts a key lock on its door, the game only checks
  that key, so the logic and tracker no longer also ask for the Slide Filter and X-Rays.
- **New option: Stars Emblems** (off by default). Stars Emblems replace a share of the filler items
  (`stars_emblems_percentage`, at least 5). Collect `stars_emblems_required` percent of them and you
  are given the Fuse Unit (the Stone & Metal Object with goal `mansion_escape`), which isn't found
  anywhere else. Each emblem shows how many more you need; any after that become a junk item.

Fun traps and client:
- **Traps are paced:** they queue up and play one at a time, at least 10 seconds apart. Room traps
  (Black and White, Upside Down, 1996, Mirror) wait until you walk into a new room. A Poison Trap
  waits until a Blue Herb is in logic or in your inventory or item box (new seeds).
- **Fake Item Trap** messages look exactly like the real ones: "You found your X." for your own
  world, "X sent you Y." otherwise, in the same colours.
- **Boss Rush** messages show the boss's name in red.
- **Long messages wrap** onto a second line instead of being cut off.
- **Item box records:** putting an item in the last two box slots and taking it out again no longer
  makes the client think your save is from another seed.
- **Compactor Room shortcut** waits until Barry's lift scene has played (jumping in before it could
  freeze Jill).
- **Key Map shortcuts** also unlock once the client has seen Jill in the room (the Cabin's never
  unlocked: the game switches its visited flag off again).
- **New fun traps, each for one room:** Black and White (the screen loses its colour), Upside Down,
  1996 (4:3, low resolution, CRT scanlines) and Mirror. Black and White replaces the Danger Flash (a YAML's
  `danger_flash_trap_weight` now sets the Black and White Trap's weight);
  the red flash now plays with the Critical Damage Trap. If a PC can't show a screen trap, it gets
  one it can show, and every message names the trap that played.
- **Fun trap messages come after the trap,** and Archipelago's "sent you" line with them.
- **Infinite Ammo lasts 60 seconds** (was 20).
- **/testtrap** reaches every trap; `/testtrap substitute <trap>` shows what a PC that can't show it
  would get.
- **On-screen messages no longer flicker** (they were redrawn 10 times a second).
- **The client loads all its code at start,** so replacing the .apworld while it runs can't break
  a trap; a trap that can't play is never lost silently.
- **The log shows how much ammo each delivery gave.**
- **The Launcher's "Generate Template Options"** now makes the same template layout (default
  first, ammo in order) as the one in the release.


## 0.9.34

- Random start room: Barry's Lock Pick is a normal check again. Barry gives it the first time Jill
  walks back into the Main Hall (seen in play), even if Lisa killed him in an earlier playthrough.
- Logic once marked as a guess is now confirmed in play: Falls Area -> Mining Area, the Plant 42
  room, the Visual Data Room and the Lab elevator.

## 0.9.33

- Random start beyond the Stone & Metal gate (Mining Area, Cabin, Residence Storeroom): instead of
  locking the Garden Shed door, the client puts the object in the gate for you from the start, so
  the gate is open both ways. The drawn object is a copy: if you pick it up it's taken away again,
  so there are never more than the game's two. The logic knows the gate is open.
- Boss Rush skulls disappear from the Key Map once the boss is dead.
- The Garbage Compactor Room shortcut now arrives at the Winding Underground Passage door (a spot
  checked in play) instead of Barry's lift.
- README, setup guide and credits brought up to date (random start room, Boss Rush, autoload,
  instant shortcuts; BhdTool's room jump method).

## 0.9.32

From TessarionAM's finished play-test seed:
- Broken Flamethrower: Barry's cave lift only goes down (the game won't take Jill back up), so the
  Broken Flamethrower is now always placed below it, before Lisa's door (Garbage Compactor Room,
  Winding Underground Passage or Underground Storage Room) and handed straight to Jill (there's no
  item box down there). The logic knows the lift is one-way. The "carry the flamethrower" warning
  is gone.
- Greenhouse Green Herbs 1-5 need the Herbicide (the plant must die first). Still junk checks.
- The Cerberus' Collar check (Dog Whistle) is junk, and leaves the tracker once you've received a
  Collar (the whistle stops working then).
- Shortcuts are instant: the same room jump as the random start room (fade to black, then the
  room). Pressing the button again cancels. The old "next door you go through" way stays as the
  fallback if the jump can't be set up.
- On-screen messages: the item's name is coloured like in the Archipelago client (progression
  plum, useful slate blue, trap salmon, other cyan); the rest of the line keeps its colour.
- Boss Rush: the Tracker tab lists the bosses defeated and left, and the Key Map draws a skull in
  each boss room (dim once the boss is dead; hover for the name). Neptune's kill bit is confirmed.
- The Fish Tank Room's second arrival spot from the corridor is known (no more position warning).

## 0.9.31

- Courtyard lifts (TessarionAM's play-test): they are now set for the room Jill is GOING to (the
  game's door/ride target, which changes before the room loads), so riding the pool lift down from
  the Water Pool no longer leaves the Battery lift at the top of the Falls Area.
- Courtyard lifts: a lift is only moved once it works in the game - the pool lift after the Square
  Crank drained the pool, the Battery lift once the Battery is in it. Moving the pool lift down
  before that let Jill ride up from the Falls Area without the crank, which the logic didn't allow.
- Random start in the Mining Area, Cabin or Residence Storeroom (beyond the Stone & Metal gate): the
  Garden Shed's door to the Roofed Passage stays locked until the Stone & Metal Object has been
  received, and the logic knows it. Walking through it first could leave Jill on the Mansion side
  with no way back (the gate is the only way back to the Courtyard, Residence and Caves).

## 0.9.30

- New option `random_start_room` (EXPERIMENTAL): `off` (default), `mansion_save_rooms` (Dining
  Room, East Wing Storeroom) or `save_rooms` (also the Mining Area, Cabin and Residence Storeroom).
  A new game starts in the Main Hall; about ten seconds in, the client moves Jill to the start room
  with the game's own room change (BhdTool's room jump method, our own code). It only happens once
  per new game. The world picks the room and checks the whole seed from there (simulated fill and
  softlock check, with the lock and door randomisers too); a room that doesn't work is skipped.
  Barry's Lock Pick check gives junk with this option (the intro replays when you first walk back
  into the Main Hall); the real Lock Pick is placed elsewhere.
- The client autosaves in the start room as soon as Jill arrives (with autosave on).
- Death Link "kill" now also arms autoload after death.
- Kitchen Elevator: named in the client, and the Key Map keeps Jill where she got in.
- "Auto sort waiting" is logged once per reason instead of every half second.
- Play-test logging: kill-table bits with the room (for the Boss Rush flags), Jill's real arrival
  spot when it doesn't match our door data, and Jill's state around a death (Death Link research).

## 0.9.29

- The client now always says whether autoload after death is on or off when it connects, and
  why (YAML, /autoload, or autosave off). 0.9.28 said nothing when it was off, so a test ran with
  it off and nobody could tell.
- New command `/autoload on|off` (no word = show the setting). It works on any seed with autosave
  on, without generating again, and is remembered for that seed. `/status` shows it too.

## 0.9.28

- New option `autoload_after_death` (EXPERIMENTAL, needs `autosave`): after Jill dies, the client
  loads your autosave slot by itself once the title screen's menu is up. It does what picking
  "Load Game" does, then picks the slot. Only after the client has autosaved at least once in
  this seed, so it never loads an empty slot or a save from another seed. If anything goes wrong
  it stops and tells you to load yourself.

## 0.9.27

- Doorknob, take two: 0.9.26 mended the knob only after it broke, but by then the East Wing Stairway
  had already loaded the broken door (TessarionAM's re-test). Now the client un-counts the second
  trip while Jill is still in the Dark Corridor, so the knob never breaks. A save where it's
  already broken is mended too (it works again the next time you enter the stairway).
- No more T-pose when the client connects to a save: the "put the weapon away" fix ran once per
  client run even with nothing to fix. It now only runs for a weapon Jill holds that isn't in her
  inventory, or straight after the random start took the Handgun away.

## 0.9.26

- The East Wing Stairway doorknob can't stay broken any more (TessarionAM's test 06). The door that
  breaks is the one between the East Wing Stairway and the Dark Corridor: after two trips the game
  says "The doorknob is broken. You can't pass through." The client now puts the knob back as new
  the moment it breaks. The old guard watched the wrong door (the 'C' Corridor one) and is gone.

## 0.9.25

- The Roofed Passage gate to the Garden Shed now stays open for good (TessarionAM's idea, test 07):
  - as soon as the Stone & Metal Object has been received from the multiworld, the client opens
    the gate - no need to put the object in;
  - if you put it in yourself, you can still take it back for the Altar, and the gate stays open
    afterwards. Before this, taking it back shut the Courtyard, Residence and Caves off for the
    rest of the game, while the logic still counted on them;
  - an object picked up from a gate the client opened is a free copy and is taken away again.
- Logic: the way from the Roofed Passage into the Garden Shed needs the Stone & Metal Object.

## 0.9.24

- Logic: the Stone & Metal gate only blocks the way from the Roofed Passage into the Garden Shed.
  From the Garden Shed the door to the Roofed Passage opens without the object (TessarionAM's
  test 07, 2026-11-14). The logic used to need the gate opened in both directions.
- The coupled door randomiser finds a working layout more often again (about 1 in 5 tries).

## 0.9.23

- New option `boss_rush` (EXPERIMENTAL, off by default). The Signal Rockets are locked behind seven
  bosses: the Crypt Crimson Head, Plant 42, Yawn (Library), Black Tiger, Neptune, Lisa Trevor
  (Altar) and the Lab Tyrant.
  - The client reads each boss's bit in the game's kill table. When all seven are on it sends the
    new "Boss Rush - All Bosses Defeated" check, which holds this world's Signal Rockets. They go
    straight into Jill's inventory (there's no item box on the way out of the Laboratory).
  - The Heliport's own Signal Rockets pickup holds something else instead.
  - A notice for each boss; a warning in the Main Laboratory if any of the other six are still
    alive (the Laboratory self-destructs after the Tyrant). `/bosses` lists them.
  - The boss bits come from one recorded run each: test plan 04 confirms them.
- The Courtyard lifts now follow Jill (TessarionAM, 2026-11-14: a lift left on the other floor
  nearly soft-locked a run). When she enters the Garden Shed, Main Garden or Water Pool both lifts
  are put at the top; when she enters the Falls Area, Zigzag Path or Mining Area both go to the
  bottom. The client writes this once per room entry, never during a ride. The lift positions
  (+0x249 bits 1 and 2) were read from the recorded run; test plan 08 checks them in the game.

## 0.9.22

- Logic: the Courtyard's one-sided puzzles are now modelled the way they work in the game
  (TessarionAM, 2026-11-14):
  - The Stone & Metal Object only goes into the Roofed Passage gate from the Mansion side. From
    the Garden Shed side the gate counts as open only once it has been opened from the Mansion.
  - The Square Crank only drains the pool in the Water Pool. The way back up from the Falls Area
    is the drained pool or the Battery lift (the Battery goes in at the Falls Area end), so the
    logic never expects you to carry the crank to get back to the Mansion.
  - The cave ladder behind the waterfall needs the crank (to refill the pool) and the powered lift.
- Door randomiser: these three doors (the gate, the pool lift, the Battery lift) now stay where
  they are. Their rules belong to the rooms, not to where the doors lead. Before this, a layout
  could make the Roofed Passage reachable only through the gate from the wrong side, which was
  impossible in the game.
- Test tools: the flag poke helper has the Stone & Metal gate candidates (test plan 07); the boss
  watch names Neptune.

## 0.9.21

- New check: the Shotgun Shells in the Lab B3 Cell (flag +0x2FB bit 4, seen in the logs of
  2026-11-13 and 2026-11-14). It is added at the end of the location list, so no existing
  location ID changes.
- The East Wing doorknob guard stands down when the door lock randomiser has given that door its
  own lock, so the two never fight over the same door.
- A failing step of the Fun Trap screen effect is now logged as a warning instead of hidden.
- Development tools for the next tests (in `dev/`, with step-by-step plans in `dev/test_plans/`):
  a death and reload memory test, a load menu watch (autoload), a room jump test (random start
  room) and a boss watch (Boss Rush goal).

## 0.9.20

- The client log now lists the locked door sides of each room Jill enters, with each door's
  unlock flag and whether it is set ("Locks in 0x10b: ->0x117 type 22 flag 39 open"). This is to
  find out why a door that was already open (the Graveyard gate to the Large Gallery) can be
  locked again later.

## 0.9.19

- Key Map shortcuts now go to every typewriter room (the game's 11 save rooms: Mansion Drug Room,
  Dining Room, East Wing Storeroom, Cabin, Residence Storeroom, Room 003, Mining Area, Garbage
  Compactor Room, Altar Stairway Passage, Lab Item Box Room, Lounge Room). The Main Hall, Garden
  Shed and Lab Entrance shortcuts are gone. Each still unlocks once the room has been visited.
- The East Wing Stairway doorknob (which breaks after two uses in the game) is kept unbroken: the
  stairway side of that door is held at its "opens from this side" lock. This is a first version;
  the client logs what it finds on that door so it can be confirmed.

## 0.9.18

- Fixed: the Danger Flash Trap never showed. On 64-bit Python a Windows bitmap handle was passed
  as a 32-bit number and the drawing call failed ("int too long to convert"). Every Windows call
  it makes now declares its types. A failure is now logged as a warning, not hidden.

## 0.9.17

- Fixed: after Jill died (or a save was loaded), Key Map shortcuts, the Wrong Door Trap and the
  door randomiser stopped working for the rest of the session. A death or load frees the game
  object that holds the room's doors; the client kept the old address and never found the new
  one. It now looks for the new one straight away.
- `/unstick` confirmed in game: it cleared the stuck menu state (flags 0x10a0 -> 0xa0).

## 0.9.16

- New `/unstick` command: if the game behaves as though a menu is still open (the camera
  doesn't follow Jill, you can't interact or open the inventory, and the client says "Close
  the menu first"), it resets the menu state and logs the values it found.
- Fixed: an autosave could be made while a pickup prompt was on screen; loading it left the
  game stuck in that menu. Autosaves now start only in a frame where Jill can move.
- Fixed: a save from an earlier seed was accepted as this seed's when it had no seed tag but
  did have a delivery record, and its old pickups were sent as checks. A save without this
  seed's tag that has pickups done is now always treated as another seed's (`/adopt` overrides).

## 0.9.15

Door randomiser fixes. It is now marked **experimental** (option, YAML, README): it still needs
more play-testing, so keep a spare save.

- Fixed: after loading a save, doors stopped being randomised (and a Wrong Door Trap or shortcut
  never fired). The client kept using door data it had found before the load. It now checks
  every room that the game's door list belongs to the room Jill is in, and that the door
  animation table entries are still where it found them; if not, it looks for them again
  (a few seconds) and carries on.
- Fixed: the ceiling trap could lock Jill in the Living Room. The Marble Room's exit had been
  shuffled to lead into the Living Room, and the trap only locks the door by where it normally
  leads. Both Marble Room doors now stay where they are. Needs a new seed.
- Fixed: cancelling a Key Map shortcut put back the door animation table but left the door
  itself leading to the shortcut's room (a combination that can crash the game).

## 0.9.14

Faster generation with the door randomiser. No gameplay changes.

- Some door lock layouts can never be built, or never pass the logic check, for the door
  randomiser (about a third of regional lock layouts). Generation used to try 400 door layouts
  on each one before rolling new locks, which could take over a minute. It now gives up on a
  lock layout after 25 failed builds or 60 failed logic checks, and tries up to 12 lock layouts
  (was 6). Measured over 180 test seeds: every seed generates, typically in 1-2 seconds.

## 0.9.13

Optimisation, clean-up and release preparation. No gameplay changes.

- Client: about half the memory reads per update (50 to 25) and half the processing time. Jill's
  object is looked up once per update, the room flag positions are computed once, the item box
  is only read when an Insecticide Spray leaves the inventory, and room flags are read once and
  reused.
- Client: the item box research log is off by default (`/boxdebug on` enables it).
- Removed unused code: an old pickup table, two unused delivery and pickup helpers, an unused
  layout function and an unused module lookup.
- Option descriptions rewritten; the example YAML is now a complete, documented template that
  is tested against the implemented options.
- The research tools moved to `dev/` and now share the client's code instead of a copy.

## 0.9.12

- The door randomiser works in the game: the client redirects each door, ladder and lift as
  you enter a room. The Key Map shows where a door leads once you have used it.

## 0.9.10 - 0.9.11

- Fun traps are announced only once the prank is over. The Fake Item trap names the fake item.
- Key Map: follows Jill between floors; shows the new room immediately after a door; door
  tooltips list every requirement.
- Logic: the Secret Passage drop is one-way; the passage where Lisa roams needs the Broken
  Flamethrower; the Gallery Insecticide Spray location is sent when a spray is used; the
  Courtyard Study door needs only the insignia.
- New: Key Map shortcuts to the Main Hall, the Garden Shed and the Laboratory Entrance.
- Options that are not implemented are hidden.

## 0.9.9

- Door randomiser generator and logic (coupled and decoupled).

## 0.9.6 - 0.9.8

- Random starting inventory: Jill no longer holds an invisible Handgun at the start.

## 0.9.0 - 0.9.5

- Door lock randomiser (Mansion only, regional, full) with a configurable locked door count.
- Key Map redesign: door colours by key, Jill's room from her actual position, hover details.
- Game resolution setting.

## 0.8.x

- Fun traps, including the Wrong Door trap. Ending detection for the helicopter goal. Logic
  audit against Evil Resource for Jill on Normal.

## 0.5 - 0.7

- The whole game as one world: every detectable pickup, maps, files and first room visits as
  locations. Item box delivery, the item box anywhere, automatic sorting, autosave, door skip,
  traps, special items, Death Link, the Tracker and the Key Map.
