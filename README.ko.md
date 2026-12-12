# MoruDesk: OpenCode + 사내 LiteLLM 게이트웨이 설치 패키지

[English](README.md) | **한국어**

[OpenCode](https://opencode.ai) 를 사내 LiteLLM 게이트웨이에 연결하고, 일반 사용자용 명령·스킬·이미지/영상 도구를 함께 설치하는 패키지입니다.

전체 구축 과정(수동 적용 방법, 커스텀 앱 패치 포함)은 [GUIDE.md](GUIDE.md) 를 보세요.

## 설치
**앱으로 쓰는 경우: `MoruDesk-Setup-x.y.z.exe` 하나만 설치하면 됩니다.** 앱이 켜질 때 지침·명령·스킬·이미지/영상/음성 도구(`config\`)를 `%USERPROFILE%\.config\opencode` 에 넣고 `opencode.json` 에 `media` 도구를 등록합니다. 그다음 설정 → 프로바이더 → LiteLLM 게이트웨이 에 주소와 키를 저장하면 채팅 모델과 이미지·영상·음성 모델을 게이트웨이에서 자동으로 읽어 옵니다.
- 사용자가 고친 파일은 덮어쓰지 않고, 앱이 넣은 그대로인 파일만 앱 업데이트 때 바뀝니다. 앱이 처음 들어가기 전에 있던 파일은 `.multicode-backup\날짜\` 에 남기고 바꿉니다.
- 앱이 설정을 관리하는 PC 에서는 매일 업데이트 작업(`update-config.ps1`)이 config 를 건너뜁니다.

**주소와 키까지 한 번에 (배포 폴더):** 폴더에 `MoruDesk-Setup*.exe`, `install.cmd`, `install-opencode.ps1`, `config.json` 을 함께 두고 `install.cmd` 를 더블클릭하면, 그 폴더의 setup 버전으로 앱을 설치(이미 있으면 다시 설치·업데이트, 더 새 버전이 깔려 있으면 건너뜀)하고 `config.json` 의 게이트웨이 주소와 키로 연결한 뒤 앱을 띄웁니다. 키를 묻지 않습니다.
```json
{
  "gateway": "http://192.168.123.104:4100",
  "apiKey": "sk-..."
}
```
- `gateway`, `apiKey`: 사내망에서 바로 붙는 게이트웨이와 키 (`install.cmd`). `connect.cmd`(외부)는 기본 터널 `llm-test.opsora.dev`·포트 4100 을 쓰고 키는 같은 `apiKey` 를 씁니다. 다른 터널을 쓸 때만 `"tunnel": { "hostname": "...", "localport": 4100 }` 를 넣습니다.
- 기관에 맞춘 값 (없으면 기본값): `defaultModel`, `smallModel` 은 기본·보조 모델 이름(또는 이름의 일부), `compactionBuffer` 는 대화를 요약하기 전에 비워 둘 토큰 수입니다. 게이트웨이가 모델의 문맥 길이(`max_input_tokens`)를 알려 주지 않으면 앱은 20만 토큰으로 봅니다. 서버 한도가 6만4천인데 게이트웨이 설정을 바꿀 수 없으면 `"compactionBuffer": 150000` 을 넣어 5만에서 요약하게 합니다.
- 예시는 `config.example.json`. **키가 들어간 `config.json` 은 저장소에 올리지 않습니다** (`.gitignore`). 배포 폴더를 받은 사람은 누구나 그 키를 쓸 수 있으니, 사람마다 키를 따로 발급해 넣거나 사용량 한도를 건 키를 씁니다.
- 키는 PC 의 사용자 환경변수 `LITELLM_API_KEY` 에 저장되고, `opencode.json` 에는 `{env:LITELLM_API_KEY}` 만 적힙니다.

**앱 없이 CLI 로 쓰는 경우:**
1. 이 저장소를 내려받습니다 (Code → Download ZIP, 또는 Releases 의 최신 zip) 후 압축을 풉니다.
2. `install.cmd` 를 더블클릭하고, 안내에 따라 개인 LiteLLM API 키를 입력합니다.
   - MoruDesk 앱 setup(.exe)에는 파이썬이 들어 있어 따로 받을 필요가 없습니다.
   - 앱 없이 CLI 만 쓰는데 인터넷이 안 되는 PC 는 Releases 의 `python-runtime` 에서 `multicode-python-win64.zip` 을 받아 `install.cmd` 옆에 두고 실행합니다.

## 외부에서 테스트 (터널 접속)
사내망 밖에서는 `connect.cmd` 를 더블클릭합니다. 처음 한 번만 아래처럼 진행되고, 다음부터는 더블클릭하면 연결 후 바로 프로그램이 뜹니다.
1. 브라우저가 열리면 등록된 이메일 입력 → 메일로 온 1회용 번호 입력 (24시간 유지)
2. 처음이면 설치가 이어서 시작됩니다. `config.json` 에 `apiKey` 가 있으면 그 키를 쓰고, 없으면 키를 묻습니다 (관리자에게 따로 받은 키)
3. OpenCode 가 실행됩니다

- 작업 표시줄에 최소화된 `MoruDesk tunnel` 창이 연결입니다. 닫으면 끊기고, 다시 `connect.cmd` 를 누르면 됩니다.
- 접속할 터널은 기본 `llm-test.opsora.dev`, 이 PC 포트 4100 입니다. 사이트가 다르면 `config.json` 에 `tunnel.hostname`, `tunnel.localport` 를 넣어 배포합니다. (예전 패키지의 `site.txt` 도 계속 읽습니다)
- `cloudflared.exe` 가 없으면 Cloudflare 공식 GitHub 릴리즈에서 `%LOCALAPPDATA%\MultiCode` 로 자동으로 받습니다.

## 업데이트
- **MoruDesk 앱이 설치된 PC:** 앱 자동 업데이트가 config 와 파이썬까지 함께 바꿉니다. 설치 스크립트는 매일 작업을 등록하지 않고, 예전에 등록된 것은 지웁니다.
- **앱 없이 CLI 만 쓰는 PC:** 설치 시 작업 스케줄러에 `MultiCode-ConfigUpdate` 가 등록되어 매일 09:00 에 이 저장소의 **최신 릴리즈**(릴리즈가 없으면 main 브랜치)로 `config\` 내용을 갱신합니다. `opencode.json` 과 API 키는 건드리지 않습니다.
- 배포하는 쪽: [RELEASE.md](RELEASE.md) 순서대로 `app/VERSION` 을 올리고 `app-vX.Y.Z` 태그를 푸시하면, 빌드가 끝난 뒤 GitHub 릴리스가 만들어지고 설치된 앱은 자동 업데이트, CLI 만 쓰는 PC 는 다음 날 반영됩니다. 설정(`config\`)만 바꿨을 때도 같은 방법으로 배포합니다.
- 휴대용 파이썬도 같은 작업에서 `python-runtime` 릴리즈에 새 버전이 있으면 갱신합니다.
- 바로 받으려면: `powershell -ExecutionPolicy Bypass -File %USERPROFILE%\.config\opencode\update-config.ps1 -Force`
- 자동 업데이트를 원하지 않으면 `install.cmd -NoAutoUpdate`

## 오류 신고
- 앱의 오류 화면 **GitHub 이슈로 신고**, 도움말 > **버그 신고**·**피드백 보내기**, `install.cmd`·`connect.cmd` 가 실패했을 때 창에 나오는 링크는 이 저장소의 [이슈 양식](.github/ISSUE_TEMPLATE)을 엽니다 (GitHub 계정 필요).
- 오류 내용·단계·버전·OS 가 채워져 열립니다. **이 저장소는 공개**라 API 키·토큰·서버 주소·IP·이메일·사용자 이름은 가려서 채우지만, 올리기 전에 한 번 더 확인하세요. 로그는 자동으로 붙이지 않습니다.

## 하는 일
1. 게이트웨이(기본 `http://192.168.0.3:4000`) 접속 확인
2. API 키를 묻고(화면에 표시 안 됨. 같은 게이트웨이에 다시 설치할 때는 저장된 키를 재사용하고, 주소가 바뀌면 다시 물음) 사용자 환경변수 `LITELLM_API_KEY`, `LITELLM_BASE_URL` 로 등록
3. OpenCode 가 없으면 `npm install -g opencode-ai` 로 설치 (Node.js 필요. 없으면 데스크톱 앱 설치 안내)
4. 키로 쓸 수 있는 채팅 모델을 읽어 `%USERPROFILE%\.config\opencode\opencode.json` 에 등록
   - OpenCode 기본 Free 모델은 숨기고 게이트웨이 모델만 표시
   - 이미지·영상·음성 생성 MCP 서버(`media`, `config\mcp\media-mcp.py` 를 휴대용 파이썬으로 실행) 등록
   - 기존 파일은 `opencode.json.bak-날짜` 로 백업
5. `config\` 폴더 내용(지침, 명령, 스킬, MCP 스크립트)을 전역 설정 폴더로 복사
6. 휴대용 파이썬 설치: `%LOCALAPPDATA%\MultiCode\python` 에 압축만 풀고 `mc-python` 명령을 PATH 에 추가 (PC 에 파이썬이 없어도 됨, 관리자 권한 불필요)
   - 문서: python-docx, python-pptx, openpyxl, python-hwpx, pypdf·pypdfium2·pdfplumber
   - 데이터: pandas(+pyarrow), duckdb(+CP949 를 바로 읽는 encodings 확장), python-calamine, charset-normalizer
   - 통계: scipy, statsmodels, scikit-learn · 그래프: matplotlib, seaborn, plotly, 한글 글꼴 Pretendard(OFL)
   - 목록: `runtime\requirements.txt`
   - 묶음은 `install.cmd` 옆의 zip → GitHub 릴리즈 `python-runtime` 순으로 찾음
7. OpenCode 백그라운드 서버 재시작 후 테스트 질문 1회

## 기본으로 들어가는 기능
| 종류 | 이름 | 하는 일 |
|---|---|---|
| 명령 | `/hwp` | 한글 공문·보고서(.hwpx) 작성 |
| 명령 | `/summarize` | 파일(한글 포함)·붙여넣은 글 요약 |
| 명령 | `/polish` | 공문체 교정·문장 다듬기·회신 초안 |
| 명령 | `/compare` | 두 문서 비교·신구대조표 |
| 명령 | `/translate` | 한↔영 번역 |
| 명령 | `/email` | 업무 메일 초안 |
| 명령 | `/minutes` | 회의 메모 → 회의록 워드 파일 |
| 명령 | `/ppt` `/word` `/excel` | 발표자료·문서·엑셀 작업 |
| 명령 | `/image` `/video` `/voice` | 이미지·영상·음성 생성 (게이트웨이의 이미지·영상·음성 모델) |
| 명령 | `/review` | 코드 변경사항 리뷰 |
| 스킬 | office-pptx, office-docx, office-xlsx, office-hwp, pdf | 문서 파일 만들기·읽기 방법 (한글 .hwp/.hwpx 포함) |
| 스킬 | data-analysis | 큰 CSV·엑셀 집계·통계·예측·그래프·대시보드 (pandas / duckdb, 공용 함수 `mc_data.py`) |
| MCP | media | 게이트웨이 이미지·영상·음성 생성 도구 (`generate_image`, `generate_video`, `video_status`, `generate_speech`)와 그림 읽기(`read_image`: 스캔 PDF·복잡한 표를 게이트웨이의 그림 보는 모델로 읽음) |
| 지침 | AGENTS.md | 한국어, 결과물은 `generated\` 에 저장, "기억해" 내용은 memory.md 에 저장 |

## 옵션
```
install.cmd -ApiKey sk-xxxx                 # 키를 묻지 않고 바로 사용
install.cmd -GatewayUrl http://10.0.0.5:4000
install.cmd -DefaultModel gemma              # 기본 모델: 이름에 이 글자가 들어간 모델 (기본값 gpt-oss)
install.cmd -ModelPrefix sy                  # 같은 모델이 gb-·sy- 로 둘 다 있을 때 고를 앞글자 (기본값 gb)
install.cmd -SkipInstall -SkipTest -SkipPython
install.cmd -PythonZip D:\multicode-python-win64.zip
```
키를 스크립트나 이 폴더에 적어 두지 마세요. 사람마다 자기 키를 쓰는 것을 권장합니다.

## 기능 추가하는 법
| 넣을 것 | 위치 |
|---|---|
| 공통 지침 | `config\AGENTS.md` |
| 슬래시 명령 | `config\commands\이름.md` (본문의 `$ARGUMENTS` 에 입력값이 들어감) |
| 스킬 | `config\skills\이름\SKILL.md` |
| 전용 에이전트 | `config\agents\이름.md` |
| MCP 서버 | 스크립트의 `mcp` 부분에 추가 |
| 프로젝트별 설정 | 각 프로젝트 루트의 `opencode.json`, `AGENTS.md` |

## 라이선스
MoruDesk 는 [Apache License 2.0](LICENSE) 으로 배포합니다.

데스크톱 앱은 MIT 라이선스로 배포되는 [OpenCode](https://github.com/anomalyco/opencode)(© Anomaly Innovations, Inc.)를 바탕으로 만듭니다. `app/patches` 의 패치가 그 소스를 고칩니다. OpenCode 의 MIT 라이선스 원문은 [NOTICE](NOTICE) 에 있고, 저작권 표시와 서드파티 고지는 앱(설정 → 정보)에 그대로 남겨 둡니다.
