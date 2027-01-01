# MaaDNA, for agents

Automation for 二重螺旋 (Duet Night Abyss) on MaaFramework. Players run it in MXU; every string they see is Chinese.

## Guardrails

- **Spending goes through five nodes.** `LetterPay` spends 委托密函线索 inside limits the player set, `ForgePay` crafts a weapon, `BatchPay` the shared materials it lacks, `RecallPay` unlocks a character and `SourcePay` a 溯源 level up to the sixth. Each is disabled until the player picks the option that spends, and clicks only when a title, a button and the agent's own check agree. `ClaimRenownSubmit` hands in the items 惠赠 asks for when 声名 is ticked in 领取奖励, which is the default. Everything else reads, claims free rewards or plays. 月石, 月石晶胚, 加速铸造 and real money are the player's alone. `tools/check.py` holds this line in `PAYS`; keep it passing rather than loosening it.
- **Space buys.** In the shop, Space is bound to 购买. Use clicks and Esc there.
- **Anti-cheat stops everything.** `[JumpBack]PopupAntiCheat` comes first in every `next` that leads to native input. The latch it sets is lifted by the player only.
- **The account stays private.** Frames, UID, player names and chat live in the runtime folders (`config/ inventory/ traces/ recordings/ debug/`), which git ignores. `.github/check_repo.py` checks the rest.

## Who owns what

| Layer | Owns |
|---|---|
| `assets/resource/base/pipeline/` | screens, clicks, waits, retries. A new destination is a `SceneAnyEnter…` node in `Interface/` |
| `assets/tasks/` | tasks and options. Options reach nodes through `pipeline_override`: `enabled`, `max_hit`, `attach` |
| `agent/custom/` | what a pipeline cannot express: reading numbers, choosing the next item, playing a mission |
| `src/` | game logic with no framework in it, testable with a list of texts. Only `src/device/maa.py` imports `maa` |
| `src/remote/`, `agent/remote.py` | controlling MaaDNA on another computer over SSH. The player picks and adds computers in the menu at the top right of the window; that UI is `Frame.tsx` and `RemoteDialog.tsx` in `tools/mxu/ui/` and talks to `client.py` over stdin. `host.py` runs on the gaming computer, the rest on the player's own. The window shows MXU's web page from there, so new features need nothing here. `package.py` installs and updates MaaDNA there, always the player's own version |
| `tools/mxu/ui/` | the interface: sidebar, workflows, inventory, settings. The build copies it to `src/maadna` in MXU. A workflow is one MXU instance, a step one of its tasks. The cards, the add panel and the settings all read `assets/tasks/`: the first paragraph of a `description` is the one-line text, and option labels appear on the card as they are. `jobs.ts` only names what a task consumes and other traits |
| `tools/mxu/new/` | our own files that MXU does not have, under MXU's paths: the step runner (`run_plan.rs`, `steps.rs`), run requests, the remote link, the access code other devices on the network need (`web_access.rs`) and their tests |
| `tools/mxu/*.patch` | our changes to MXU's own files, which connect it to that interface. `prepare.py` puts patches, new files and interface into an MXU checkout. Only the main window on the gaming computer starts and stops runs. A web page, a schedule or a second launch asks it, so a run survives a dropped connection |
| `docs/game-knowledge.md` | what the game does and where things are. Read it before touching a screen; add what you learn |
| `docs/install.md`, `docs/usage.md`, `docs/remote.md`, `docs/agents.md`, `docs/development.md` | what players and contributors read. The README stays one short page. Update the matching one with any change they would notice |

`src/inventory/catalog.json` lists every item of the game with its icon, and corrects names the OCR misread. After a game update, run `python tools/catalog.py <commit> <game version>` with a newer DNA Builder commit. The icons themselves stay out of git; `tools/icons.py` downloads them.

An option the agent reads gets an entry in `NUMBERS` or `WORDS` in `agent/custom/settings.py`.

## Steps are a graph

A run is a graph of steps, drawn as a list. `needs` on a step names the steps it waits for and, with `on`, the results it requires; without `needs` it follows the step above however that ended. The player edits conditions in the step's panel (`Needs.tsx`), which offers only the steps above: a step below already waits for this one. `run_plan.rs` picks the next step, `steps.rs` posts it to MaaFramework one at a time.

- Every step ends with one result: `done`, `failed`, `skipped`, `aborted`, `blocked`, `stopped`, or one the job reports with `result()` in `agent/custom/message.py`. Declare those in `results` in `jobs.ts`; `tools/check.py` compares both sides.
- A job that spends is not `abortable`. A job that can be aborted inside a mission has `leaves`, and `AbortCleanup` then returns to the world before the next step. `tools/check.py` compares both with what the pipeline reaches. A job whose levels read as 大世界 also has `strands`: the cleanup then runs after a failure too, if another game step follows.
- Report `progress()` from outer to inner, such as 局 then 轮, with `None` for an unknown total. Estimates come from past runs with the same settings.
- The agent sends the end-of-run notice. When it cannot, because a scheduled or `--autostart` run did not start or the agent died, the window sends one through `agent/notice.py`.
- After an abort, post the next task when our own stop marker ends. Any other stop ends the whole run.

## Turning something you did by hand into a job

1. **Explore** through the MCP server (`agent/mcp.py`, while the 智能体操作 task runs). It records every action with the screens before and after, and refuses clicks near spending buttons. Done when every state on the route has been seen, including the empty, full and failed ones, and each is written in `docs/game-knowledge.md` as seen or guessed.
2. **Read** each screen with a pure function in `src/` that takes the recognised texts. A number that was not read is `None`, never 0. Done when its tests hold the texts the game really produced.
3. **Route** it as pipeline nodes at 1280×720. Python answers "which one next" or "is this right"; the node clicks. For "which one next", give a `Desk` in `agent/custom/collect.py` the reader and the job class, and register `ScanStep(desk)`; it handles unread frames, errors, progress and the anti-cheat latch.
4. **Bound** it. `timeout` starts again on every hit, so a loop ends by `max_hit` or by noticing that nothing changed. Done when a dead click, a dead scroll and a missing screen each end in a message that says what happened.
5. **Rehearse** offline: run the pipeline on the real framework with a `CustomController` (`tests/test_inventory_pipeline.py`), then live with the costly node disabled.
6. **Run it live** on the smallest real case, and check the result by reading the game again.

## MaaFramework traps

- `controller.post_scroll` scrolls at the window's top left corner. The `Scroll` action takes a target.
- `StopTask` reports success. Use the custom `Fail` when something went wrong.
- `pre_delay` and `post_delay` are 200 ms each unless set.
- MXU passes an emptied input as an empty string, and an `int` input like `05` drops the whole option group. Send `string` and check it in the agent.

## Checks

```bash
python tools/check.py
python .github/check_repo.py
uvx ruff check . && uvx ruff format --check .
uv run python -m unittest tests.test_inventory
```

Tests run one file per process, as in `.github/workflows/tests.yml`. A change under `tools/mxu/` is tested in a patched MXU checkout by `.github/workflows/window.yml`; `tools/mxu/README.md` has the commands.

## Releases

Set the same version in `assets/interface.json` and `pyproject.toml`, run `uv lock`, commit all three, then push the tag `v<version>`. Connecting to a computer without MaaDNA downloads the Windows package and its `.json` from the release with its own version, so publish both files. The window offers the newest release on GitHub that is neither a draft nor a prerelease, and installs the package named `MaaDNA-win-x86_64-<tag>.zip` (`update.ts`). `.github/workflows/build.yml` builds MXU with our patches and packages MaaDNA for Windows and Mac, and leaves a draft release for the owner to publish.

The package leaves out `config/`: MXU's updater replaces every top-level folder the package contains, so shipping it would erase the player's settings. Defaults go in `tools/mxu/defaults.patch`.
