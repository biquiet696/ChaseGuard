<p align="center"><img src="assets/banner.png" alt="ChaseGuard" width="100%"></p>

# ChaseGuard (mwfixes fork)

Stability fixes and crash recovery for **Need for Speed: Most Wanted (2005), v1.3**, as one ASI plugin.

ChaseGuard 3 is a fork of [mwfixes](https://github.com/GrimMaple/mwfixes) by **GrimMaple** (2018, GPL-3.0). It contains
all of mwfixes' game fixes, ported to C and made safe to install (every byte of game code is checked before it is
changed), plus ChaseGuard's own crash-recovery layer and diagnostics. The original mwfixes source is kept unchanged in
[`original/`](original).

> Provided *as is* - use at your own risk.

## Install

Requirements: NFS Most Wanted (2005) `speed.exe` **v1.3** (English, 6,029,312 bytes) and an ASI loader that loads
`*.asi` from `scripts` (for example [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader) as
`dinput8.dll`). No Visual C++ Redistributable is needed.

1. Remove `MWFixes.asi` / `MWFixes.ini` (ChaseGuard contains them) and `MWCrashFix.asi` (it must not run together with
   ChaseGuard) if you have them.
2. Copy `ChaseGuard.asi` and `ChaseGuard.ini` from the release zip into `<game folder>\scripts`.
3. Start the game. To uninstall, delete both files.

`chaseguard.log` is written to the game folder. It starts over when it is larger than `MaxLogKB` at game start.

## What it does

### Fixes from mwfixes (GrimMaple)

| Fix | Setting | What it does |
|---|---|---|
| Memory checks | `StabilityFixes` | `0x464EE6` / `0x464F47`: the game's `use_best_fit` memory test always fails |
| `Attrib::StringToLowerCaseKey` | `StabilityFixes` | `0x4549BF` read a `NULL` string; a check in the padding before the function returns `0` instead |
| `0x57D105` | `StabilityFixes` | `mov edx, [ecx]` with `ECX = NULL` when cops or roadblocks are unloaded; the loop is left instead |
| Roadblock spawn R6025 | `PreventPurecall` | `0x43E005` calls slot `0x80` of an already destroyed interface (`_purecall`); the spawn function returns `false` instead. Some roadblocks may not spawn. ChaseGuard also logs what the object was |
| Timebug | `TimebugFix` (off) | resets the global timer whenever a race timer restarts |

mwfixes writes its bytes without looking. ChaseGuard checks **every original byte** of each fix first (the game
instruction it replaces and the `int3` padding it uses), applies a fix as a whole or not at all, and rolls back if a
write fails. On a different `speed.exe`, or if another plugin already changed that code, the fix is skipped and the log
says why. mwfixes' `AddPurecallHandler` option (crash on purpose to get a dump) is not included: ChaseGuard's own
pure-call handler and log replace it, and the original wrote into a live C runtime function at `0x7C56B0`.

### ChaseGuard

**Why R6025 happens.** `0x890970` is the virtual table of the game's interface base class (EA's COM-style interfaces).
The constructor `0x401F10` registers an interface with its owner object as a `{type, pointer}` pair (`0x5D7930`);
every destructor stores `0x890970` back and unregisters it (`0x5D5A50`). That table has a single slot, the destructor:
slots 1-8 are floats and slot 9 onwards is `_purecall`. So R6025 is a **virtual call on an interface that was already
destroyed**: some game code keeps a pointer to it after its owner deleted it.

**Interface registry fix** (`FixInterfaceRegistry`). The game's unregister function is
`v.erase(std::remove(v.begin(), v.end(), x))` with the one-argument `erase`: an interface listed twice leaves a
dangling pointer in its owner, one that is not listed makes the copy loop overwrite the heap past the end of the
vector. ChaseGuard replaces it with a correct version and logs both cases. It also remembers the last 1024 destroyed
interfaces, so every R6025 is logged with what the object was: type, owner, the destructor that removed it, how long
ago, and whether the owner still lists it.

**Exception handler.** It handles an access violation only when it can prove from the instructions that the fault
comes from game code, and only in these cases:

| Situation | What ChaseGuard does |
|---|---|
| A game instruction reads/writes through a broken pointer (`mov eax, [ecx+8]`, `ecx` dangling) | skips the instruction; a load clears the target register, so the game's own null checks take over |
| `call [bad pointer]` in game code | skips the call, the call "returns" `0` in `EAX`, its arguments are removed |
| A game `call` jumped into non-executable memory (corrupted function pointer) | returns to the caller with `EAX = 0`, but only if the bytes before the return address decode to a `CALL` whose operand really points to the faulting address |
| `push`/`pop`/`ret`/`jmp`/anything that changes `ESP` faults | **not** touched (skipping would corrupt the stack); the game crashes as without the plugin |
| A fault anywhere else (drivers, other mods, Windows) | **not** touched and not logged |
| A game `call` reaches a pure virtual function (`R6025`) anywhere else | returns `0` to the caller instead of closing the game (`RecoverPureCalls`), its arguments are removed |
| The same place faults more than `LoopLimit` times per second | stops recovering there, so the game crashes instead of freezing |

When ChaseGuard does not recover, it passes the exception on: Windows and other crash handlers see the original
crash, and `chaseguard.log` gets a register dump.

**Exit diagnostics.** Every way the game ends is logged with the game call stack: a normal quit, any C runtime error
box (`R6025`, `R6018`, ...), unhandled crashes with the module they happened in (game, driver, another mod), and if the
game closes itself without an error, the path that asked it to quit (menu, `WM_CLOSE` / Alt+F4, `WM_QUIT`) with the
window events right before it.

## Settings (`ChaseGuard.ini`)

| Key | Default | Meaning |
|---|---|---|
| `StabilityFixes` | 1 | mwfixes: memory checks, `StringToLowerCaseKey` and `0x57D105` fixes |
| `PreventPurecall` | 1 | mwfixes: leave the roadblock spawn function on a destroyed interface (`0x43E005`) |
| `TimebugFix` | 0 | mwfixes: reset the global timer when a race timer restarts |
| `FixInterfaceRegistry` | 1 | replace the game's broken interface unregister function |
| `EnableHandler` | 1 | install the exception handler |
| `RecoverFaults` | 1 | skip game instructions that access a broken pointer |
| `RecoverBadCalls` | 1 | recover from calls through / into broken pointers |
| `RecoverPureCalls` | 1 | `R6025 pure virtual function call` from game code returns `0` instead of closing the game |
| `CorrectStack` | 1 | after a recovered call, remove the arguments the callee would have removed |
| `ZeroLoadedRegister` | 1 | a skipped load sets its target register to `0` |
| `LoopLimit` | 500 | recoveries per second at one address before ChaseGuard gives up there |
| `MaxLogKB` | 1024 | the log starts over above this size |
| `SelfTest` | 0 | 10 s after start, provoke four harmless faults in game code and log PASS/FAIL |

## Known limitations

- `speed.exe` v1.3 only.
- `PreventPurecall` leaves the roadblock spawn function early, as mwfixes does: some roadblocks may not appear.
- After a recovered *call*, the caller gets `0` instead of a real result.
- Stack correction (`CorrectStack`) works out the callee's argument size from the calling code: exact for 88.7 % of the
  22,627 direct callee-cleaned calls in `speed.exe`; for the rest the stack can still be off.
- A skipped x87 load (`fld [bad]`) leaves the FPU stack one entry short.
- Recovery keeps the game running, it does not make broken game state correct. If a career save matters to you, keep a
  backup.

## Building

On Linux (or WSL) with LLVM. No Windows SDK, no MSVC and no C runtime are needed:

```sh
sudo apt install clang lld llvm
./build.sh                               # -> build/ChaseGuard.asi
tests/run_tests.sh /path/to/speed.exe    # tests against the real game code
```

The build is reproducible: the same sources produce the same `ChaseGuard.asi` byte for byte. GitHub Actions builds
every push.

| Path | Content |
|---|---|
| `src/chaseguard.c` | entry point, mwfixes fixes, exception handler, diagnostics, log, settings, self-test |
| `src/core.c` | platform-independent decision logic of the exception handler (also compiled into the tests) |
| `tests/test_core.c` | 80 checks on real `speed.exe` code, a decoder cross-check over all 1.8 M instructions of `.text` and an argument-size check over all callee-cleaned calls |
| `tests/test_mwfixes.py` | every original byte of the mwfixes patches checked against `speed.exe`, the patched code decoded and its jump targets checked |
| `original/` | mwfixes by GrimMaple, unchanged (C++, Visual Studio) |
| `third_party/zydis/` | Zydis 4.1 instruction decoder (MIT) |
| `assets/` | banner (`banner.html` is its source, rendered at 1920x1080) |

## Credits

- **mwfixes** by [GrimMaple](https://github.com/GrimMaple/mwfixes): all game fixes in the table above (2018).
- **MWCrashFix** by [x0reaxeax](https://github.com/x0reaxeax/MWCrashFix): ChaseGuard 1.x/2.x were based on it, and its
  experimental build first used an exception handler to recover from these crashes. ChaseGuard 3 contains no code or
  data from MWCrashFix; its exception handler is a separate implementation written for ChaseGuard 2.0.
- [Zydis](https://github.com/zyantific/zydis) by zyantific (MIT License, see `third_party/zydis/LICENSE`).

## License

[GPL-3.0](LICENSE), like mwfixes. This is a modified version of mwfixes (first modified release 2026-11-30): the
fixes were ported from C++ to C, made to verify the game code before writing, and combined with ChaseGuard.
Not affiliated with or endorsed by Electronic Arts. "Need for Speed" is a trademark of Electronic Arts Inc.
