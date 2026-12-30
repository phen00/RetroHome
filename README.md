<p align="center">
  <img src="assets/icon.png" width="128" alt="RetroHome">
</p>

> [!NOTE]
> **A personal project.** I made RetroHome for myself and I'm only putting it here to make it
> easier to share with friends. Feel free to use it! If something doesn't work, open an
> [issue](../../issues) and I'll try to fix it.

<h1 align="center">RetroHome</h1>

<p align="center">
  <a href="../../releases/latest"><b>⬇ Download the latest release</b></a>
</p>

> [!IMPORTANT]
> **RetroHome requires [EmuDeck](https://www.emudeck.com/).**
> RetroHome is the front end: it shows your games and tracks your achievements. **EmuDeck
> installs and configures the emulators that actually run them.** Install EmuDeck first
> (Steam Deck or Windows), let it set up your emulators and `Emulation/roms` folder, then
> install RetroHome. Without EmuDeck, games won't launch.

---

## Why RetroHome?

Because downloading games on Steam Deck can be a hassle. You no longer need to enter desktop mode to unzip those roms. It'll do it for you. All you need to do is point it at the download and it'll handle the unzipping and placement into the correct folder.

## Features

### 🎮 A home screen worth coming back to
- Your games on a shelf, **as boxes in their real shapes**, with box art fetched automatically
- **Full-screen game art** behind whatever you're browsing, with its pixels kept crisp
- Recently played first, favourites one press away, and a full library grid for big collections
- A **quick menu** on Start, and a touchscreen that works everywhere
- Fits your screen perfectly, from the Steam Deck to 1440p, 4K and ultrawide monitors

### ⚡ One press to play
- Built on top of **EmuDeck**: it finds your EmuDeck ROM folder and launches every game
  through the emulators EmuDeck installed and configured
- The right emulator for each console, automatically: RetroArch, DuckStation, PCSX2,
  Dolphin, PPSSPP, Cemu, RPCS3 and many more
- Multi-disc games show up once, and you choose your disc when you hit Play
- Play time is tracked for every game

### 🏆 RetroAchievements, front and centre
- Sign in once and see your progress on every game: points, badges, and the next achievement to chase
- Recent unlocks and the games you're halfway through, right on the home screen
- Your library shows **only the games that have achievements**, so you always know what's worth playing
- A full achievement list for any game, with rarity, unlock dates and hardcore status

### 📈 Level up as you play
- Every achievement earns XP towards **your RetroHome level**, and rarer achievements are worth more
- Your level is shown as a **crest that keeps evolving**. Unlock new looks as you climb.
- Finish a game for a **Platinum**, or 100% it in hardcore for a **Mythic**
- Show them off in your **trophy case** and on your profile

### 📋 After-action report
Close a game and get a proper debrief: every achievement you unlocked, the XP you earned, your
progress in that game, and your XP bar filling up as you level, just like your favourite shooters.

### 📚 Discover new games
- Browse **every console and every game on RetroAchievements**, right from your couch
- **Search every console at once**, and see the newest achievement sets on the home screen
- Open any game in the **built-in browser**. Downloads are **unpacked and filed into the right
  folder automatically**, ready to play.

### 👥 Made for sharing
- See **what your friends are playing** right now, and get a notification when they start
- Multiple users with their own achievements, favourites, history and optional PIN
- Optional online accounts to keep your profile in sync across devices

### 🕹️ Controller-first
Every screen works with a gamepad: Steam Deck, Xbox, PlayStation, Switch Pro and Stadia controllers,
with prompts that match yours. Keyboard and touch work too.

### 🔄 Always up to date
RetroHome tells you when there's a new version and installs it for you.

## Get started

**1. Install EmuDeck (required).** Get it from [emudeck.com](https://www.emudeck.com/) and run
its setup on your Steam Deck or Windows PC. It installs the emulators and creates your
`Emulation/roms` folder. Put your games in the matching console folders (`roms/snes`,
`roms/psx`, …).

**2. Install RetroHome.**

**Windows:** download `RetroHome-…-Windows-x64.zip` from
[Releases](../../releases/latest), unzip it anywhere, and run `RetroHome.exe`.

**Steam Deck:** download `RetroHome-…-Linux-SteamDeck-x86_64.tar.gz` in Desktop Mode, extract it,
and run `install-steamdeck.sh`. It adds RetroHome to your apps and to Steam, ready for Game Mode.

**3. First launch:** choose your EmuDeck ROM folder (it's found automatically), then
choose **Sign in with password** to connect RetroAchievements. That's it.

> Windows may say "Windows protected your PC" the first time. Click **More info → Run anyway**.

## Good to know
- **EmuDeck is required for now.** RetroHome doesn't install or configure emulators itself; it
  hands each game to the emulator EmuDeck set up. Support for other setups may come later.
- To earn achievements, sign in to RetroAchievements inside your emulators too (e.g. RetroArch).
- Only download games you're entitled to play.
- Power users: custom emulator setups, the online server and building from source are covered in
  the [full guide](docs/GUIDE.md).

<p align="center"><sub>RetroHome is a fan project and isn't affiliated with RetroAchievements, EmuDeck or any console maker.</sub></p>
