# LiteLLM 게이트웨이 이미지·영상·음성 생성용 MCP 서버 (Python 3 표준 라이브러리만 사용, 맥·윈도우 공용)
# OpenCode 가 stdio 로 실행합니다. 도구: generate_image, generate_video, video_status, generate_speech, read_image
# 설정(환경변수). 앱의 설정 → 프로바이더 에서 게이트웨이를 저장하면 앱이 채웁니다. 특정 서버의 기본값은 두지 않습니다.
#   LITELLM_BASE_URL     게이트웨이 주소 (없으면 LITELLM_API_BASE)
#   LITELLM_MEDIA_KEY    게이트웨이 키 (없으면 LITELLM_API_KEY)
#   LITELLM_IMAGE_MODEL  이미지 모델 이름 (게이트웨이에서 자동으로 채움)
#   LITELLM_VIDEO_MODEL  영상 모델 이름 (같음)
#   LITELLM_TTS_MODEL    음성 모델 이름 (같음)
#   LITELLM_TTS_VOICE    기본 목소리 (없으면 서버 기본값)
#   LITELLM_VISION_MODEL 그림을 읽는 채팅 모델 이름 (read_image, 게이트웨이에서 자동으로 채움)
#   (모델 이름이 비어 있으면 도구가 게이트웨이 모델 목록에서 직접 고릅니다. gb- 로 시작하는 일반 모델 먼저)
#   LITELLM_VISION_MAX_SIDE read_image 가 보내기 전에 줄이는 그림의 긴 변 (기본 2400 화소)
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path


def env(name, default=None):
    value = os.environ.get(name, "").strip()
    return value or default


BASE = (env("LITELLM_BASE_URL") or env("LITELLM_API_BASE") or "").rstrip("/")
if BASE and not BASE.endswith("/v1"):
    BASE += "/v1"
IMAGE_MODEL = env("LITELLM_IMAGE_MODEL")
VIDEO_MODEL = env("LITELLM_VIDEO_MODEL")
SPEECH_MODEL = env("LITELLM_TTS_MODEL")
VOICE = env("LITELLM_TTS_VOICE")
VISION_MODEL = env("LITELLM_VISION_MODEL")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}
READ_ALL = ("이 이미지에 있는 글자와 표를 빠짐없이 그대로 옮겨 적어 주세요. 표는 마크다운 표로 쓰고, 병합된 칸은 같은 값을 칸마다 채우세요. "
            "숫자·단위·괄호(음수)는 보이는 그대로 적고, 읽기 어려운 부분은 [불명확] 으로 표시하세요. 설명은 붙이지 마세요.")

SETTINGS = "앱의 설정 → 프로바이더 → LiteLLM 게이트웨이 에서 주소와 API 키를 저장해 주세요"


def base():
    if not BASE:
        raise RuntimeError(f"게이트웨이 주소가 없습니다. {SETTINGS}.")
    return BASE


# 앱이 모델 이름을 못 채웠을 때(예: 키가 환경변수에만 있어 앱이 게이트웨이를 못 물어봄) 도구가 직접 고른다.
# 고르는 규칙은 앱(litellm.ts 의 MEDIA_FIELDS)과 같다: 게이트웨이가 알려 준 종류(mode) 먼저, 없으면 이름으로.
# 이름은 공개 이름(ygpa-gemma)과 실제 모델(ollama_chat/gemma4:31b)을 함께 본다.
GENERAL = re.compile(r"^gb[-_.]", re.I)
CHAT_MODES = {"chat", "responses", "completion"}
NON_CHAT_NAME = re.compile(r"image|video|tts|speech|audio|whisper|embed|rerank|moderation", re.I)
VISION_NAME = re.compile(r"[-_.]vl\b|vision|llava|gemma-?[34]", re.I)


def _of_kind(mode, name):
    return lambda item, info: info.get("mode") == mode if info.get("mode") else bool(name.search(item))


def _vision(item, info):
    chat = info.get("mode") in CHAT_MODES if info.get("mode") else not NON_CHAT_NAME.search(item)
    sees = info.get("supports_vision")
    return chat and (sees if sees is not None else bool(VISION_NAME.search(item)))


KINDS = {
    "이미지": _of_kind("image_generation", re.compile("image", re.I)),
    "영상": _of_kind("video_generation", re.compile("video", re.I)),
    "음성": _of_kind("audio_speech", re.compile("tts|speech", re.I)),
    "그림 읽기": _vision,
}
_served = None
_served_error = None


def served():
    """게이트웨이의 모델 목록. 읽었을 때만 기억한다: 터널이 막 열렸거나 게이트웨이가 다시 켜지는 중이면 다음에 다시 묻는다."""
    global _served, _served_error
    if _served:
        return _served
    try:
        data = gateway("GET", "/model/info", timeout=20).get("data") or []
        _served_error = None
    except Exception as e:
        data, _served_error = [], e
    _served = [
        (d["model_name"], f'{d["model_name"]} {(d.get("litellm_params") or {}).get("model") or ""}', d.get("model_info") or {})
        for d in data
        if d.get("model_name")
    ]
    return _served


def discover(kind):
    names = [name for name, names_seen, info in served() if KINDS[kind](names_seen, info)]
    names = [n for n in names if GENERAL.search(n)] + [n for n in names if not GENERAL.search(n)]
    return names[0] if names else None


def model(name, kind):
    name = name or discover(kind)
    if not name and _served_error:
        raise RuntimeError(f"게이트웨이에서 모델 목록을 읽지 못해 {kind} 모델을 고르지 못했습니다. 잠시 뒤 다시 해 보세요. ({_served_error})")
    if not name and kind == "그림 읽기":
        raise RuntimeError(
            "게이트웨이에 그림을 읽을 수 있는 채팅 모델(예: gemma, 이름에 -vl 이 있는 모델)이 없어 이미지를 읽지 못합니다. "
            "관리자에게 게이트웨이에 그런 모델을 추가해 달라고 하세요."
        )
    if not name:
        raise RuntimeError(
            f"{kind} 모델이 정해지지 않았습니다. 게이트웨이에 {kind} 모델이 있는지 확인하고, "
            f"설정 → 프로바이더 의 이미지·영상·음성 항목에서 모델을 골라 주세요."
        )
    return name

# 게이트웨이는 사내 주소라 회사 프록시를 거치지 않는다.
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def key():
    k = env("LITELLM_MEDIA_KEY") or env("LITELLM_API_KEY")
    if not k:
        raise RuntimeError(f"키가 없습니다. {SETTINGS} (이미지·영상·음성도 같은 키를 씁니다).")
    return k


def out_dir(folder):
    base = Path(folder) if folder else Path.home() / "Documents" / "MoruDesk"
    # 모델이 generated 폴더 자체를 넘겨도 generated/generated 가 되지 않게
    d = base if base.name.lower() == "generated" else base / "generated"
    d.mkdir(parents=True, exist_ok=True)
    return d


def stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def gateway(method, path, body=None, timeout=120, save_to=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    for attempt in range(7):
        req = urllib.request.Request(base() + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {key()}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with DIRECT.open(req, timeout=timeout) as res:
                raw = res.read()
            if save_to:
                Path(save_to).write_bytes(raw)
                return None
            return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 6:  # 게이트웨이 동시 처리 한도
                time.sleep(20)
                continue
            detail = e.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"게이트웨이 오류 {e.code}: {detail}")
        except (TimeoutError, urllib.error.URLError) as e:
            if isinstance(e, TimeoutError) or "timed out" in str(e):
                raise RuntimeError(
                    f"게이트웨이가 {timeout // 60}분 안에 끝내지 못했습니다. 서버가 다른 작업으로 바쁘거나 이미지가 큽니다. "
                    "잠시 뒤 다시 하거나 size 를 512x512 처럼 작게 해 보세요."
                )
            raise RuntimeError(f"게이트웨이에 연결하지 못했습니다: {e}")


def download(url, timeout=300):
    """게이트웨이가 준 파일 주소. 사내 주소면 프록시 없이 바로, 바로 안 되는 바깥 주소면 PC 의 프록시 설정으로 받는다."""
    try:
        with DIRECT.open(url, timeout=30) as res:
            return res.read()
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, TimeoutError):
        with urllib.request.urlopen(url, timeout=timeout) as res:
            return res.read()


def save_video(job_id, folder):
    f = out_dir(folder) / f"video-{stamp()}.mp4"
    gateway("GET", f"/videos/{job_id}/content", timeout=600, save_to=f)
    return f


TOOLS = [
    {
        "name": "generate_image",
        "description": "사용자가 이미지(그림, 사진, 일러스트, 로고 등)를 만들어 달라고 할 때 사용. 사내 게이트웨이 이미지 모델로 생성해 output_dir/generated 에 PNG 로 저장하고 경로를 돌려준다. 서버에 따라 수십 분 걸릴 수 있으니 기다린다. 한 번에 한 장만 요청한다. 숫자·파일로 그리는 차트나 그래프(막대, 꺾은선, 원형 등)에는 절대 쓰지 않는다: 값이 지어낸 그림이 된다. 그런 것은 mc-python 으로 그린다.",
        "inputSchema": {"type": "object", "required": ["prompt"], "properties": {
            "prompt": {"type": "string", "description": "만들 이미지 설명 (영어로 자세히 쓰면 품질이 좋아짐)"},
            "size": {"type": "string", "description": "예: 1024x1024. 생략 가능"},
            "decorative_chart": {"type": "boolean", "description": "그래프가 배경이나 소품으로만 나오는 그림일 때만 true. 실제 자료의 차트를 만들 때는 쓰지 않는다"},
            "output_dir": {"type": "string", "description": "저장할 폴더. 현재 작업 폴더(절대 경로)를 넣는다"}}},
    },
    {
        "name": "generate_video",
        "description": "사용자가 영상(동영상, 짧은 클립)을 만들어 달라고 할 때 사용. 사내 게이트웨이 영상 모델로 생성해 output_dir/generated 에 MP4 로 저장한다. 오래 걸리면 작업 ID 를 돌려주며, 나중에 video_status 로 받는다.",
        "inputSchema": {"type": "object", "required": ["prompt"], "properties": {
            "prompt": {"type": "string", "description": "만들 영상 설명 (영어 권장)"},
            "seconds": {"type": "string", "description": "길이(초). 예: 4"},
            "size": {"type": "string", "description": "예: 832x480"},
            "wait_minutes": {"type": "number", "description": "완료를 기다릴 최대 시간(분). 기본 10"},
            "output_dir": {"type": "string", "description": "저장할 폴더. 현재 작업 폴더(절대 경로)를 넣는다"}}},
    },
    {
        "name": "video_status",
        "description": "generate_video 가 돌려준 작업 ID 의 상태를 확인하고, 완료되었으면 MP4 로 저장한다.",
        "inputSchema": {"type": "object", "required": ["id"], "properties": {
            "id": {"type": "string"},
            "output_dir": {"type": "string", "description": "저장할 폴더(절대 경로)"}}},
    },
    {
        "name": "generate_speech",
        "description": "사용자가 글을 음성(mp3, 안내 방송, 내레이션 등)으로 만들어 달라고 할 때 사용. 사내 게이트웨이 음성 모델로 읽어 output_dir/generated 에 MP3 로 저장한다.",
        "inputSchema": {"type": "object", "required": ["text"], "properties": {
            "text": {"type": "string", "description": "읽을 글 (한국어 그대로)"},
            "voice": {"type": "string", "description": "목소리. 여성 F1~F5, 남성 M1~M5. 생략하면 설정의 기본 목소리"},
            "output_dir": {"type": "string", "description": "저장할 폴더. 현재 작업 폴더(절대 경로)를 넣는다"}}},
    },
    {
        "name": "read_image",
        "description": "이미지(사진, 스캔한 PDF 쪽을 PNG 로 바꾼 것, 표·도표·영수증 캡처)를 사내 게이트웨이의 그림을 볼 수 있는 모델로 읽어 글로 돌려준다. 스캔 PDF 의 글자 뽑기, 복잡한 표를 마크다운 표로 옮기기, 그래프·사진 설명에 쓴다. 한 번에 한 장.",
        "inputSchema": {"type": "object", "required": ["path"], "properties": {
            "path": {"type": "string", "description": "이미지 파일의 절대 경로 (png, jpg, webp)"},
            "question": {"type": "string", "description": "무엇을 뽑거나 물을지. 생략하면 글자와 표를 그대로 옮겨 적는다"}}},
    },
]


# 그림 읽기 모델은 화소 수만큼 느려진다 (200dpi 로 바꾼 A4 가로 쪽은 600만 화소). 긴 변을 이만큼으로 줄여 보낸다.
READ_MAX_SIDE = int(env("LITELLM_VISION_MAX_SIDE", "2400"))


def shrink(f, mime):
    """긴 변이 READ_MAX_SIDE 보다 큰 그림, 또는 EXIF 회전 정보가 있는 사진은 바로 세우고 (큰 것은 줄여) PNG 로.
    Pillow 가 없거나 못 여는 그림은 그대로 보낸다."""
    data = f.read_bytes()
    try:
        from io import BytesIO
        from PIL import Image, ImageOps
        with Image.open(BytesIO(data)) as img:
            # 휴대폰 사진은 가로로 찍힌 화소 + "돌려서 보라"는 EXIF 값으로 저장된다. 다시 저장하면 그 값이 빠지므로 먼저 돌린다.
            rotated = img.getexif().get(0x0112, 1) not in (0, 1)
            if max(img.size) <= READ_MAX_SIDE and not rotated:
                return data, mime   # 작은 그림은 원본 그대로 (투명 PNG 도 그대로)
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
                # 투명한 곳은 그냥 RGB 로 바꾸면 검게 되어 검은 글씨가 사라진다. 흰 바탕에 얹는다.
                rgba = img.convert("RGBA")
                img = Image.new("RGB", rgba.size, "white")
                img.paste(rgba, mask=rgba.getchannel("A"))
            else:
                img = img.convert("RGB")
            img.thumbnail((READ_MAX_SIDE, READ_MAX_SIDE), Image.LANCZOS)
            out = BytesIO()
            img.save(out, "PNG", optimize=True)
            return out.getvalue(), "image/png"
    except Exception:
        return data, mime


# 차트 그림을 만들려는 요청. 이미지 모델은 자료를 읽지 못하므로 값이 모두 지어낸 것이 되는데, 보기에는 그럴듯하다.
_DATA_FILE = re.compile(r"\.(csv|tsv|xlsx?|xlsm|parquet)\b", re.I)
_CHART = re.compile(
    r"\b(bar|line|pie|donut|doughnut|column|area|scatter|bubble|stacked|trend)[\s-]+(chart|graph|plot)s?\b|\bhistogram\b"
    r"|\b(chart|graph|plot)\s+(showing|of|comparing|illustrating|depicting|displaying|with|for)\b"
    r"|(막대|꺾은선|선|원형|원|파이|도넛|추이|비중)\s*(차트|그래프)|(차트|그래프)\s*(를|을)?\s*(그려|그리|만들|생성|작성)",
    re.I,
)


def refuse_chart(prompt, decorative):
    if _DATA_FILE.search(prompt) or (_CHART.search(prompt) and not decorative):
        raise RuntimeError(
            "차트·그래프는 이 도구로 만들지 않습니다. 이미지 모델은 파일을 읽지 못해 값이 모두 지어낸 그림이 됩니다. "
            "generated/차트.py 를 write 로 저장하고 mc-python generated/차트.py 로 실행해 그리세요: "
            "import mc_data as mc, matplotlib.pyplot as plt → df = mc.drop_total_rows(mc.clean_columns(mc.read(파일))) → "
            "df['금액'] = mc.to_number(df['금액']) → 집계 → mc.chart_style(); fig, ax = plt.subplots(); ax.plot(...) 또는 ax.bar(...) → "
            "mc.save_chart(fig, '이름.png')"
        )


def call(name, a):
    if name == "generate_image":
        refuse_chart(a["prompt"], a.get("decorative_chart") is True)
        body = {"model": model(IMAGE_MODEL, "이미지"), "prompt": a["prompt"], "n": 1}
        if a.get("size"):
            body["size"] = a["size"]
        item = gateway("POST", "/images/generations", body, timeout=3600)["data"][0]
        f = out_dir(a.get("output_dir")) / f"image-{stamp()}.png"
        if item.get("b64_json"):
            f.write_bytes(base64.b64decode(item["b64_json"]))
        elif item.get("url"):
            f.write_bytes(download(item["url"]))
        else:
            raise RuntimeError("이미지 응답에 데이터가 없습니다.")
        return f"이미지를 저장했습니다: {f}"
    if name == "generate_video":
        body = {"model": model(VIDEO_MODEL, "영상"), "prompt": a["prompt"]}
        if a.get("seconds"):
            body["seconds"] = str(a["seconds"])
        if a.get("size"):
            body["size"] = a["size"]
        job = gateway("POST", "/videos", body)
        until = time.time() + float(a.get("wait_minutes") or 10) * 60
        st = job
        while time.time() < until:
            if st.get("status") == "completed":
                return f"영상을 저장했습니다: {save_video(job['id'], a.get('output_dir'))}"
            if st.get("status") == "failed":
                raise RuntimeError(f"영상 생성 실패: {json.dumps(st.get('error'), ensure_ascii=False)}")
            time.sleep(10)
            st = gateway("GET", f"/videos/{job['id']}", timeout=30)
        return f"아직 생성 중입니다 (상태: {st.get('status')}, 진행률: {st.get('progress')}%). 작업 ID: {job['id']}\n나중에 video_status 에 이 ID 를 넣어 받으세요."
    if name == "video_status":
        st = gateway("GET", f"/videos/{a['id']}", timeout=30)
        if st.get("status") == "completed":
            return f"영상을 저장했습니다: {save_video(a['id'], a.get('output_dir'))}"
        if st.get("status") == "failed":
            return f"영상 생성 실패: {json.dumps(st.get('error'), ensure_ascii=False)}"
        return f"아직 생성 중입니다 (상태: {st.get('status')}, 진행률: {st.get('progress')}%)."
    if name == "generate_speech":
        f = out_dir(a.get("output_dir")) / f"speech-{stamp()}.mp3"
        body = {"model": model(SPEECH_MODEL, "음성"), "input": a["text"], "response_format": "mp3"}
        voice = a.get("voice") or VOICE
        if voice:
            body["voice"] = voice
        gateway("POST", "/audio/speech", body, timeout=300, save_to=f)
        return f"음성을 저장했습니다: {f}"
    if name == "read_image":
        f = Path(a["path"]).expanduser()
        mime = IMAGE_TYPES.get(f.suffix.lower())
        if not f.is_file():
            raise RuntimeError(f"파일이 없습니다: {f}")
        if not mime:
            raise RuntimeError("png, jpg, webp, gif 이미지만 읽을 수 있습니다. PDF 는 쪽을 PNG 로 바꾼 뒤 넣으세요 (pdf 스킬 참고).")
        data, mime = shrink(f, mime)
        if len(data) > 20 * 1024 * 1024:
            raise RuntimeError("이미지가 20MB 보다 큽니다. 해상도를 줄여 다시 저장한 뒤 넣으세요.")
        image = base64.b64encode(data).decode("ascii")
        vision = model(VISION_MODEL, "그림 읽기")
        body = {
            "model": vision,
            "temperature": 0,
            "max_tokens": 8192,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": a.get("question") or READ_ALL},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image}"}},
            ]}],
        }
        reply = gateway("POST", "/chat/completions", body, timeout=900)
        text = ((reply.get("choices") or [{}])[0].get("message") or {}).get("content")
        if not text:
            raise RuntimeError("모델이 빈 답을 돌려주었습니다. 이미지를 더 크게(해상도 높게) 해서 다시 해 보세요.")
        # 읽은 글을 generated/<그림 이름>.md 로 남긴다: 표를 스크립트에 손으로 옮겨 적지 않고 mc.from_markdown(경로) 로
        # 읽게. 사용자 폴더의 그림이면 그 옆 generated/ 에 둬서 사용자 파일(같은 이름의 .md)을 덮어쓰지 않는다.
        folder = f.parent if f.parent.name == "generated" else f.parent / "generated"
        saved = folder / f"{f.stem}.md"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            saved.write_text(text, encoding="utf-8")
            note = (
                f"\n\n(저장: {saved})\n표를 엑셀로 옮길 때는 직접 표를 해석하는 코드를 쓰지 말고 아래 코드를 generated/표.py 로 저장해 "
                "`mc-python generated/표.py` 로 실행하세요. 구분선(---)·합계 행·괄호/△ 음수를 알아서 처리합니다.\n"
                "```python\n"
                "import sys, os\n"
                "sys.path.insert(0, os.path.join(os.environ.get(\"XDG_CONFIG_HOME\") or os.path.expanduser(\"~/.config\"), "
                "\"opencode\", \"skills\", \"data-analysis\"))\n"
                "import mc_data as mc\n"
                f"표 = mc.from_markdown(r\"{saved}\")\n"
                "print(표.to_string())\n"
                "mc.save(mc.drop_total_rows(표), \"generated/표.xlsx\")   # 합계 행은 빼고 저장 (필요하면 표 그대로 저장)\n"
                "```"
            )
        except OSError:
            note = ""
        return f"[{f.name} 을(를) {vision} 로 읽은 결과]\n{text}{note}"
    raise RuntimeError(f"알 수 없는 도구: {name}")


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if msg.get("id") is None:  # 알림(notification)은 응답 없음
            continue
        method = msg.get("method")
        if method == "initialize":
            pv = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
            result = {"protocolVersion": pv, "capabilities": {"tools": {}}, "serverInfo": {"name": "litellm-media", "version": "1.1.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            p = msg.get("params") or {}
            try:
                text = call(p.get("name"), p.get("arguments") or {})
                result = {"content": [{"type": "text", "text": str(text)}]}
            except Exception as e:  # 도구 오류는 대화에 그대로 보여 준다
                result = {"isError": True, "content": [{"type": "text", "text": f"오류: {e}"}]}
        else:
            send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": f"Method not found: {method}"}})
            continue
        send({"jsonrpc": "2.0", "id": msg["id"], "result": result})


if __name__ == "__main__":
    main()
