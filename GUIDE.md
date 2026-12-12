# MoruDesk 구축 가이드

공식 OpenCode(데스크톱 2.4.6 / CLI v2.4.6, Windows)에 사내 LiteLLM 게이트웨이를 붙이고, 일반 사용자용 기능을 얹은 과정을 처음부터 그대로 따라 할 수 있게 정리한 문서입니다.

- 1~8장: **설정만으로** 하는 작업. 공식 앱을 그대로 쓰며, 이 저장소의 `install.cmd` 가 전부 자동으로 해 줍니다.
- 9장: **앱 자체를 고치는** 작업(입력창 버튼, 설정 화면, 업데이트 주소). 소스 패치 + 빌드가 필요합니다.

> 이 문서와 저장소에는 API 키·비밀번호를 넣지 않습니다. 키는 사람마다 발급받아 각자 PC의 환경변수에만 둡니다.

---

## 0. 전제

| 항목 | 값 |
|---|---|
| 게이트웨이 | LiteLLM 프록시 `http://192.168.0.3:4000` (OpenAI 호환 주소는 `/v1`) |
| 채팅 모델 | `sy-gpt-oss` (기본), `sy-gemma` (보조) |
| 생성 모델 | `sy-image` (이미지), `sy-video` (영상) |
| OpenCode 설정 폴더 | `%USERPROFILE%\.config\opencode` |
| OpenCode 데이터 폴더 | `%USERPROFILE%\.local\share\opencode` (로그: `log\opencode.log`) |
| 데스크톱 앱 | `%LOCALAPPDATA%\Programs\MoruDesk\MoruDesk.exe`, 앱 데이터 `%APPDATA%\ai.morudesk.desktop` (MultiCode 1.0.x 는 `Programs\ai.opencode.desktop`, 1.0.5 설치 때 옮겨짐) |
| 데스크톱 앱 CLI | `%LOCALAPPDATA%\Programs\MoruDesk\resources\opencode-cli.exe` (PATH 에 없음) |

이후 예시에서 `opencode` 는 위 CLI 경로를 뜻합니다. npm 으로 설치했다면(`npm install -g opencode-ai`) 그냥 `opencode` 입니다.

게이트웨이 동작 확인:

```powershell
Invoke-WebRequest -UseBasicParsing http://192.168.0.3:4000/health/liveliness   # "I'm alive!"
Invoke-RestMethod -Headers @{Authorization="Bearer $env:LITELLM_API_KEY"} http://192.168.0.3:4000/v1/models
```

`/v1/models` 는 키가 없으면 401 입니다.

---

## 1. API 키를 환경변수로 등록

키는 설정 파일에 적지 않고 **사용자 환경변수**에 둡니다.

```powershell
[Environment]::SetEnvironmentVariable('LITELLM_API_KEY', 'sk-...본인키...', 'User')
[Environment]::SetEnvironmentVariable('LITELLM_BASE_URL', 'http://192.168.0.3:4000', 'User')
```

- `LITELLM_BASE_URL` 은 이미지/영상 도구(6장)가 씁니다.
- 참고: OpenCode v2.4.6 은 `~/.local/share/opencode/auth.json` 을 읽지 않으며, `opencode auth login litellm --answer key=...` 같은 방식도 통하지 않았습니다. 환경변수 방식을 쓰세요.

---

## 2. LiteLLM 공급자 등록 (`opencode.json`)

`%USERPROFILE%\.config\opencode\opencode.json` (기존 파일이 있으면 먼저 백업):

```json
{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "litellm": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "",
      "options": {
        "baseURL": "http://192.168.0.3:4000/v1",
        "apiKey": "{env:LITELLM_API_KEY}"
      },
      "models": {
        "sy-gpt-oss": { "name": "sy-gpt-oss", "tool_call": true },
        "sy-gemma":   { "name": "sy-gemma",   "tool_call": true }
      }
    }
  },
  "enabled_providers": ["litellm"],
  "model": "litellm/sy-gpt-oss",
  "small_model": "litellm/sy-gemma"
}
```

| 설정 | 의미 |
|---|---|
| `apiKey: "{env:LITELLM_API_KEY}"` | 키를 환경변수에서 읽음 |
| `models` | 채팅 모델만 넣음. `sy-image`, `sy-video` 는 채팅 모델이 아니라서 넣지 않음 |
| `enabled_providers: ["litellm"]` | OpenCode 기본 Free/Zen 모델을 숨기고 게이트웨이 모델만 표시 |
| `name: ""` (공급자), 모델 `name` = 모델 ID | 아래 표시줄에 "LiteLLM (192…) / sy-gpt-oss (gpt-oss)" 대신 모델명만 표시 |
| `small_model` | 대화 제목 짓기 등 보조 작업용 |

v2 는 위의 v1 형식을 자동 변환해 읽습니다(`providers`, `policies` 등). 변환 결과 확인:

```powershell
opencode debug config     # policies 에 provider.use deny * / allow litellm 이 보이면 정상
opencode models --standalone   # litellm/sy-gemma, litellm/sy-gpt-oss 만 나오면 정상
```

v2 원래 형식으로 직접 쓰고 싶다면 `providers` + `policies: [{action:"provider.use",resource:"*",effect:"deny"},{action:"provider.use",resource:"litellm",effect:"allow"}]` 입니다.

---

## 3. 백그라운드 서버 재시작 (중요)

데스크톱 앱은 뒤에서 `opencode-cli` 백그라운드 서버를 띄우고, **앱을 닫아도 이 서버는 계속 살아 있습니다.** 그래서 환경변수를 바꾼 뒤 앱만 재시작하면 서버는 예전 환경 그대로라 `Authentication Error, No api key passed in.` 이 납니다.

환경변수가 들어간 셸에서 서버를 재시작하세요:

```powershell
$env:LITELLM_API_KEY  = [Environment]::GetEnvironmentVariable('LITELLM_API_KEY','User')
$env:LITELLM_BASE_URL = [Environment]::GetEnvironmentVariable('LITELLM_BASE_URL','User')
opencode service restart
opencode service status
```

확인:

```powershell
cd $env:TEMP
opencode run -m litellm/sy-gpt-oss "숫자만 답해: 1+1"            # 백그라운드 서버 경유
opencode run --standalone -m litellm/sy-gpt-oss "숫자만 답해: 1+1"  # 별도 서버로 (설정만 확인할 때)
```

PC 를 재부팅하면 새 환경변수로 시작하므로 이후에는 신경 쓸 필요 없습니다.

---

## 4. 공통 지침 `AGENTS.md`

`%USERPROFILE%\.config\opencode\AGENTS.md` 는 모든 대화에 들어가는 지침입니다. 이 저장소의 [`config/AGENTS.md`](config/AGENTS.md) 내용:

- 한국어로 쉽고 짧게, 애매하면 가장 그럴듯한 해석으로 진행
- 삭제·덮어쓰기·설치 전에 확인
- 결과물은 작업 폴더의 `generated\` 에 저장, 원본은 고치지 않음
- 워드/엑셀/파워포인트/PDF 는 해당 스킬 사용, 이미지/영상은 media MCP 도구 사용
- "기억해" 라고 한 내용은 `~/.config/opencode/memory.md` 에 저장하고 다음 대화에서 읽음

프로젝트별 지침은 그 프로젝트 루트에 `AGENTS.md` 를 두면 전역 지침 위에 더해집니다.

---

## 5. 슬래시 명령 (`commands\`)

v2 는 `%USERPROFILE%\.config\opencode\commands\이름.md` 를 `/이름` 명령으로 읽습니다(예전 `command\` 도 읽지만 `commands\` 권장). 본문의 `$ARGUMENTS` 에 입력값이 들어갑니다.

```markdown
---
description: 업무 이메일 초안 작성
---

아래 내용으로 업무 이메일 초안을 써줘. ... 메일을 실제로 보내지는 마.

내용: $ARGUMENTS
```

기본 묶음 ([`config/commands/`](config/commands)):

| 명령 | 하는 일 |
|---|---|
| `/hwp` | 한글 공문·보고서(.hwpx) 작성 |
| `/summarize` | 파일(한글 포함)·붙여넣은 글 요약 |
| `/polish` | 공문체 교정·문장 다듬기·회신 초안 |
| `/compare` | 두 문서 비교·신구대조표 |
| `/translate` | 한↔영 번역 |
| `/email` | 업무 메일 초안 |
| `/minutes` | 회의 메모 → 회의록 워드 |
| `/ppt` `/word` `/excel` | 문서 작업 (스킬 사용) |
| `/image` `/video` | 이미지·영상 생성 (6장) |
| `/review` | git 변경사항 코드 리뷰 |

---

## 6. 이미지/영상 생성 (`/image`, `/video`)

### 6-1. 게이트웨이 API

| 용도 | 호출 |
|---|---|
| 이미지 | `POST /v1/images/generations` `{"model":"sy-image","prompt":"...","n":1}` → `data[0].b64_json` 또는 `url` |
| 영상 시작 | `POST /v1/videos` `{"model":"sy-video","prompt":"...","seconds":"4"}` → `id`, `status: queued` |
| 영상 상태 | `GET /v1/videos/{id}` → `status` (queued / in_progress / completed / failed) |
| 영상 받기 | `GET /v1/videos/{id}/content` → MP4 |

주의 (2026-12-09 확인):
- `sy-image` 는 한 장에 3분 이상 걸리고, 게이트웨이 설정이 `max_parallel_requests=1` 이라 동시에 두 번 부르면 429 가 납니다. 도구는 429 일 때 20초 간격으로 다시 시도합니다.
- `sy-video` 는 작업이 접수되지만 20분 넘게 `queued` 에서 움직이지 않았습니다. 게이트웨이 뒤 영상 서버 상태를 확인해야 합니다.

### 6-2. 왜 MCP 서버인가

> 지금은 **`config/mcp/media-mcp.py`**(파이썬 표준 라이브러리만 사용, 음성 `generate_speech` 포함)를 휴대용 파이썬으로 실행합니다. 앱은 켜질 때, `install.cmd` 는 설치할 때 이것으로 등록합니다. 아래 PowerShell 판(`media-mcp.ps1`, 이미지·영상만)은 예전 설치와의 호환을 위해 남겨 둔 것입니다.

v1 방식의 `tool\*.ts` 커스텀 도구는 v2.4.6 에서 로드되지 않았습니다. 그래서 버전 영향을 덜 받는 **MCP 서버**로 만들었고, PC 에 추가 설치가 필요 없도록 **PowerShell** 로 작성했습니다: [`config/mcp/media-mcp.ps1`](config/mcp/media-mcp.ps1)

도구 3개:

| 도구 | 하는 일 |
|---|---|
| `generate_image(prompt, size?, output_dir?)` | 이미지 생성 → `output_dir\generated\image-날짜.png` |
| `generate_video(prompt, seconds?, size?, wait_minutes?, output_dir?)` | 영상 생성, 최대 `wait_minutes`(기본 10분) 기다려 MP4 저장. 시간 초과면 작업 ID 반환 |
| `video_status(id, output_dir?)` | 작업 ID 로 상태 확인, 완료면 MP4 저장 |

`output_dir` 를 안 주면 `문서\OpenCode\generated` 에 저장합니다.

### 6-3. 등록

1. 스크립트를 `%USERPROFILE%\.config\opencode\mcp\media-mcp.ps1` 에 복사합니다. **UTF-8(BOM 포함)** 으로 저장해야 Windows PowerShell 5.1 에서 한글이 깨지지 않습니다.
2. `opencode.json` 에 추가:

```json
"mcp": {
  "media": {
    "type": "local",
    "command": ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", "C:\\Users\\<사용자>\\.config\\opencode\\mcp\\media-mcp.ps1"],
    "enabled": true
  }
}
```

3. 3장처럼 백그라운드 서버 재시작.
4. 확인: `opencode mcp list` 는 v2.4.6 에서 정상 동작 중에도 "No MCP servers configured" 라고 나옵니다. 대신 로그에서 확인하세요.

```powershell
Select-String -Path "$env:USERPROFILE\.local\share\opencode\log\opencode.log" -Pattern 'mcp connected server=media' | Select -Last 1
# ... message="mcp connected" server=media tools=3 ...
```

단독 점검(OpenCode 없이):

```powershell
'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}',
'{"jsonrpc":"2.0","id":2,"method":"tools/list"}' -join "`n" |
  powershell -NoProfile -ExecutionPolicy Bypass -File .\config\mcp\media-mcp.ps1
```

### 6-4. 명령

[`config/commands/image.md`](config/commands/image.md), [`video.md`](config/commands/video.md) 는 "media MCP 의 generate_image 도구로, 프롬프트는 영어로 다듬고, output_dir 는 작업 폴더 절대 경로로" 하라고 모델에게 지시합니다. 사용: `/image 책상 위의 주황색 고양이 일러스트`

> 참고: `sy-gpt-oss`(Ollama) 는 도구 호출 형식이 가끔 깨져 `error parsing tool call` 이 로그에 남습니다. 도구를 많이 쓰는 작업은 결과가 들쭉날쭉할 수 있습니다.

---

## 7. 문서·데이터 스킬 (`skills\`)과 휴대용 파이썬

v2 는 `%USERPROFILE%\.config\opencode\skills\<이름>\SKILL.md` 를 스킬로 읽습니다(Claude Code 스킬과 같은 형식: frontmatter 의 `name`, `description` + 본문).

| 스킬 | 사용 라이브러리 |
|---|---|
| `office-pptx` | python-pptx |
| `office-docx` | python-docx |
| `office-xlsx` | openpyxl, pandas |
| `office-hwp` | python-hwpx (한글 없이 .hwpx 만들기·고치기, .hwp 읽기·변환). 한글이 설치된 윈도우 PC 에서는 pywin32 로 한글을 직접 조종 (PDF 저장 등) |
| `pdf` | pypdf |
| `data-analysis` | pandas, duckdb, matplotlib (큰 CSV: 구조만 보고 → 코드로 처리 → 결과만 읽기) |

스킬은 "파이썬 스크립트를 `generated\` 에 쓰고 `mc-python` 으로 실행" 하는 방법을 알려 줍니다. 사용자 PC 에 파이썬이 없어도 되도록 **휴대용 파이썬**을 함께 설치합니다.

파이썬을 받는 방법은 두 가지이고, 릴리즈에 둘 다 올라갑니다.

| 방법 | 대상 | 동작 |
|---|---|---|
| **앱 setup(.exe)** (권장) | MoruDesk 데스크톱 앱 사용자 | setup 안에 파이썬이 들어 있음(`resources\python`). 앱이 켜질 때 `mc-python` 을 만들고 PATH 에 넣음 (패치 0004) |
| **`multicode-python-win64.zip`** | 앱 없이 OpenCode CLI 만 쓰는 PC, 라이브러리만 빨리 바꿀 때 | `install.cmd`(→ `install-python.ps1`)가 `%LOCALAPPDATA%\MultiCode\python` 에 풂. 앱에 파이썬이 있으면 건너뜀 |

### 7-1. 휴대용 파이썬 구성

```
%LOCALAPPDATA%\MultiCode\python\      공식 embeddable 파이썬 3.12 + 라이브러리 (Lib\site-packages)
  multicode-runtime.txt               버전 (파이썬 버전 + 라이브러리 목록 해시)
%LOCALAPPDATA%\MultiCode\bin\         사용자 PATH 에 추가됨
  mc-python.cmd                       cmd/PowerShell 용 (UTF-8 출력, matplotlib Agg 설정 후 python.exe 실행.
                                      경로는 %LOCALAPPDATA% 로 적음: cmd 가 배치 파일을 CP949 로 읽어 한글 사용자 폴더가 깨지지 않게)
  mc-python                           Git Bash 용
```

- 라이브러리 목록: `runtime\requirements.txt` (pandas, duckdb, openpyxl, xlsxwriter, xlrd, python-docx, python-pptx, pypdf, python-hwpx, pywin32, matplotlib, pip)
- 관리자 권한·인터넷 없이 압축만 풀어 설치합니다. PC 에 이미 있는 Python 과 부딪히지 않습니다.
- 라이브러리를 더 넣어야 하면: `mc-python -m pip install 이름` (휴대용 폴더에 설치됨). 모든 PC 에 넣으려면 `runtime\requirements.txt` 에 추가합니다.

### 7-2. 묶음 만들기와 배포

- `runtime\build-python.sh` 가 python.org 의 embeddable zip 과 윈도우용 wheel 을 받아 `multicode-python-win64.zip`(약 80MB)을 만듭니다. 어느 OS 에서나 돌아갑니다.
- GitHub Actions `build-python` 이 Windows 에서 묶음을 만들고, `install-python.ps1` 로 실제 설치한 뒤 한글 CSV 집계·엑셀·그래프를 돌려 확인합니다.
- 앱 빌드(`build-app`)도 같은 스크립트로 묶음을 만들어 앱에 넣고, `app-v*` 릴리즈에 zip 을 함께 올립니다.
- `runtime\` 가 main 에 반영되면 같은 워크플로가 GitHub 릴리즈 **`python-runtime`**(사전 릴리즈, 매번 덮어씀)에 `multicode-python-win64.zip` 과 `.version` 파일을 올립니다. 사전 릴리즈라서 `update-config.ps1` 이 보는 "최신 릴리즈" 에는 잡히지 않습니다.

### 7-3. 설치 (`install-python.ps1`)

묶음을 찾는 순서:
1. `-Zip` 인자, 또는 `install.cmd` 옆의 `multicode-python-win64.zip` (인터넷이 안 되는 PC)
2. GitHub 릴리즈 `python-runtime` 에서 내려받기 (`.version` 이 설치된 버전과 같으면 받지 않음)
3. 둘 다 안 되고 PC 에 Python 이 있으면 그 Python 에 pip 로 라이브러리 설치 (예전 방식)

새 폴더에 푼 뒤 바꿔치기하므로, 파이썬이 실행 중이면 실패하고 기존 것은 그대로 남습니다. `update-config.ps1` 도 매일 `install-python.ps1 -UpdateOnly` 를 불러, 이미 설치된 PC 만 새 버전으로 갱신합니다.

PATH 는 새로 실행한 프로그램부터 적용됩니다. 설치 때 OpenCode 가 켜져 있었다면 완전히 종료 후 다시 실행해야 `mc-python` 이 잡힙니다.

---

## 8. 설치 패키지와 자동 업데이트

1~7장을 한 번에 하는 것이 이 저장소의 설치 패키지입니다.

```
install.cmd               더블클릭 실행 (install-opencode.ps1 -InstallApp -Launch: 옆에 setup 이 있으면 그 버전으로 앱 설치·업데이트, 끝나면 앱 실행)
config.example.json       config.json 예시 (gateway, apiKey. 다른 터널을 쓸 때만 tunnel). 실제 config.json 은 키가 있어 저장소에 올리지 않음
install-opencode.ps1      설치 본체
install-python.ps1        휴대용 파이썬 설치·업데이트 (7장)
update-config.ps1         config\ 자동 업데이트
runtime\                  휴대용 파이썬 묶음 만들기 (build-python.sh, requirements.txt)
config\                   AGENTS.md, commands\, skills\, mcp\  → 설정 폴더로 복사됨
```

`install-opencode.ps1` 순서:

1. 게이트웨이 `/health/liveliness` 확인
2. 키: `-ApiKey` → 같은 폴더 `config.json` 의 `apiKey`(주소는 `gateway`) → 입력(화면에 안 보임. 저장된 `LITELLM_BASE_URL` 이 이번 `-GatewayUrl` 과 같을 때만 저장된 키를 재사용, 다르면 새로 물음) → `/v1/models` 로 검증 → `/v1/model/info` 의 `mode` 로 이미지/영상 모델 제외 → 환경변수 `LITELLM_API_KEY`, `LITELLM_BASE_URL` 등록
3. OpenCode 찾기(PATH, 데스크톱 앱 CLI, npm). 없으면 `npm install -g opencode-ai`, npm 도 없으면 데스크톱 앱 설치 안내
4. `opencode.json` 백업(`.bak-날짜`) 후 `provider.litellm`, `mcp.media`, `enabled_providers`, `model`, `small_model` 만 갱신 (다른 설정은 유지)
5. `config\` 내용을 설정 폴더로 복사
6. `update-config.ps1` 복사 + 작업 스케줄러 `MultiCode-ConfigUpdate` (매일 09:00) 등록 — 앱 없이 CLI 만 쓰는 PC 만. 앱이 설치돼 있으면 등록하지 않고 예전 작업은 지움(앱 업데이트가 config·파이썬을 바꿈)
7. 휴대용 파이썬 설치 (`install-python.ps1`, 7장) — 앱이 설치돼 있으면 앱의 파이썬을 쓰므로 건너뜀
8. `opencode service restart` 후 테스트 질문

기본 모델: 게이트웨이 채팅 모델 중 이름이 `-DefaultModel`(기본 `gpt-oss`)과 같거나 그 글자가 들어간 첫 모델(`sy-gpt-oss`, `gb-gpt-oss-120b` 등, 앞뒤 이름이 바뀌어도 됨), 없으면 목록의 첫 모델. 같은 모델이 여러 앞글자로 있으면(`gb-gpt-oss`, `sy-gpt-oss`) `-ModelPrefix`(기본 `gb`, 일반용)의 것을 고름. 보조 모델은 `-SmallModel`(기본 `gemma`)로 같은 방식. 둘 다 `config.json` 의 `defaultModel`, `smallModel` 로도 정할 수 있음 (인자가 먼저). `compactionBuffer` 를 넣으면 `opencode.json` 의 `compaction.buffer` 로 적음.

옵션: `-ApiKey`, `-GatewayUrl`, `-DefaultModel`, `-SmallModel`, `-ModelPrefix`, `-ProviderName`, `-SkipInstall`, `-SkipTest`, `-SkipPython`, `-PythonZip`, `-NoAutoUpdate`

자동 업데이트(`update-config.ps1`, 앱 없이 CLI 만 쓰는 PC):
- GitHub `sort-tech/MoruDesk` 의 최신 릴리즈(없으면 main) zip 을 받아 `config\` 만 설정 폴더에 덮어씁니다. `opencode.json` 과 키는 건드리지 않습니다.
- 받은 버전은 `.config\opencode\.multicode-version` 에 기록, 같으면 건너뜀.
- 끝에 휴대용 파이썬도 새 버전이 있으면 갱신합니다(설치돼 있는 PC 만).
- 배포: `config\` 수정 → main 반영 → `app/VERSION` 올리고 `app-vX.Y.Z` 태그 푸시 → 각 PC 다음 날 09:00 반영. 설정만 담은 릴리즈(`v1.1.0` 등)는 만들지 않습니다 (Latest 가 되어 설치된 앱의 자동 업데이트가 멈춤). 자세한 순서는 [RELEASE.md](RELEASE.md).
- 비공개 저장소로 바꾸면 PC 마다 `MULTICODE_GITHUB_TOKEN` 환경변수(읽기 전용 토큰)가 필요합니다.

PowerShell 스크립트 작성 시 주의: Windows PowerShell 5.1 은 BOM 없는 UTF-8 을 ANSI 로 읽으므로 한글이 들어간 `.ps1` 은 **UTF-8 BOM** 으로 저장합니다. `opencode.json` 은 BOM 없이 저장합니다.

### 외부 테스트용 터널 접속 (`connect.cmd`)

사내망 밖의 테스트 유저는 Cloudflare Tunnel + Access(이메일 1회용 번호)로 게이트웨이에 붙습니다. 테스트 유저 PC 에서는 게이트웨이가 항상 `http://127.0.0.1:<localport>` 로 보이므로, 도메인이 바뀌어도 설치 설정은 같습니다.

관리자 쪽 (Cloudflare 대시보드, 사이트마다 한 번):

1. Zero Trust → Access controls → Applications: Self-hosted 앱 생성. 대상 `llm-test.opsora.dev`, 정책 Include → Emails 에 테스트 유저 이메일, 세션 24시간. **경로보다 앱을 먼저** 만들어 보호 없이 열리는 틈을 없앱니다.
2. Networking → Tunnels → `gb10` → Routes → Published application: `llm-test.opsora.dev` → `tcp://host.docker.internal:4100`. (GB10 의 cloudflared 는 Docker 안에서 돌므로 `localhost` 가 아니라 `host.docker.internal`. GB10 의 LiteLLM 4100 은 `0.0.0.0` 으로 열려 있어야 합니다.)
3. 테스트 유저마다 LiteLLM 키 발급(모델 제한, 만료, rpm 제한) 후 따로 전달. 1회용 번호는 터널 출입만 막고, 키는 그대로 필요합니다.

테스트 유저 쪽: `connect.cmd` 더블클릭. 순서는 다음과 같습니다.

1. 터널 주소: 기본 `llm-test.opsora.dev`·포트 4100. `config.json` 의 `tunnel.hostname`·`tunnel.localport`(없으면 예전 `site.txt`)나 `-Hostname`, `-LocalPort` 인자로 바꿀 수 있음
2. `cloudflared.exe` 찾기 (스크립트 옆 → `%LOCALAPPDATA%\MultiCode` → PATH), 없으면 공식 릴리즈에서 받기
3. `cloudflared access login https://<hostname>` → 브라우저에서 이메일·1회용 번호 입력
4. `cloudflared access tcp --hostname <hostname> --url 127.0.0.1:<localport>` 를 최소화 창(`MoruDesk tunnel`)으로 실행
5. `/health/liveliness` 응답 확인
6. 저장된 `LITELLM_BASE_URL` 이 이 주소가 아니면 `install-opencode.ps1 -GatewayUrl http://127.0.0.1:<localport>` 실행 (`config.json` 의 `apiKey`, 없으면 키 입력)
7. OpenCode 데스크톱 앱 실행

옵션: `-NoInstall`, `-NoLaunch`

---

## 9. 커스텀 앱 (소스 패치)

설정만으로 안 되는 세 가지는 공식 앱 소스에 패치를 얹어 빌드합니다. 패치와 빌드 워크플로는 이 저장소의 `app/` 폴더에 있습니다(자세한 내용은 `app/README.md`).

| 패치 | 내용 |
|---|---|
| `0001`·`0054` 이미지 버튼 | 입력창 아래 **이미지 만들기** 버튼. 누르면 입력창에 `/image ` 를 넣고 커서를 둠. 영상은 `/video` 를 직접 입력. 해당 명령이 없는 PC 에서는 숨김 |
| `0002` 게이트웨이 설정 | 설정 → 프로바이더 맨 위에 **LiteLLM 게이트웨이** 주소/API 키. 주소는 전역 `opencode.json` 의 litellm 공급자에, 키는 OpenCode 자격 증명 저장소에 저장 |
| `0003` 업데이트 주소 | 설치된 앱의 자동 업데이트를 opencode.ai 대신 MoruDesk GitHub 릴리즈에서 받음 |

좌측 세션 히스토리 사이드바는 공식 앱에 이미 있어 패치하지 않았습니다: `Ctrl+Shift+B` 또는 보기 → 사이드바 표시/숨기기.

### 적용과 빌드

- 기준 버전은 `app/UPSTREAM` 에 적힌 공식 태그(현재 2.4.6)입니다. 소스 전체를 복사하지 않고 그 버전 위에 `app/patches/*.patch` 를 순서대로 적용합니다.

```bash
git clone https://github.com/anomalyco/opencode.git && cd opencode
git checkout <UPSTREAM 에 적힌 태그>
git am ../MoruDesk/app/patches/*.patch
```

- 빌드는 GitHub Actions `build-app` 이 합니다. `app/` 을 고친 PR 을 올리면 Windows 설치 파일이 실행 결과 Artifacts 에, `app/VERSION` 과 같은 `app-v1.0.0` 형식의 태그를 푸시하면 GitHub 릴리즈에 올라갑니다. 앱에 보이는 버전은 공식 OpenCode 버전이 아니라 `app/VERSION`(1.0.0 부터 시작)입니다. 로컬 빌드 명령은 워크플로 파일(`.github/workflows/`)의 단계를 그대로 따르면 됩니다(앱은 TypeScript + Bun, 데스크톱 껍데기는 Tauri/Rust). 배포 순서는 [RELEASE.md](RELEASE.md).
- 공식 버전을 올릴 때는 `UPSTREAM` 의 태그만 바꾸고 패치가 그대로 적용되는지 확인합니다.

### 알아 둘 점

- 코드 서명이 없어 처음 설치 시 SmartScreen 경고가 뜹니다("추가 정보 → 실행").
- 공식 앱과 같은 이름·ID 를 쓰므로 공식 앱을 지우고 설치합니다. 대화 기록과 설정은 이어질 것으로 보지만 첫 설치 때 확인이 필요합니다.
- 패치 `0002` 를 쓰면 키가 자격 증명 저장소로 가므로, 1장의 `LITELLM_API_KEY` 환경변수는 이미지/영상 MCP 도구용으로만 남습니다.

---

## 10. 문제 해결

| 증상 | 원인 / 해결 |
|---|---|
| `No api key passed in` | 백그라운드 서버가 옛 환경변수로 떠 있음 → 3장 재시작 |
| Free 모델이 보임 | `enabled_providers` 누락 또는 서버 미재시작 |
| 표시줄에 공급자 이름이 붙음 | 공급자 `name` 을 `""` 로, 모델 `name` 을 모델 ID 로 |
| `/image` 를 해도 그림 대신 글로 답함 | MCP 미연결(로그에서 `mcp connected server=media` 확인) 또는 모델이 도구를 안 부름 → 다시 요청하거나 "generate_image 도구를 써서" 라고 명시 |
| 이미지 429 | 게이트웨이 동시 처리 1건 → 잠시 후 재시도(도구가 자동 재시도) |
| 영상이 계속 queued | 게이트웨이 뒤 영상 서버 점검 필요 |
| 한글이 깨진 `.ps1` | UTF-8 BOM 으로 다시 저장 |
| 설정 백업 위치 | `opencode.json.bak-날짜` (설정 폴더 안) |
