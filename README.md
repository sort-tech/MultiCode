# MoruDesk: OpenCode + in-house LiteLLM gateway install package

**English** | [한국어](README.ko.md)

This package connects [OpenCode](https://opencode.ai) to an in-house LiteLLM gateway and installs commands, skills and image/video tools for everyday users along with it.

For the full build-out (how to apply it by hand, custom app patches included), see [GUIDE.md](GUIDE.md) (Korean).

## Install
**With the app: installing `MoruDesk-Setup-x.y.z.exe` is all it takes.** When the app starts, it puts the instructions, commands, skills and image/video/speech tools (`config\`) into `%USERPROFILE%\.config\opencode` and registers the `media` tool in `opencode.json`. Then save the address and key under Settings → Providers → LiteLLM gateway, and the app reads the chat models and the image, video and speech models from the gateway.
- Files the user changed are never overwritten; only files still exactly as the app put them change with an app update. Files that were there before the app's first run are kept in `.multicode-backup\<date>\` before being replaced.
- On a PC where the app manages the config, the daily update task (`update-config.ps1`) skips the config.

**Address and key in one go (deploy folder):** put `MoruDesk-Setup*.exe`, `install.cmd`, `install-opencode.ps1` and `config.json` in one folder and double-click `install.cmd`. It installs the app from that folder's setup (reinstalls or updates an existing one, and skips it when a newer version is installed), connects with the gateway address and key in `config.json`, and starts the app. It does not ask for a key.
```json
{
  "gateway": "http://192.168.123.104:4100",
  "apiKey": "sk-..."
}
```
- `gateway`, `apiKey`: the gateway and key reachable directly on the office network (`install.cmd`). `connect.cmd` (outside) uses the default tunnel `llm-test.opsora.dev` on port 4100 with the same `apiKey`. Add `"tunnel": { "hostname": "...", "localport": 4100 }` only for a different tunnel.
- Site values (optional): `defaultModel` and `smallModel` name the default and helper models (or part of the name); `compactionBuffer` is how many tokens stay free before the conversation is summarized. When the gateway does not report a model's context length (`max_input_tokens`), the app assumes 200,000 tokens. If the server stops at 64K and the gateway settings cannot be changed, `"compactionBuffer": 150000` makes it summarize at 50,000.
- See `config.example.json` for an example. **A `config.json` with a key is never committed** (`.gitignore`). Anyone who receives the deploy folder can use that key, so issue a key per person or use a key with a usage limit.
- The key is stored in the PC's user environment variable `LITELLM_API_KEY`; `opencode.json` only holds `{env:LITELLM_API_KEY}`.

**CLI without the app:**
1. Download this repository (Code → Download ZIP, or the latest zip in Releases) and unzip it.
2. Double-click `install.cmd` and enter your personal LiteLLM API key when asked.
   - The MoruDesk app setup (.exe) includes Python, so there is nothing else to download.
   - For a CLI-only PC without internet, download `multicode-python-win64.zip` from the `python-runtime` release, put it next to `install.cmd` and run it.

## Testing from outside (tunnel)
Outside the office network, double-click `connect.cmd`. The steps below happen only the first time; after that, a double-click connects and starts the program right away.
1. When the browser opens, enter your registered email, then the one-time code sent to it (valid for 24 hours)
2. The first time, the install continues. It uses `apiKey` from `config.json` if present, otherwise it asks for a key (one you got from the administrator)
3. OpenCode starts

- The minimized `MoruDesk tunnel` window on the taskbar is the connection. Closing it disconnects; run `connect.cmd` again to reconnect.
- The default tunnel is `llm-test.opsora.dev` on local port 4100. For another site, ship `tunnel.hostname` and `tunnel.localport` in `config.json`. (The older packages' `site.txt` is still read.)
- If `cloudflared.exe` is missing, it is downloaded from Cloudflare's official GitHub release into `%LOCALAPPDATA%\MultiCode`.

## Updates
- **PCs with the MoruDesk app:** the app's auto-update also updates the config and Python. The install script does not register the daily task and removes one registered earlier.
- **CLI-only PCs:** the install registers `MultiCode-ConfigUpdate` in Task Scheduler, which refreshes `config\` daily at 09:00 from this repository's **latest release** (the main branch when there is no release). It leaves `opencode.json` and the API key alone.
- For whoever ships: follow [RELEASE.md](RELEASE.md) (Korean): bump `app/VERSION` and push an `app-vX.Y.Z` tag. When the build finishes a GitHub release is created; installed apps auto-update and CLI-only PCs pick it up the next day. Ship config-only changes (`config\`) the same way.
- The same task also updates the portable Python when the `python-runtime` release has a newer version.
- To update right now: `powershell -ExecutionPolicy Bypass -File %USERPROFILE%\.config\opencode\update-config.ps1 -Force`
- To turn off automatic updates: `install.cmd -NoAutoUpdate`

## Reporting problems
- The app's error screen (**Report on GitHub**), Help > **Report a bug** / **Send feedback**, and the link printed when `install.cmd` or `connect.cmd` fails all open this repository's [issue forms](.github/ISSUE_TEMPLATE) (a GitHub account is needed).
- The form opens with the error, step, version and OS filled in. **This repository is public**, so API keys, tokens, server addresses, IPs, emails and user names are masked, but check once more before posting. Logs are never attached automatically.

## What the install does
1. Checks the gateway (default `http://192.168.0.3:4000`) answers
2. Asks for the API key (not shown on screen; a reinstall against the same gateway reuses the saved key, a new address asks again) and registers it as the user environment variables `LITELLM_API_KEY` and `LITELLM_BASE_URL`
3. Installs OpenCode with `npm install -g opencode-ai` when it is missing (needs Node.js; without it, points you to the desktop app)
4. Reads the chat models the key can use and registers them in `%USERPROFILE%\.config\opencode\opencode.json`
   - Hides OpenCode's default free models and shows only the gateway's models
   - Registers the image/video/speech MCP server (`media`, which runs `config\mcp\media-mcp.py` with the portable Python)
   - Backs up the existing file as `opencode.json.bak-<date>`
5. Copies the `config\` folder (instructions, commands, skills, MCP scripts) into the global config folder
6. Installs a portable Python: unzips it into `%LOCALAPPDATA%\MultiCode\python` and adds the `mc-python` command to PATH (no Python on the PC or admin rights needed)
   - Documents: python-docx, python-pptx, openpyxl, python-hwpx, pypdf, pypdfium2, pdfplumber
   - Data: pandas (+pyarrow), duckdb (+an encodings extension that reads CP949 directly), python-calamine, charset-normalizer
   - Statistics: scipy, statsmodels, scikit-learn · Charts: matplotlib, seaborn, plotly, the Korean font Pretendard (OFL)
   - Full list: `runtime\requirements.txt`
   - The bundle is looked for as a zip next to `install.cmd`, then in the GitHub release `python-runtime`
7. Restarts the OpenCode background server and asks one test question

## Built-in features
| Kind | Name | What it does |
|---|---|---|
| Command | `/hwp` | Writes Hangul documents and reports (.hwpx) |
| Command | `/summarize` | Summarizes a file (Hangul included) or pasted text |
| Command | `/polish` | Polishes wording in an official tone, drafts replies |
| Command | `/compare` | Compares two documents and lists what changed, old against new |
| Command | `/translate` | Korean ↔ English translation |
| Command | `/email` | Drafts a work email |
| Command | `/minutes` | Meeting notes → minutes as a Word file |
| Command | `/ppt` `/word` `/excel` | Slides, documents and spreadsheets |
| Command | `/image` `/video` `/voice` | Image, video and speech generation (the gateway's image, video and speech models) |
| Command | `/review` | Reviews code changes |
| Skill | office-pptx, office-docx, office-xlsx, office-hwp, pdf | How to create and read document files (Hangul .hwp/.hwpx included) |
| Skill | data-analysis | Large CSV/Excel aggregation, statistics, forecasting, charts and dashboards (pandas / duckdb, shared helpers in `mc_data.py`) |
| MCP | media | The gateway's image, video and speech tools (`generate_image`, `generate_video`, `video_status`, `generate_speech`) and picture reading (`read_image`: reads scanned PDFs and complex tables with the gateway's vision model) |
| Instructions | AGENTS.md | Answers in Korean, saves output under `generated\`, saves "remember this" notes to memory.md |

## Options
```
install.cmd -ApiKey sk-xxxx                 # use this key without asking
install.cmd -GatewayUrl http://10.0.0.5:4000
install.cmd -DefaultModel gemma              # default model: the one whose name contains this (default gpt-oss)
install.cmd -ModelPrefix sy                  # prefix to pick when a model exists as both gb- and sy- (default gb)
install.cmd -SkipInstall -SkipTest -SkipPython
install.cmd -PythonZip D:\multicode-python-win64.zip
```
Don't write keys into scripts or this folder. Each person should use their own key.

## Adding features
| What | Where |
|---|---|
| Shared instructions | `config\AGENTS.md` |
| Slash command | `config\commands\<name>.md` (`$ARGUMENTS` in the body receives the input) |
| Skill | `config\skills\<name>\SKILL.md` |
| Dedicated agent | `config\agents\<name>.md` |
| MCP server | add it to the script's `mcp` section |
| Per-project settings | `opencode.json` and `AGENTS.md` at each project's root |

## License
MoruDesk is released under the [Apache License 2.0](LICENSE).

The desktop app is built from [OpenCode](https://github.com/anomalyco/opencode), © Anomaly Innovations, Inc., under the MIT License. The patches in `app/patches` change that source. OpenCode's MIT license is reproduced in [NOTICE](NOTICE), and its copyright line and third-party notices stay in the app (Settings → About).
