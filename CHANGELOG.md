# Changelog

## 1.4.3 — 2026-12-30
**Steam Deck Game Mode**
- Fixed RetroHome crashing to the Steam library when a game starts
- Fixed the in-game menu (left stick + right stick) not showing, or showing at the wrong size
- RetroHome no longer covers the game that is starting when the screen size changes
- The Steam library no longer shows for a moment when you close a game after using the in-game menu
- RetroHome now writes a log you can send if something goes wrong

## 1.4.2 — 2026-12-30
- The top of the home screen is just Home, Library, Get games and Favourites. Your consoles are in the Library
- Home shows the games you played or added most recently, newest first, with your library at the end of the row
- **Get games** is the new name of the RA Library
- *All games* in the library is in alphabetical order

## 1.4.1 — 2026-12-30
- **Library button** next to Home at the top, for all your games
- In the library, your consoles are now a list on the left with how many games each has, so it stays easy to
  browse with a lot of consoles
- The RA Library shows the most popular consoles first. **All consoles** at the end of that row opens the full list

## 1.4.0 — 2026-12-30
**RA Library**
- Browse it like a store: shelves with new sets, every console, and the biggest sets for each console
- Every game has its own page with pictures, achievements, release year, genre and how long it takes, and a
  **Download** button that opens the browser so you can find the file. Games you already have say **Play**

**Every screen redesigned to match the home screen**
- The library is a grid of tiles with your consoles along the top
- Profile: your picture and level on top, then your numbers, recently played games and trophies
- Achievements: the game and your progress on the left, the list on the right
- The quick menu and in-game menu are a bar of buttons along the bottom. The in-game menu also shows the
  achievements most players get next

**Artwork from SteamGridDB**
- Large backgrounds, logos and square tiles for console games, once you turn it on in *Settings → Games →
  SteamGridDB artwork*. It's free: sign in with Steam and RetroHome picks up your key
- Games it doesn't have keep their screenshots and boxes, and artwork you scraped yourself always comes first
- Fixed some large logos not showing

**Cleaner look**
- A lighter typeface and a new set of icons
- Screenshots from old consoles are smoothed and blend into the background instead of showing as big blocks
- Game tiles are filled with art from edge to edge

## 1.3.0 — 2026-12-30
- **New home screen:** a small row of games on top, and the selected game fills the rest with its art, its own
  logo, Play and how far you are. Press down to go into a game's page and on to the cards
- Backgrounds are screenshots of the game being played, no longer title screens with the name in them
- Uses the logos and fan art from EmuDeck's and ES-DE's scrapers if you have them

## 1.2.0 — 2026-12-30
**Emulators**
- RetroHome installs the emulators your games need and keeps them up to date. EmuDeck is now optional; if you
  use it, everything it set up keeps working as it was
- Starting a game without its emulator offers to install it, then starts the game
- Shows which consoles still need a BIOS file, and where it goes

**In-game menu**
- Press both sticks to pause any game: resume, save, load, fast-forward, achievements or quit
- The same button combos in every emulator, and you can change them in Settings

**Achievement pop-ups**
- Earning one shows its badge, its name and how many percent of players have it, then what it was for, with a
  sound. Rare ones (under 10%) get a gold ring and a bigger sound
- Four sounds to choose from in *Settings → Account*, or use a file of your own. *Try the pop-up* plays it

**Buttons**
- One controller layout for Dolphin, PCSX2 and DuckStation, with an undo
- Choose whether A in Nintendo games is where Nintendo has it, or the button that says A

**A new look**
- Your games stand on a shelf as boxes in their real shapes, over full-screen game art with crisp pixels
- **Quick menu:** press Start (or the Xbox / PS button) on any main screen for your library, friends,
  settings and quit
- Settings are sorted into categories. New: highlight colour, button names, menu sounds and animations
- Shortcuts to your library, the RA Library, search and settings at the top of the home screen
- A game's achievement page says what kind of game it is and how long it usually takes to beat

**Steam Deck**
- **Touchscreen:** tap games, tabs and button prompts, and drag to scroll
- Battery level next to the clock
- Prompts show the Deck's own button names in Gaming Mode
- Time the Deck spends asleep no longer counts as play time
- Uses less power when you're not pressing anything
- Arrows and ticks no longer show up as empty boxes
- The installer adds RetroHome to Steam by itself

**Fixed**
- A damaged settings file no longer wipes your users, favourites and play time: RetroHome goes back to
  its last good copy
- A second controller could stop working after another one was unplugged
- Closing the browser while a download was unpacking could lose the game. It now finishes first, and
  asks before cancelling a download
- When RetroAchievements asks RetroHome to slow down, it waits and tries again instead of giving up
- When your RetroHome account signs out, RetroHome tells you instead of quietly not syncing
- Memory use kept growing while browsing large libraries on big screens

## 1.0.17 — 2026-11-02
- Fixed Wii and GameCube games named only by their game code (like `RMGE01.wbfs` in a
  `Super Mario Galaxy [RMGE01]` folder) not being recognised: RetroHome now reads the game's name
  from the disc itself, so it gets the right title, box art and RetroAchievements set
- `.wia` Wii and GameCube images are now recognised

## 1.0.16 — 2026-10-25
- **Search in the RA Library:** press Y on the console screen and type a name (like "fire emblem")
  to find every game with achievements on every console, with its console shown next to it.
  A gets the game (or plays it if you have it), X shows its achievements

## 1.0.15 — 2026-10-23
- **RetroHome accounts:** RetroHome Online now just works. The first time you choose a user,
  RetroHome asks for an email and a password to create your account (or *Not now*), and it
  connects to the RetroHome server by itself. No server address to enter
- Your level, awards, favourites and play time stay in sync across your devices. Other players
  only see your name, never your email
- Signing in on another device: choose **Sign in with email** on the user screen, or
  **Settings → RetroHome account**

## 1.0.14 — 2026-10-22
- Fixed games not starting on the Steam Deck ("The emulator closed straight away… exit code 127"):
  emulators were picking up libraries bundled with RetroHome instead of SteamOS's own
- When an emulator closes straight away, the message now includes what it printed, and its full
  output is saved to `emulator.log`

## 1.0.13 — 2026-10-22
- Fixed the built-in browser opening behind RetroHome in Steam Deck Desktop Mode: RetroHome now
  steps out of the way while the browser is open and comes back when it closes
- B on RetroHome's "Browser open" screen closes the browser, so it can't get stuck. If the browser
  hasn't appeared after a while, RetroHome says so
- Fixed the built-in browser crashing in Steam Deck Gaming Mode ("Could not initialize GLX",
  exit code -6, even in compatibility mode). The browser no longer inherits Steam's overlay, and
  if it still crashes RetroHome tries other graphics setups, down to fully software drawing, and
  remembers the one that works (separately for Gaming Mode and Desktop Mode)
- **Settings → Browser graphics** replaces "Browser compatibility mode": Automatic, or pick a setup

## 1.0.12 — 2026-10-22
- Fixed updates not installing on the Steam Deck when RetroHome is launched from Steam: the
  update now installs while RetroHome is still open and it restarts straight into the new version

## 1.0.11 — 2026-10-22
- Fixed the built-in browser crashing on the Steam Deck ("exit code -6"), which also stopped
  **Sign in with password** and the RA Library from working
- If the browser still crashes when it opens, RetroHome reopens it in compatibility mode (no GPU
  acceleration) and keeps using that. It can also be turned on in **Settings → Browser
  compatibility mode**
- **Settings → Browser for the RA Library** now opens a test page in release builds, and the error
  message shows where the browser's log is instead of suggesting a reinstall
- RetroHome now remembers windowed mode on the Steam Deck too

## 1.0.10 — 2026-10-22
- Fixed signing in, achievements, pictures and updates on the Steam Deck failing with
  "CERTIFICATE_VERIFY_FAILED"
- **Sign in with password:** opens retroachievements.org in the built-in browser; sign in there
  and RetroHome picks up your Web API key and signs you in, so you don't have to copy it
- Fixed achievements not loading again after switching RetroAchievements account until RetroHome
  was restarted

## 1.0.9 — 2026-10-22
- The XP bar along the bottom of the home screen is now always the same length
- Favourite and Achievements now sit next to the Play button; the bottom right only shows
  Library and Settings while a game is selected
- Removed the large cover picture on the right of the home screen and the level badge next to
  your name (your level is in the XP bar)

## 1.0.8 — 2026-10-22
- New row of cards on the home screen: **Continue hunting**, **New on RetroAchievements** (the
  newest achievement sets on the site; A shows a set's achievements, X gets the game or plays it if you
  have it) and **Friends** (who's playing; opens your friends list)
- Your level and XP now sit in a bar along the bottom of the home screen
- Smaller button prompts at the bottom right
- Fixed the achievement count overlapping the points on the home screen

## 1.0.7 — 2026-10-22
- **Friends:** a new Friends tab on your profile shows the people you follow on RetroAchievements
  and what they're playing right now (or last played). **Add a friend** opens their RA page so you
  can follow them. A on a friend opens their game's achievements, X plays it if you have it
- RetroHome tells you when a friend starts playing (turn off in **Settings → Friend notifications**)
- **Played games** now lists every game in your RetroAchievements history, not just the ones
  started from RetroHome, newest first. Hours are still counted for games started from RetroHome
- RetroHome now checks for updates every time it starts (it used to wait 6 hours between checks)

## 1.0.6 — 2026-10-22
- **Platinum is now the award for beating a game** (hardcore or softcore). The separate Beaten
  award is gone; games you'd already beaten count as Platinum
- Your profile's Overview now shows your RetroAchievements points, softcore points, RetroPoints,
  achievements unlocked and site rank

## 1.0.5 — 2026-10-22
- **Automatic updates:** RetroHome now checks GitHub for new versions at start-up, shows what's
  changed and can download and install the update itself (RetroHome restarts; settings and
  progress are kept). Check any time in **Settings → Check for updates**, or turn automatic checks
  off in Settings
- At most three notifications are shown at once

## 1.0.4 — 2026-10-22
- If an emulator's folder exists but the program is missing (for example when EmuDeck's RetroArch
  download didn't finish), RetroHome now says so and tells you to reinstall it in EmuDeck, instead
  of "Couldn't find…"

## 1.0.3 — 2026-10-22
- Emulators are now found through EmuDeck's own launcher scripts, so RetroHome launches games
  wherever EmuDeck installed them
- **Settings → Emulator setup** now lists every emulator found, which consoles can't launch yet
  and why, and where RetroHome looked

## 1.0.2 — 2026-10-22
- Fixed games not launching with recent EmuDeck versions on Windows ("Couldn't find RetroArch…"):
  RetroHome now finds emulators in EmuDeck's current install folder
- Added **Settings → Emulators folder** to choose the emulators folder by hand
- Start (Options on PlayStation, + on Switch) or the Home/PS button now closes the browser,
  including on controllers the browser couldn't read before
- Button prompts now match your controller: Xbox, Xbox 360, PS4, PS5, Switch Pro, Stadia and Steam Deck
- Improved controller support in the browser for PlayStation, Switch and Stadia controllers

## 1.0.1 — 2026-10-22
- Fixed the RA Library tab missing when you have no games yet; the empty home screen now has
  an **Open RA Library** button
- The RA Library tab now appears straight after signing in to RetroAchievements
- Clearer messages explaining that EmuDeck is required

## 1.0.0 — 2026-10-22
- First release
