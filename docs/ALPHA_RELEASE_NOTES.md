# Football Universe — Alpha release notes (v0.1 Alpha, stabilized)

A local football-management sandbox in which **you are a sporting director**: you search for players, scout, negotiate, sign, sell and loan,
advise a head coach who decides for himself, answer to an owner, and — if it goes wrong — look for another club. The football world around
you lives on its own (AI clubs trade, finance themselves, hire and sack). Everything runs on your computer: **no internet and no Docker are
needed to play**.

## First run (Windows)

Requirements: Windows 10/11, Python 3.11+ (installed once), Node.js 18+ (only needed the first time, to build the browser app).

1. Double-click **`Start-FootballUniverse.bat`** in the project folder (or run `powershell -ExecutionPolicy Bypass -File scripts\start.ps1`).
   - First run only: it creates `.venv`, installs the Python package (needs internet once for `pip`) and builds the browser app (`web\dist`).
   - It checks that the port (8000) is free, opens the browser at <http://localhost:8000> and prints clear errors if anything is missing.
   - Options: `-Port 8001`, `-Saves D:\mysaves`, `-Snapshot <file>`, `-NoBrowser`. Closing the window stops the game.
2. **Worlds & saves** → create a world.
   - *Synthetic* — fully offline, always available (all names are generated and labelled "synthetic"). Start with `tiny` (the fastest) or `small`.
   - *Real* / *Hybrid* — real clubs and players from a local snapshot (`data\tm_live\snapshots\latest.json`). The snapshot is **not** in Git
     (licence: local use only); without it these modes are unavailable. See **Full real world** below.
3. The career wizard opens: name, background (sets starting reputation), time-stop preferences, then **a club** (any club in any country is open to you) or "start unemployed".
4. **Continue ▶** advances until something needs you. Look in **Inbox**, **Director → Transfers / Squad planner / Scouting / Coach, staff, owner / Jobs**.
5. **Save** stores the game under the world's name (one click; Shift-click asks for another name). Autosave `<name>-auto` runs after long advances.
   Close the app any time; start it again and use *Worlds & saves → Load*. Saves are never deleted by the game.

## Full real world (7,359 clubs)

1. In PowerShell:

   ```powershell
   cd "$HOME\source\repos\FootballUniverse"
   ```

   ```powershell
   .\Start-FootballUniverse.bat
   ```

   The window must print `Real-data snapshot: ...\data\tm_live\snapshots\latest.json`. If it says no snapshot was found, the real world cannot be built.
2. **Worlds & saves** → *Database*: **Real Database — only countries with real data** → **Create world**. The *Database size* list is greyed out:
   Real mode is always the full world (7,359 clubs, 211 associations, 196,033 real players plus 25,999 labelled synthetic people).
3. Creation takes about **4 minutes**. Then the career wizard opens. Press **Save**; later use *Worlds & saves → Load* (≈ 1 s).

Do **not** pick *Synthetic* or *Hybrid* if you want the full real world. The notice on the world page says "825 real clubs / 58 leagues":
that counts only the older base dataset; the *Clubs* figure below it (7,359) is the real size.

## What you can do
- **Search** every player (public view only: perceived rating ±3, value, wage, contract; filters by country, age, rating, value, wage, months left, free agents).
- **Scout**: scouts give estimates, not facts (own blind spots, noise shrinking with viewings; reports arrive in the Inbox).
- **Transfers**: availability enquiry, bids (transfer / loan, instalments, bonuses, sell-on, buy options), seller counters, player contract terms,
  free agents, offers for your own players, transfer/loan lists, release, renewals.
- **Coach**: you advise (give a player more games, rest him, suggest a formation, more games for the young, recommend a signing). He may agree for eight weeks —
  advice then tilts his selection a little, never fixes it — or refuse and say why; repeated disregard of him costs trust.
- **Owner**: ask for more budget (60-day gap); the owner reviews you monthly. **Your own contract** (wage, term, renewal, resignation, compensation if dismissed).
- **Jobs**: apply or wait for approaches (they stop time; an offer lasts a month). Dismissal never ends the career: you continue in the same world.

## Known limitations (honest list)
- **Alpha:** expect rough edges. Balance is "plausible", not calibrated; real-data realism is limited by the importer's estimates (ability is derived from market value).
- **Small/medium synthetic worlds drift**: player population grows ≈ 4%/year and mean ability ≈ +0.7/year; free agents rise to ≈ 15% of players (mostly amateurs).
  Tiny worlds are stable for 30+ years (see `docs/WORLD_BALANCING_REPORT.md`).
- **Real snapshot:** public values at the very top are still high (≈ €200–260m); J1 and K League are very flat leagues (club strength nearly equal);
  Spain's 3-non-EU registration limit is applied without dual passports, so Real Madrid starts with several stars unregistered (and some foreign signings are refused with
  "could not be registered").
- Performance of the full real world: creation ≈ 4 min; ≈ 1–7 s per simulated day, ≈ 55 s per month. `medium`/`large` synthetic worlds are slow too and were not played.
- A *Continue* advance has a 400-day safety limit; a long fixed advance (1y) simulates everything but still stops for actions you enabled in the wizard.
- Scenario coverage in the browser: small Estonian club (free-agent signing), European giant (buy with counter and terms, listing a player), unemployed
  director (apply, approach, accept, new employer), real save/load after full restart. A **mid-level European club** was only checked through the job market and the headless scenario bot.
- Scouting: own-squad players are not scouted; there is no attribute-level scout opinion; availability enquiries each post an Inbox message.
- No manual tactics or line-up by design. No owner, federation or agent modes (not in this alpha).
- Tooling: native browser dialogs are no longer used (inline confirmations) — if a confirmation looks different from earlier versions, that is intended.

## Checks (2026-12-10, final code)
- Full test suite: 524 of 524 passed.
- Stress on the full pinned snapshot: 4 of 4 passed in 2 h 04 min (two real seasons 23 min; hybrid season + save/load equals continuous 40 min;
  three seasons of international editions + reload mid-edition 43 min; synthetic large season 18 min). Invariants and competition consistency clean after every season.
- Save/load determinism: the state hash after load equals the continuous run (stress and test suite).
- Frontend production build passes.
- Full real world created, saved and loaded through the launcher.

## Where things are
- Saves: `saves\` next to the launcher (or the `-Saves` folder). Real snapshot: `data\tm_live\snapshots\latest.json` (local only).
- Docs: `docs\FOOTBALL_DIRECTOR_V1_REPORT.md` (director), `docs\WORLD_BALANCING_REPORT.md` (balance), `NEXT_SESSION.md` (state and tech debt), `docs\ROADMAP.md`.

## Next stage
Your own play-testing. Please note anything that feels wrong in money, deals, the coach or the Inbox; those notes steer the next stage.
