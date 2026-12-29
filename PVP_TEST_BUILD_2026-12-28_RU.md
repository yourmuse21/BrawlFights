# PvP test build — 28.12.2026

## Included flow
- The main menu's «Режимы» section contains PvP.
- Players are paired through one process-wide queue.
- Search can be cancelled before pairing without a loss.
- While waiting in the public queue, a player can switch to a dedicated «Тест против бота» match.
- Bot test matches are created outside the public queue and do not consume or cancel another human's queued search.
- The bot builds a random three-fighter team from the fighter catalogue and automatically confirms its placement.
- Bot actions have a variable 2.2–4.0 second pause. It checks legal targets, prioritizes low-health targets and prefers attacks that can finish a fighter.
- The battle screen labels the opponent as «Команда бота» and shows «Ход бота» when appropriate.
- Each match owns a separate shared battle state and lock.
- Each player sees only their own positions during placement.
- Placement has a 5-minute server timer; an unfinished placement ends without a winner or loser.
- Both players confirm placement before a random first turn is selected.
- Each player can control only their own fighters.
- Each turn has a 5-minute server timer. The timer is atomically advanced with the action so an expired turn cannot race an action update.
- A player can end their phase early or forfeit; forfeit is a loss.
- Both players receive a result notice after a win, forfeit, or timeout.
- Team super meters are independent.

## Fighter attack handling
- Normal attacks use front-line target selection.
- Dynamike and Tick use direct target selection.
- Poco uses column targeting.
- Volt uses direct targeting at the required Volt level.
- White uses the all-enemy attack without a selected target.
- Nadjiya has the vase + snake selection flow and the super follow-up option.
- Existing defensive abilities and registered supers are routed through the shared ActionExecutor.

## State and restart behavior
PvP match state and timers are currently in process memory. A bot process restart clears the queue and active matches; active matches are not restored from PostgreSQL yet. This is an explicit limitation of this test build.

## Verification
- GitHub Actions Python compile step succeeded on the latest PvP integration run.
- PvP manager, battle, and runtime tests passed in the latest run: 401 tests passed overall, including the second-player skin/super, attack handoff, private placement, and end-turn checks.
- The repository-wide suite still reports 60 failures in existing non-PvP tests. The same 60-failure baseline appeared in earlier development-branch runs; the full repository suite is therefore not green.
- The PvP test bot has automated runtime tests for its automatic placement, isolation from the public queue, and a legal attack with turn handoff.
- Telegram UI handlers compile successfully; the bot-versus-player flow still needs a live check in the dev bot.
