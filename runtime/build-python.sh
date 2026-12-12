#!/usr/bin/env bash
# Windows 용 휴대용 파이썬 묶음(multicode-python-win64.zip)을 만듭니다.
# 공식 embeddable 파이썬 + runtime/requirements.txt 의 라이브러리(윈도우용 wheel)를 한 폴더에 넣어 압축합니다.
# 어느 OS 에서나 실행됩니다(파이썬 3 과 pip, curl 필요. 파이썬 명령은 PYTHON 으로 바꿀 수 있음).  사용: runtime/build-python.sh [출력폴더]
set -euo pipefail

PY_VERSION="${PY_VERSION:-3.12.10}"
py="${PYTHON:-python3}"
here="$(cd "$(dirname "$0")" && pwd)"
out="$(mkdir -p "${1:-$here/dist}" && cd "${1:-$here/dist}" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

tag="${PY_VERSION//./}"; tag="${tag:0:3}"   # 3.12.10 -> 312
root="$work/python"
mkdir -p "$root"

echo "==> embeddable Python $PY_VERSION"
curl -fsSL -o "$work/embed.zip" "https://www.python.org/ftp/python/$PY_VERSION/python-$PY_VERSION-embed-amd64.zip"
"$py" -m zipfile -e "$work/embed.zip" "$root"

# ._pth: 표준 라이브러리 + site-packages, 그리고 site 모듈 사용
cat > "$root/python$tag._pth" <<PTH
python$tag.zip
.
Lib\\site-packages
import site
PTH

echo "==> libraries (win_amd64 wheels)"
"$py" -m pip install --quiet --disable-pip-version-check --no-compile \
  --target "$root/Lib/site-packages" \
  --platform win_amd64 --python-version "${PY_VERSION%.*}" --implementation cp --only-binary=:all: \
  -r "$here/requirements.txt"
# pip 가 만든 실행 파일(.exe 런처)은 경로가 고정돼 있어 쓸 수 없으므로 지운다. 필요하면 python -m 으로 실행한다.
rm -rf "$root/Lib/site-packages/bin"

# 켜질 때 스스로 읽는 파일: 그래프의 한글 글꼴, 표를 읽을 때의 알림, import mc_data (runtime/sitecustomize.py 의 설명)
cp "$here/sitecustomize.py" "$root/Lib/site-packages/sitecustomize.py"

# DuckDB 확장: encodings (CP949·EUC-KR 등 UTF-8 이 아닌 CSV 를 변환 없이 읽음). 확장은 DuckDB 버전과 정확히 같아야
# 하므로 requirements.txt 의 버전으로 받는다. 폐쇄망 PC 는 내려받지 못하므로 미리 넣어 둔다 (mc_data.duckdb_connect 가 사용).
DUCKDB_EXTENSIONS="${DUCKDB_EXTENSIONS:-encodings}"
duckdb_version="$(grep -E '^duckdb==' "$here/requirements.txt" | cut -d= -f3 | tr -d '[:space:]\r')"
if [ -n "$duckdb_version" ] && [ -n "$DUCKDB_EXTENSIONS" ]; then
  echo "==> duckdb $duckdb_version extensions: $DUCKDB_EXTENSIONS"
  ext_dir="$root/duckdb_extensions/v$duckdb_version/windows_amd64"
  mkdir -p "$ext_dir"
  for name in $DUCKDB_EXTENSIONS; do
    curl -fsSL "https://extensions.duckdb.org/v$duckdb_version/windows_amd64/$name.duckdb_extension.gz" -o "$work/$name.gz"
    "$py" -c 'import gzip,shutil,sys; shutil.copyfileobj(gzip.open(sys.argv[1]), open(sys.argv[2], "wb"))' "$work/$name.gz" "$ext_dir/$name.duckdb_extension"
  done
fi

# 한글 글꼴: Pretendard (SIL OFL 1.1). 그래프의 한글을 PC 글꼴과 상관없이 같은 모양으로 (mc_data.korean_font).
FONT_VERSION="${FONT_VERSION:-1.3.9}"
if [ -n "$FONT_VERSION" ]; then
  echo "==> Pretendard $FONT_VERSION"
  mkdir -p "$root/fonts"
  font_base="https://raw.githubusercontent.com/orioncactus/pretendard/v$FONT_VERSION"
  for weight in Regular Medium SemiBold Bold; do
    curl -fsSL -o "$root/fonts/Pretendard-$weight.ttf" "$font_base/packages/pretendard/dist/public/static/alternative/Pretendard-$weight.ttf"
  done
  curl -fsSL -o "$root/fonts/LICENSE-Pretendard.txt" "$font_base/LICENSE"
fi

# 런타임 버전 = 파이썬 버전 + 라이브러리 목록·sitecustomize.py·DuckDB 확장·글꼴의 해시. 설치 스크립트가 이 값으로 새로 풀지 결정한다.
hash="$( (echo "$PY_VERSION"; echo "duckdb-ext:$DUCKDB_EXTENSIONS font:$FONT_VERSION"; grep -v '^#' "$here/requirements.txt" | tr -d '\r'; tr -d '\r' < "$here/sitecustomize.py") | "$py" -c 'import sys,hashlib; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest()[:12])')"
version="py$PY_VERSION-$hash"
echo "$version" > "$root/multicode-runtime.txt"

rm -f "$out/multicode-python-win64.zip"
(cd "$root" && "$py" -m zipfile -c "$out/multicode-python-win64.zip" *)
echo "$version" > "$out/multicode-python-win64.version"
echo "==> $out/multicode-python-win64.zip ($(du -h "$out/multicode-python-win64.zip" | cut -f1), $version)"
