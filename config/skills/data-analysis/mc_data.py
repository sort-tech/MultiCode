# MoruDesk 데이터 분석 공용 함수. 스킬(data-analysis)이 안내하는 방법을 함수로 묶어, 모델이 매번 새로 짜다
# 틀리기 쉬운 부분(인코딩, 글자 숫자, 소계 행, 병합 셀, 한글 그래프, 저장 형식, 검산)을 한 가지 방법으로 맞춘다.
#
# 쓰는 법 (generated/분석.py 맨 위):
#   import sys, os; sys.path.insert(0, os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "opencode", "skills", "data-analysis"))
#   import mc_data as mc
#
# 휴대용 파이썬(mc-python)에 pandas·pyarrow·python-calamine·charset-normalizer·duckdb·matplotlib·seaborn·plotly 가
# 들어 있다. 없는 라이브러리는 쓰는 함수에서만 필요하므로, 없으면 그 함수만 대신 방법으로 동작한다.
from __future__ import annotations

import atexit
import codecs
import csv
import io
import math
import os
import re
import sys
from pathlib import Path

import pandas as pd

GENERATED = Path("generated")
WEB_FONT = "Pretendard, 'Malgun Gothic', 'Apple SD Gothic Neo', 'Noto Sans KR', sans-serif"
TEXT = (".csv", ".tsv", ".txt")
EXCEL = (".xlsx", ".xlsm", ".xls", ".xlsb", ".ods")


# ---------------------------------------------------------------- 인코딩·구분자

def detect_encoding(path, sample=1_000_000):
    """CSV 의 인코딩. 한국 파일은 utf-8(BOM 포함) 아니면 cp949 가 대부분이라 그 둘을 먼저 확인한다."""
    with Path(path).open("rb") as f:
        raw = f.read(sample)
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    # 앞부분만 읽었으면 끝이 글자 중간에서 잘렸을 수 있다. 이어서 읽는 디코더(final=False)는 끝의 덜 끝난 글자만
    # 남겨 두고 오류로 보지 않으므로, 잘린 UTF-8 파일이 cp949 로 잘못 잡히지 않는다. 파일 전체를 읽었으면 끝까지 확인.
    whole = len(raw) < sample
    for enc in ("utf-8", "cp949"):
        try:
            codecs.getincrementaldecoder(enc)().decode(raw, final=whole)
            return enc
        except UnicodeDecodeError:
            pass
    try:
        from charset_normalizer import from_bytes

        best = from_bytes(raw).best()
        if best:
            enc = best.encoding.lower().replace("_", "-")
            return "cp949" if enc in ("euc-kr", "ks-c-5601-1987") else enc
    except ImportError:
        pass
    return "cp949"


def detect_separator(path, encoding):
    with open(path, encoding=encoding, errors="replace", newline="") as f:
        head = "".join(f.readline() for _ in range(20))
    try:
        return csv.Sniffer().sniff(head, delimiters=",\t;|").delimiter
    except csv.Error:
        return "\t" if head.count("\t") > head.count(",") else ","


def count_rows(path):
    """머리글을 뺀 행 수 (줄 수로 센다. 칸 안 줄바꿈이 있으면 조금 많게 나온다)."""
    n = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 24), b""):
            n += chunk.count(b"\n")
    return max(0, n - 1)


# ---------------------------------------------------------------- 읽기

_unchecked = {}   # 스크립트가 읽은 표에 있는 합계 행 {파일 이름: [적힌 말]}. 빼거나 확인하면 비운다
_columns = {}     # 스크립트가 읽은 표의 열 {파일 이름: [열 이름]}. 엉뚱한 열을 그렸을 때 알려 준다


@atexit.register
def _say_left_totals():
    for name, words in _unchecked.items():
        print(f"[알림] {name} 에 소계·합계 행이 있는데 빼지 않았습니다 ({', '.join(words[:4])}). 위 결과에 두 번 더해진 값이 있을 수 있으니 "
              "df = mc.drop_total_rows(df) 를 읽은 바로 다음에 넣고 다시 실행하세요. 사용자에게 맡기지 말고 지금 직접 합니다.")


def read(path, sheet=0, header=0, usecols=None, nrows=None, **kw) -> pd.DataFrame:
    """CSV·엑셀·parquet·JSON 을 읽는다. "1,200" 처럼 쉼표 넣은 숫자 열은 숫자로, "00123" 같은 코드는 글자 그대로 둔다.
    합계 행을 빼지 않고 스크립트가 끝나면 알려 준다."""
    out = _read(path, sheet, header, usecols, nrows, **kw)
    if not {"dtype", "converters"} & set(kw):
        for df in out.values() if isinstance(out, dict) else [out]:
            _comma_numbers(df)
    if sys._getframe(1).f_globals.get("__name__") == "__main__" and nrows is None:
        for df in out.values() if isinstance(out, dict) else [out]:
            part = df if len(df) <= 100_000 else pd.concat([df.head(50_000), df.tail(50_000)])
            words = _total_words(part)
            if words:
                _unchecked[Path(path).name] = words
    if sys._getframe(1).f_globals.get("__name__") == "__main__" and not isinstance(out, dict):
        _columns[Path(path).name] = [str(c) for c in out.columns]
        _say_other_sheets(Path(path), sheet)
    return out


def _say_other_sheets(p, sheet):
    """시트 하나만 읽었는데 값이 있는 시트가 더 있으면 이름과 열을 알려 준다. 단가표가 다른 시트에 있는 파일이 흔하다."""
    if p.suffix.lower() not in EXCEL:
        return
    try:
        from python_calamine import CalamineWorkbook
        book = CalamineWorkbook.from_path(str(p))
        names = book.sheet_names
        if len(names) < 2:
            return
        others = []
        for i, name in enumerate(names):
            if sheet in (i, name):
                continue
            rows = book.get_sheet_by_name(name).to_python(nrows=1)
            if rows:
                others.append((name, [str(v) for v in rows[0] if str(v).strip()][:10]))
    except Exception:  # 확장자만 엑셀인 파일 등. 알림을 못 할 뿐 읽기는 이미 끝났다
        return
    if others:
        now = names[sheet] if isinstance(sheet, int) else sheet
        more = ", ".join(f"'{name}' (열: {', '.join(cols)})" for name, cols in others[:6]) + (" …" if len(others) > 6 else "")
        print(f"[알림] {p.name} 은 시트가 {len(names)}개입니다. 지금 읽은 것은 '{now}' 이고 다른 시트: {more}. "
              f"찾는 열이 없으면 그 시트도 읽어 합치세요: mc.read({p.name!r}, sheet={others[0][0]!r}) 와 df.merge(...)")


_MONEY = re.compile(r"^\(?[△▲+-]?\s*[₩￦]?\s*(0|[1-9]\d{0,2}(,\d{3})+|[1-9]\d*)(\.\d+)?\s*원?\)?$")


def _comma_numbers(df):
    """모든 칸이 금액 모양이고 쉼표나 △ 가 있는 글자 열을 숫자로 바꾼다. 그대로 더하면 글자가 이어 붙는다."""
    for i in range(df.shape[1]):
        s = df.iloc[:, i]
        if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s):
            continue
        for part in (s.head(2000), s):
            cells = part.dropna().astype(str).str.strip()
            cells = cells[~cells.isin(["", "-"])]
            if not len(cells) or not cells.str.match(_MONEY).all():
                break
        else:
            if cells.str.contains(r"[,△▲]").any():
                df.isetitem(i, to_number(s))


def _read(path, sheet=0, header=0, usecols=None, nrows=None, **kw) -> pd.DataFrame:
    """CSV·TSV·엑셀을 빠르게 읽는다. CSV 는 인코딩·구분자를 알아서 찾고 pyarrow 로, 엑셀은 calamine 으로 읽는다.
    sheet=None 이면 엑셀의 모든 시트를 {시트이름: 표} 로 돌려준다."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in EXCEL:
        try:
            return pd.read_excel(p, sheet_name=sheet, header=header, usecols=usecols, nrows=nrows, engine="calamine", **kw)
        except ImportError:  # python-calamine 이 없으면 기본(openpyxl)
            return pd.read_excel(p, sheet_name=sheet, header=header, usecols=usecols, nrows=nrows, **kw)
        except Exception as first:
            # 파일 앞부분이 진짜 엑셀(zip 또는 OLE)이면 기본 엔진으로 한 번 더. 아니면 ERP·국세청·은행에서 받은
            # "확장자만 .xls" 인 HTML 표나 글자 파일이다.
            with p.open("rb") as f:
                head = f.read(8)
            if head.startswith((b"PK", b"\xd0\xcf\x11\xe0")):
                try:
                    return pd.read_excel(p, sheet_name=sheet, header=header, usecols=usecols, nrows=nrows, **kw)
                except Exception:
                    raise first from None
            return _read_fake_excel(p, sheet, header, usecols, nrows, first, kw)
    if ext == ".parquet":
        return pd.read_parquet(p, columns=usecols)
    if ext == ".json":
        return pd.read_json(p)
    return _read_text(p, header, usecols, nrows, kw)


def _read_text(p, header, usecols, nrows, kw):
    enc = kw.pop("encoding", None) or detect_encoding(p)
    sep = kw.pop("sep", None) or detect_separator(p, enc)
    if header == 0 and not {"dtype", "converters", "names", "skiprows"} & set(kw):
        try:   # 그냥 읽으면 "00123" 같은 코드가 123 이 된다
            head = pd.read_csv(p, encoding=enc, sep=sep, usecols=usecols, nrows=5000, dtype=str, index_col=False)
            codes = [c for c in head.columns if head[c].str.match(r"^\s*0\d+\s*$", na=False).any()]
            if codes:
                kw = {**kw, "dtype": {c: str for c in codes}}
        except Exception:
            pass
    if nrows is None and header == 0:
        try:
            return pd.read_csv(p, encoding=enc, sep=sep, usecols=usecols, engine="pyarrow", **kw)
        except Exception:
            pass  # pyarrow 가 못 읽는 모양(따옴표가 엉킨 줄 등)은 기본 엔진으로
    return pd.read_csv(p, encoding=enc, sep=sep, header=header, usecols=usecols, nrows=nrows, low_memory=False, **kw)


def _read_fake_excel(p, sheet, header, usecols, nrows, error, kw):
    """확장자만 엑셀인 파일: HTML 표, 또는 탭·쉼표로 나눈 글자."""
    raw = p.read_bytes()
    enc = detect_encoding(p)
    if enc != "utf-16" and b"\0" in raw:
        raise error   # 글자 파일이 아니다
    text = raw.decode(enc, "replace")
    if "urn:schemas-microsoft-com:office:spreadsheet" in text[:5000]:
        raise ValueError(f"{p.name} 은 예전 XML 형식 엑셀이라 읽지 못합니다. 엑셀에서 열어 .xlsx 로 다시 저장해 주세요.") from error
    if not re.search(r"<\s*(!doctype\s+html|html|head|meta|body|table|style)\b", text[:5000], re.I):
        print(f"[알림] {p.name} 은 확장자만 엑셀인 글자 파일이라 CSV 처럼 읽습니다.")
        df = _read_text(p, header, usecols, nrows, {"encoding": enc, **kw})
        return {"Sheet1": df} if sheet is None else df
    print(f"[알림] {p.name} 은 확장자만 엑셀인 HTML 표입니다.")
    try:
        width = max(t.shape[1] for t in pd.read_html(io.StringIO(text), header=None))
    except ValueError:
        raise ValueError(f"{p.name} 에서 표를 찾지 못했습니다.") from error
    # 그냥 읽으면 "00123" 같은 코드가 123 이 된다. 모두 글자로 읽고, 숫자만 있는 열을 숫자로 바꾼다.
    tables = pd.read_html(io.StringIO(text), header=header, converters={i: str for i in range(width)})
    tables = [t for t in tables if t.shape[1] > 1] or tables   # 제목만 든 한 칸짜리 표는 뺀다
    tables = [_html_table(t, usecols, nrows) for t in tables]
    if sheet is None:
        return {f"표{i + 1}": t for i, t in enumerate(tables)}
    return tables[sheet] if isinstance(sheet, int) else tables[0]


def _html_table(df, usecols, nrows):
    df = df.replace(r"^\s*$", None, regex=True)
    if callable(usecols):
        df = df[[c for c in df.columns if usecols(c)]]
    elif isinstance(usecols, str):
        raise ValueError("HTML 표에서는 usecols 를 열 이름이나 번호의 목록으로 주세요.")
    elif usecols is not None:
        df = df[[df.columns[c] if isinstance(c, int) and c not in df.columns else c for c in usecols]]
    if nrows is not None:
        df = df.head(nrows)
    df = df.copy()
    for i in range(df.shape[1]):
        cells = df.iloc[:, i].dropna().astype(str).str.strip()
        cells = cells[cells != "-"]
        if len(cells) and cells.str.match(_NUMBER_CELL).all() and not cells.str.match(r"^[-+]?0\d").any():
            df.isetitem(i, to_number(df.iloc[:, i]))
    return df


def preview(path, rows=5):
    """파일을 통째로 읽지 않고 크기·인코딩·열·앞부분·행 수만 출력한다."""
    p = Path(path)
    print(f"파일: {p}  ({p.stat().st_size / 1024 / 1024:.1f} MB)")
    ext = p.suffix.lower()
    if ext in EXCEL:
        sheets = read(p, sheet=None, nrows=rows)
        for name, df in sheets.items():
            print(f"\n[시트] {name}  열 {df.shape[1]}개")
            print(df.to_string(max_cols=30, max_colwidth=30))
        return
    enc = detect_encoding(p)
    sep = detect_separator(p, enc)
    df = read(p, nrows=rows, encoding=enc, sep=sep)
    print(f"인코딩: {enc}   구분자: {sep!r}   행 수(머리글 제외): {count_rows(p):,}")
    print("열:", list(df.columns))
    print(df.to_string(max_cols=30, max_colwidth=30))


# ---------------------------------------------------------------- 정리

def to_number(s: pd.Series, report=True) -> pd.Series:
    """글자로 된 숫자를 숫자로. "1,200" "₩1,200" "￦1,200" "1,200원" "(1,200)"·"△1,200"(음수) "12.5%"(→12.5) "-"(빈 값).
    바꾸지 못한 칸 수를 알려준다(원래 비어 있던 칸은 빼고)."""
    if pd.api.types.is_numeric_dtype(s):
        return s
    t = s.astype("string").str.strip()
    neg = t.str.match(r"^\(.*\)$", na=False) | t.str.startswith(("△", "▲", "-"), na=False)
    t = t.str.replace(r"^\((.*)\)$", r"\1", regex=True)
    t = t.str.replace(r"[,\s₩￦원$€¥%]|^[△▲+-]|^KRW", "", regex=True)
    t = t.mask(t.isin(["", "nan", "None", "NaN"]), None)
    n = pd.to_numeric(t, errors="coerce")
    n = n.where(~neg, -n.abs())
    if report:
        bad = int((n.isna() & t.notna()).sum())
        if bad:
            sample = s[n.isna() & t.notna()].astype(str).unique()[:5].tolist()
            print(f"[알림] '{s.name}' 열에서 숫자로 못 바꾼 칸 {bad}개, 예: {sample}")
    return n


_NUMBER_CELL = re.compile(r"^\(?[△▲+-]?\s*(KRW|[₩￦$€¥])?\s*[\d,]+(\.\d+)?\s*(원|%)?\)?$")
_SEPARATOR_ROW = re.compile(r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$")


def from_markdown(source, table=0, numbers=True):
    """마크다운 표(read_image 가 돌려준 글, 또는 그 글을 저장한 .md 파일 경로)를 표로.
    table=0 첫 번째 표, table="all" 모든 표의 목록. 숫자처럼 보이는 열은 to_number 로 숫자로 바꾼다.
    읽은 글을 스크립트에 손으로 옮겨 적지 말고 이 함수에 .md 경로를 넣는다 (옮겨 적다 숫자가 틀린다)."""
    text = str(source)
    if "\n" not in text and "|" not in text and Path(text).expanduser().is_file():
        text = Path(text).expanduser().read_text(encoding="utf-8")
    blocks, current = [], []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|"):
            current.append(line)
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    frames = []
    for block in blocks:
        rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in block if not _SEPARATOR_ROW.match(line)]
        if len(rows) < 2:
            continue
        width = max(len(row) for row in rows)
        rows = [row + [""] * (width - len(row)) for row in rows]
        header, seen = [], {}
        for no, name in enumerate(rows[0]):
            name = name or f"열{no + 1}"
            seen[name] = seen.get(name, 0) + 1
            header.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
        df = pd.DataFrame(rows[1:], columns=header).replace("", None)
        if numbers:
            for col in df.columns:
                cells = df[col].dropna().astype(str).str.strip()
                cells = cells[cells != "-"]
                if len(cells) and cells.str.match(_NUMBER_CELL).mean() >= 0.8:
                    df[col] = to_number(df[col])
        frames.append(df)
    if not frames:
        raise ValueError("마크다운 표(| 로 시작하는 줄)를 찾지 못했습니다.")
    if table == "all":
        return frames
    return frames[table]


_DATE_TIME = re.compile(r"^(.*?)(\s*\d{1,2}:\d{2}.*)?$", re.S)   # 날짜 부분 + (있으면) "14:30..." 부터의 시각 부분


def _date_dashes(m: re.Match) -> str:
    return re.sub(r"\s*[./]\s*", "-", m.group(1)).rstrip("-") + (m.group(2) or "")


def to_date(s: pd.Series) -> pd.Series:
    """날짜 글자를 날짜로. "2026.01.05" "2026-01-05" "20260105" "2026/1/5" 모두."""
    if pd.api.types.is_datetime64_any_dtype(s):
        return s
    # 날짜 부분의 . / 구분자만 - 로 바꾼다 ("2024. 3. 5." → "2024-3-5"). 시각의 소수점(14:30:00.123)까지 바꾸면
    # ".123" 이 시간대 "-123" 으로 읽혀 행마다 시간대가 달라진다.
    t = s.astype("string").str.strip().str.replace(_DATE_TIME, _date_dashes, regex=True)
    out = pd.to_datetime(t, errors="coerce", format="mixed")
    digits = t.str.fullmatch(r"\d{8}", na=False)
    if digits.any():
        out = out.where(~digits, pd.to_datetime(t.where(digits), format="%Y%m%d", errors="coerce"))
    bad = int((out.isna() & t.notna()).sum())
    if bad:
        print(f"[알림] '{s.name}' 열에서 날짜로 못 바꾼 칸 {bad}개")
    return out


# 뒤에 붙는 "(천원)" "[단위: 원]" ":" 까지 허용한다.
_TOTAL_TAIL = r"\s*(?:[(\[（][^)\]）]*[)\]）])?\s*:?\s*"
TOTAL = re.compile(r"\s*(?:소\s*계|총?\s*합\s*계|총\s*계|누\s*계|계|total|sub\s*-?total|grand\s*total)" + _TOTAL_TAIL, re.I)
# "서울 소계" "1분기 합계" "서울소계" "Seoul Total". "통계·회계" 와 "복합계" 같은 낱말은 아니다: 합계·총계·누계는 앞에 빈칸이 있어야 한다.
TOTAL_OF = re.compile(r".*\S(?:\s*소계|\s+(?:소\s계|총?합\s?계|총\s?계|누\s?계|total|sub-?total))" + _TOTAL_TAIL, re.I | re.S)
# "부가세 포함 합계" 같은 설명이 적히는 열. 여기서는 앞말이 붙은 합계를 합계 행으로 보지 않는다.
_NOTE_COLUMN = re.compile(r"비고|메모|적요|설명|내용|참고|note|memo|remark|comment|description", re.I)


def _total_words(df, columns=None):
    """합계 행에 적힌 말 (겹치지 않게)."""
    cols = columns or [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
    rows = df.loc[_total_mask(df, columns)]
    return list(dict.fromkeys(str(v).strip() for c in cols for v in rows[c].dropna() if TOTAL.fullmatch(str(v)) or TOTAL_OF.fullmatch(str(v))))


def total_rows(df: pd.DataFrame, columns=None) -> pd.Series:
    """'소계·합계·총계·계·Total' 이나 '서울 소계'·'합계(천원)' 이라고 적힌 행 (그대로 더하면 두 번 더해진다)."""
    _unchecked.clear()
    return _total_mask(df, columns)


def _total_mask(df, columns=None):
    cols = columns or [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
    mask = pd.Series(False, index=df.index)
    for c in cols:
        text = df[c].astype("string")
        note = columns is None and _NOTE_COLUMN.search(str(c))
        # 같은 값이 수없이 반복되는 열이 많아 서로 다른 값만 확인한다.
        mask |= text.isin([v for v in text.dropna().unique() if TOTAL.fullmatch(v) or (not note and TOTAL_OF.fullmatch(v))])
    return mask


def drop_total_rows(df: pd.DataFrame, columns=None) -> pd.DataFrame:
    mask = total_rows(df, columns)
    if mask.any():
        names = _total_words(df, columns)
        print(f"[알림] 소계·합계 행 {int(mask.sum())}개를 빼고 계산합니다: {', '.join(names[:8])}{' …' if len(names) > 8 else ''}")
    return df.loc[~mask].copy()


def fill_merged(df: pd.DataFrame, columns) -> pd.DataFrame:
    """엑셀 병합 셀(첫 칸만 값이 있고 아래는 비어 읽힘)을 위 값으로 채운다."""
    out = df.copy()
    for c in [columns] if isinstance(columns, str) else columns:
        out[c] = out[c].ffill()
    return out


def clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    """열 이름의 앞뒤 공백·줄바꿈을 지운다 (엑셀 머리글에 흔함)."""
    out = df.copy()
    out.columns = [re.sub(r"\s+", " ", str(c)).strip() for c in out.columns]
    return out


# ---------------------------------------------------------------- 검산

def _decimals(v):
    return len(f"{v:.6f}".rstrip("0").split(".")[1]) if math.isfinite(v) else 0


def check_total(label, expected, actual, tolerance=None):
    """두 합계가 같은지 확인해 출력한다. 집계 뒤에 원본 합계와 결과 합계를 꼭 비교한다.
    허용 오차를 안 주면 소수 자릿수가 적은 쪽으로 반올림한 차이까지만 같다고 본다 (12.5 와 12.8 은 다르다)."""
    e, a = float(expected), float(actual)
    places = (_decimals(e), _decimals(a))
    if tolerance is None:
        # 1,000 보다 작은 정수와 소수(12 와 12.3)는 반올림인지 틀린 것인지 알 수 없어 다르다고 본다.
        tolerance = 1e-6 if min(places) == 0 and max(abs(e), abs(a)) < 1000 else 0.5 * 10 ** -min(places) + 1e-9
    gap = abs(e - a)
    ok = gap <= tolerance
    p = max(places)
    note = f" (차이 {gap:,.{max(p, 1)}f})" if round(gap, 6) and math.isfinite(gap) else ""
    print(f"[검산] {label}: 원본 {e:,.{p}f} / 결과 {a:,.{p}f} → {'일치' if ok else '불일치! 다시 확인'}{note}")
    return ok


# ---------------------------------------------------------------- 저장

_shown = None   # 마지막으로 출력한 표. save 가 같은 표를 또 출력하지 않게


def show(df: pd.DataFrame, rows=60) -> None:
    """결과 표를 마크다운으로 출력한다. 답에 그대로 옮기면 된다 (숫자에 천 단위 쉼표)."""
    global _shown
    _shown = df.copy()
    def cell(v, plain):
        if pd.isna(v):
            return ""
        if isinstance(v, bool) or plain or not hasattr(v, "__round__"):
            return str(v).replace("|", "\\|")
        return f"{v:,.2f}".rstrip("0").rstrip(".") if v != round(v) else f"{int(v):,}"

    plain = [bool(re.search(r"(코드|번호|연도|년도|년|월|일|id|no|year|month)$", str(c), re.I)) for c in df.columns]
    print("| " + " | ".join(map(str, df.columns)) + " |")
    print("|" + "---|" * len(df.columns))
    for row in df.head(rows).itertuples(index=False):
        print("| " + " | ".join(cell(v, p) for v, p in zip(row, plain)) + " |")
    if len(df) > rows:
        print(f"(모두 {len(df):,}줄 가운데 앞 {rows}줄. 전체는 mc.save 로 저장한다)")


def _excel_chart(path, df, kind):
    """저장한 엑셀의 표 옆에 엑셀 차트를 넣는다. 첫 글자 열이 이름, 숫자 열이 값. 합계 행은 범위에서 뺀다."""
    from openpyxl import load_workbook
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference

    values = [i for i, c in enumerate(df.columns) if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])]
    names = [i for i in range(df.shape[1]) if i not in values] or [0]
    values = [i for i in values if i != names[0]]
    rows = len(df)
    mask = _total_mask(df)
    while rows and mask.iloc[rows - 1]:
        rows -= 1
    if not values or not rows or kind not in ("bar", "line", "pie"):
        print("[알림] 차트를 넣지 못했습니다: 숫자 열이 있어야 하고 chart 는 'bar', 'line', 'pie' 중 하나입니다.")
        return
    book = load_workbook(path)
    ws = book.active
    chart = {"bar": BarChart, "line": LineChart, "pie": PieChart}[kind]()
    for i in values[:1] if kind == "pie" else values[:6]:
        chart.add_data(Reference(ws, min_col=i + 1, min_row=1, max_row=rows + 1), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=names[0] + 1, min_row=2, max_row=rows + 1))
    chart.title = f"{df.columns[names[0]]}별 {df.columns[values[0]]}"
    chart.width, chart.height = 18, 9
    if kind == "pie":
        from openpyxl.chart.label import DataLabelList
        chart.dataLabels = DataLabelList(showPercent=True, showVal=False, showSerName=False, showCatName=False, showLeaderLines=False)
    else:
        chart.x_axis.delete = chart.y_axis.delete = False   # 없으면 새 엑셀에서 축 글자가 안 보인다
        chart.y_axis.number_format = "#,##0"
        if len(values) == 1:
            chart.legend = None
    for i in values:
        for (c,) in ws.iter_rows(min_row=2, min_col=i + 1, max_col=i + 1):
            c.number_format = "#,##0.##" if pd.api.types.is_float_dtype(df.iloc[:, i]) else "#,##0"
    for i in range(1, df.shape[1] + 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = 16
    ws.add_chart(chart, f"{ws.cell(1, df.shape[1] + 2).column_letter}2")
    book.save(path)


def glued_numbers(df):
    """글자인 금액을 그대로 더해 "551,00040,000" 처럼 이어 붙은 열이 있으면 고치는 방법을, 없으면 None 을 돌려준다."""
    for i in range(df.shape[1]):
        s = df.iloc[:, i]
        if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s):
            continue
        cells = s.dropna().astype(str).str.strip()
        bad = cells[(cells.str.len() > 15) & cells.str.match(r"^[\d,()]+$") & cells.str.contains(r"[,(]") & ~cells.str.match(_MONEY)]
        if len(bad):
            return (f"저장하지 않았습니다: '{df.columns[i]}' 값이 더해지지 않고 글자로 이어 붙었습니다 (예: {bad.iloc[0][:30]}). "
                    f"묶기(groupby) 전에 import mc_data as mc; df['금액'] = mc.to_number(df['금액']) 로 숫자로 바꾸세요.")


def save(df: pd.DataFrame, name, index=False, chart=None) -> Path:
    """generated/ 에 저장하고 저장한 표의 앞부분을 출력한다. .csv 는 엑셀에서 한글이 안 깨지게 utf-8-sig, .xlsx 는 엑셀, .parquet 은 parquet.
    엑셀 안에 차트도 넣으려면 chart="bar" (또는 "line", "pie")."""
    wrong = glued_numbers(df)
    if wrong:
        raise ValueError(wrong)
    p = Path(name)
    if not p.is_absolute() and p.parts[:1] != ("generated",):
        p = GENERATED / p
    p.parent.mkdir(parents=True, exist_ok=True)
    ext = p.suffix.lower()
    if ext == ".xlsx":
        df.to_excel(p, index=index)
        if chart:
            _excel_chart(p, df if not index else df.reset_index(), chart)
    elif ext == ".parquet":
        df.to_parquet(p, index=index)
    else:
        df.to_csv(p, index=index, encoding="utf-8-sig")
    print(f"저장: {p.resolve()}")
    # 결과를 출력하지 않은 스크립트 뒤에는 모델이 본 적 없는 숫자를 답에 지어낸다.
    table = df.reset_index() if index else df
    if _shown is None or not _shown.equals(table):
        print("저장한 내용 (답에는 이 숫자만 쓴다):")
        show(table, rows=20)
    return p


# ---------------------------------------------------------------- 금액 표시

def krw(value, digits=1):
    """1234567890 → '12.3억', 45600000 → '4,560만', 1200 → '1,200'."""
    if value is None or pd.isna(value):
        return ""
    v = float(value)
    sign = "-" if v < 0 else ""
    v = abs(v)
    if v >= 1e8:
        return f"{sign}{v / 1e8:,.{digits}f}억"
    if v >= 1e4:
        return f"{sign}{v / 1e4:,.0f}만"
    return f"{sign}{v:,.0f}"


def krw_axis(ax, axis="y"):
    """matplotlib 축 눈금을 억/만 단위로."""
    from matplotlib.ticker import FuncFormatter

    fmt = FuncFormatter(lambda v, _: krw(v))
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(fmt)


# ---------------------------------------------------------------- 그래프

def _runtime_dir():
    # 휴대용 파이썬 폴더 (python.exe 가 있는 곳). fonts/ 와 duckdb_extensions/ 가 여기 들어 있다.
    return Path(sys.prefix)


def korean_font():
    """한글 글꼴을 설정하고 이름을 돌려준다. 휴대용 파이썬에 들어 있는 Pretendard 가 있으면 그것, 없으면 PC 글꼴."""
    import matplotlib
    from matplotlib import font_manager

    folder = Path(os.environ.get("MULTICODE_FONTS", "")) if os.environ.get("MULTICODE_FONTS") else _runtime_dir() / "fonts"
    name = None
    for f in sorted(folder.glob("*.[ot]tf")) if folder.is_dir() else []:
        font_manager.fontManager.addfont(str(f))
        name = name or font_manager.FontProperties(fname=str(f)).get_name()
    if not name:
        have = {f.name for f in font_manager.fontManager.ttflist}
        name = next((n for n in ("Pretendard", "Noto Sans KR", "Malgun Gothic", "AppleGothic", "NanumGothic") if n in have), None)
    if name:
        matplotlib.rcParams["font.family"] = name
    matplotlib.rcParams["axes.unicode_minus"] = False
    return name


def chart_style():
    """보고서용 그래프 기본 모양 (seaborn 이 있으면 seaborn 테마) + 한글 글꼴. 그래프 그리기 전에 한 번 부른다."""
    try:
        import seaborn as sns

        sns.set_theme(style="whitegrid", context="notebook")
    except ImportError:
        pass
    import matplotlib

    matplotlib.use("Agg")
    name = korean_font()
    matplotlib.rcParams.update({"figure.dpi": 110, "savefig.dpi": 200, "savefig.bbox": "tight"})
    return name


def _same_place_twice(ax):
    """한 선이나 한 막대 묶음에서 같은 자리에 값이 여러 번 나오나. 묶어서 합치지 않은 원본 행을 그대로 그리면 그렇게 된다."""
    for line in ax.lines:
        if line.get_linestyle() in ("None", " ", "") or line.get_drawstyle() != "default":
            continue
        x = pd.Series(line.get_xdata(orig=False), dtype=float).dropna()
        if len(x) >= 8 and x.duplicated().mean() >= 0.1:
            return True
    for bars in ax.containers:
        flat = getattr(bars, "orientation", None) == "horizontal"
        if not hasattr(bars, "patches"):
            continue
        spots = [(round(b.get_y(), 6), round(b.get_x(), 6)) if flat else (round(b.get_x(), 6), round(b.get_y(), 6)) for b in bars.patches]
        if len(set(spots)) < len(spots):
            return True
    return False


def _check_chart(fig):
    """값 자리에 글자가 들어간 그래프, 합치지 않은 원본 행을 그린 그래프는 막고, 겹친 눈금 글자와 1e7 같은 표기는 고친다."""
    from matplotlib.ticker import FuncFormatter, ScalarFormatter

    for ax in fig.axes:
        if _same_place_twice(ax):
            columns = "; ".join(f"{name}: {', '.join(c[:20])}" for name, c in _columns.items())
            raise ValueError(
                "같은 자리(같은 날짜나 같은 항목)에 값이 여러 개입니다. 묶어서 합치지 않은 원본 행을 그대로 그렸습니다. "
                "먼저 합친 표를 만들고 그 표를 그리세요. 월별 예: t = df.groupby(mc.to_date(df['날짜']).dt.strftime('%Y-%m'))['금액'].sum().reset_index(). "
                "값 열도 요청한 것인지 이름으로 확인하세요 (수량이 아니라 금액 등)." + (f" 파일의 열 → {columns}" if columns else "")
            )
        x, y = ([str(k) for k in getattr(a.units, "_mapping", None) or []] for a in (ax.xaxis, ax.yaxis))
        for words, other in ((y, x), (x, y)):
            text_numbers = words and all(re.fullmatch(r"[\d,.()△▲₩￦원\s+-]+", w) for w in words)
            if text_numbers and (other or (words is y and any("," in w for w in words))):
                raise ValueError(
                    f"그래프의 값이 숫자가 아니라 글자입니다 (예: {words[0][:30]!r}). 막대 높이가 실제 값이 아니라 순서가 됩니다. "
                    "묶기(groupby) 전에 df['금액'] = mc.to_number(df['금액']) 로 바꾸고 다시 그리세요."
                )
        for axis in (ax.xaxis, ax.yaxis):
            low, high = sorted(axis.get_view_interval())
            if type(axis.get_major_formatter()) is ScalarFormatter and max(abs(low), abs(high)) >= 10_000:
                axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    fig.canvas.draw()
    for ax in fig.axes:
        labels = [t for t in ax.get_xticklabels() if t.get_visible() and t.get_text()]
        if not labels or any(t.get_rotation() for t in labels):
            continue
        boxes = [t.get_window_extent() for t in labels]
        if any(a.x1 + 2 > b.x0 for a, b in zip(boxes, boxes[1:]) if b.x0 >= a.x0):
            for t in labels:
                t.set(rotation=45, ha="right", rotation_mode="anchor")


def save_chart(fig, name) -> Path:
    if hasattr(fig, "axes") and hasattr(fig, "canvas"):
        _check_chart(fig)
    p = Path(name)
    if not p.is_absolute() and p.parts[:1] != ("generated",):
        p = GENERATED / p
    p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(p, bbox_inches="tight")
    print(f"저장: {p.resolve()}")
    return p


def save_html(fig, name, title=None) -> Path:
    """plotly 그림을 인터넷 없이 열리는 HTML 로 저장 (plotly.js 포함, 약 4~5MB). PNG 가 필요하면 matplotlib 으로 따로."""
    p = Path(name)
    if not p.is_absolute() and p.parts[:1] != ("generated",):
        p = GENERATED / p
    p.parent.mkdir(parents=True, exist_ok=True)
    if title:
        fig.update_layout(title=title)
    fig.update_layout(font_family=WEB_FONT, separators=".,")
    # 앱 미리보기에서는 파일 저장(카메라) 버튼이 동작하지 않으므로 뺀다
    fig.write_html(p, include_plotlyjs=True, full_html=True,
                   config={"displaylogo": False, "modeBarButtonsToRemove": ["toImage"], "locale": "ko"})
    print(f"저장: {p.resolve()}")
    return p


# ---------------------------------------------------------------- duckdb

def duckdb_connect(path=":memory:"):
    """duckdb 연결. 휴대용 파이썬에 들어 있는 확장(encodings: cp949 등 직접 읽기)을 인터넷 없이 쓴다."""
    import duckdb

    con = duckdb.connect(path)
    ext = _runtime_dir() / "duckdb_extensions"
    if ext.is_dir():
        folder = ext.as_posix().replace("'", "''")   # C:\Users\O'Brien 같은 폴더
        con.execute(f"SET extension_directory = '{folder}'")
        # 폐쇄망에서 내려받으려다 멈추지 않게 자동 설치를 끈다 (들어 있는 확장은 LOAD 로 바로 쓴다)
        con.execute("SET autoinstall_known_extensions = false")
    try:
        con.execute("LOAD encodings")
    except Exception:
        pass
    return con


def csv_sql(path, encoding=None):
    """duckdb SQL 의 FROM 에 넣을 read_csv(...) 글. CP949 파일도 변환 없이 읽는다 (encodings 확장 필요)."""
    enc = encoding or detect_encoding(path)
    p = Path(path).as_posix().replace("'", "''")
    if enc in ("utf-8", "utf-8-sig"):
        return f"read_csv('{p}')"
    return f"read_csv('{p}', encoding = '{'cp949' if enc in ('cp949', 'euc-kr') else enc}')"


def utf8_copy(path, encoding=None) -> Path:
    """duckdb 확장이 없을 때 쓰는 대신 방법: CP949 CSV 를 generated/ 에 UTF-8 로 한 번 바꿔 둔다 (큰 파일도 조금씩)."""
    enc = encoding or detect_encoding(path)
    out = GENERATED / (Path(path).stem + ".utf8.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(path, encoding=enc, errors="replace", newline="") as fi, open(out, "w", encoding="utf-8", newline="") as fo:
        for block in iter(lambda: fi.read(1 << 20), ""):
            fo.write(block)
    return out
