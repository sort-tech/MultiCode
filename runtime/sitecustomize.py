# mc-python 이 켜질 때 파이썬이 스스로 읽는 파일 (build-python.sh 가 Lib/site-packages 에 넣는다).
# 모델이 지침을 빼먹고 pandas·matplotlib 를 그냥 써도 한글이 깨지거나 합계가 조용히 틀리지 않게 한다.
#  - 그래프: 어떤 글꼴을 고르든 한글은 들어 있는 Pretendard 로 그린다.
#  - 그래프 저장: fig.savefig·plt.savefig 도 mc.save_chart 와 같은 검사를 거친다.
#  - import mc_data 가 경로 설정 없이 된다 (data-analysis 스킬 폴더).
#  - 스크립트가 직접 부른 read_csv·read_excel·read_html 결과에 글자로 된 숫자, 소계·합계 행, 안 읽은 시트가 있으면
#    stderr 로 알린다. 글자인 금액이 이어 붙은 표("551,00040,000")는 엑셀·CSV 로 저장하지 못하게 한다. 값은 바꾸지 않는다. 그냥 두면 오류로 끝날 때만(CP949 CSV, 확장자만 .xls 인 파일) 대신 읽어 준다.
# 여기서 난 오류로 사용자의 스크립트가 멈추면 안 되므로 모두 try 로 감싼다. 끄기: 환경변수 MC_PYTHON_PLAIN=1
import os
import sys


_said = set()


def _say(text):
    if text not in _said:
        _said.add(text)
        try:
            print(f"[알림] {text}", file=sys.stderr, flush=True)
        except Exception:
            pass


def _from_script(depth=2):
    """사용자의 스크립트가 직접 불렀나 (라이브러리나 mc_data 안에서 부른 것은 아니다)."""
    return sys._getframe(depth).f_globals.get("__name__") == "__main__"


# ---------------------------------------------------------------- 한글 글꼴

def _patch_fonts(fm):
    import glob

    import matplotlib

    folder = os.environ.get("MULTICODE_FONTS") or os.path.join(sys.prefix, "fonts")
    family = None
    for path in sorted(glob.glob(os.path.join(folder, "*.[ot]tf"))):
        fm.fontManager.addfont(path)
        family = family or fm.FontProperties(fname=path).get_name()
    if not family:
        return
    rc = matplotlib.rcParams
    rc["font.sans-serif"] = [family] + [name for name in rc["font.sans-serif"] if name != family]
    find = fm.FontManager._find_fonts_by_props

    # 글자마다 목록의 글꼴을 차례로 찾는다. 맨 뒤에 붙여 두면 seaborn 테마나 없는 글꼴 이름을 써도 한글이 나온다.
    def with_korean(self, prop, fontext="ttf", *args, **kw):
        paths = find(self, prop, fontext, *args, **kw)
        try:
            if fontext == "ttf":
                wanted = fm.FontProperties._from_any(prop).copy()
                wanted.set_family(family)
                extra = self.findfont(wanted, fallback_to_default=False)
                if extra not in paths:
                    paths = [*paths, extra]
        except Exception:
            pass
        return paths

    fm.FontManager._find_fonts_by_props = with_korean


# ---------------------------------------------------------------- 그래프 저장

def _patch_figure(module):
    """스크립트가 mc.save_chart 대신 fig.savefig·plt.savefig 를 불러도 같은 검사를 한다 (틀린 그래프는 막고 1e7 표기는 고친다)."""
    import functools

    save = module.Figure.savefig

    @functools.wraps(save)
    def savefig(self, *args, **kw):
        caller = sys._getframe(1)
        if caller.f_globals.get("__name__") == "matplotlib.pyplot":
            caller = caller.f_back
        if caller.f_globals.get("__name__") == "__main__":
            try:
                import mc_data as mc
                check = mc._check_chart
            except Exception:
                check = None
            try:
                if check:
                    check(self)
                    kw.setdefault("bbox_inches", "tight")   # 눈금 글자가 길어지거나 기울면 정해 둔 여백에서 잘린다
            except ValueError as error:
                if "값이" in str(error):
                    raise
            except Exception:
                pass
        return save(self, *args, **kw)

    module.Figure.savefig = savefig


# ---------------------------------------------------------------- 표 읽기

def _skill_folder():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "opencode", "skills", "data-analysis")


def _check_table(df, name):
    import mc_data as mc
    import pandas as pd

    part = df if len(df) <= 100_000 else pd.concat([df.head(50_000), df.tail(50_000)])
    words = [c for c in part.columns if not pd.api.types.is_numeric_dtype(part[c])]
    for c in words:
        cells = part[c].dropna().astype(str).str.strip().head(2000)
        cells = cells[(cells != "") & (cells != "-")]
        if len(cells) < 2 or cells.str.match(mc._NUMBER_CELL).mean() < 0.8:
            continue
        if not cells.str.contains(r"[,()△▲원₩￦]").any():
            continue
        minus = cells[cells.str.match(r"^\(.*\)$|^[△▲]")]
        _say(
            f"{name}: '{c}' 열은 숫자가 아니라 글자입니다 (예: {cells.iloc[0]}). 그대로 더하면 글자가 이어 붙어 틀립니다."
            + (f" {minus.iloc[0]} 은 음수입니다." if len(minus) else "")
            + f" import mc_data as mc 한 뒤 df['{c}'] = mc.to_number(df['{c}']) 로 바꾸세요."
        )
    mask = getattr(mc, "_total_mask", mc.total_rows)(part, words) if words else None
    if mask is not None and mask.any() and not mask.all():
        found = [str(v).strip() for c in words for v in part.loc[mask, c].dropna() if mc.TOTAL.fullmatch(str(v)) or mc.TOTAL_OF.fullmatch(str(v))]
        _say(
            f"{name}: 소계·합계 행 {int(mask.sum())}개가 섞여 있습니다 ({', '.join(list(dict.fromkeys(found))[:4])}). "
            "그대로 묶으면 두 번 더해지고 차트에도 들어갑니다. import mc_data as mc 한 뒤 df = mc.drop_total_rows(df) 로 빼세요."
        )


def _xlsx_sheets(path):
    import html
    import re
    import zipfile

    with zipfile.ZipFile(path) as z:
        book = z.read("xl/workbook.xml").decode("utf-8", "replace")
    return [html.unescape(n) for n in re.findall(r"<(?:\w+:)?sheet\b[^>]*?\bname=\"([^\"]*)\"", book)]


def _say_sheets(name, sheets):
    if len(sheets) > 1:
        _say(
            f"{name} 에는 시트가 {len(sheets)}개 있습니다: {', '.join(sheets[:10])}. 찾는 열이 없으면 다른 시트를 보세요 "
            f"(예: pd.read_excel(경로, sheet_name='{sheets[1]}')). 여러 시트를 합칠 때는 df.merge(...) 를 씁니다."
        )


def _patch_pandas(pd):
    import functools

    def name_of(source):
        return os.path.basename(os.fspath(source)) if isinstance(source, (str, os.PathLike)) and len(os.fspath(source)) < 1000 else "표"

    def rescue(kind, source, args, kw, error, read):
        """그냥 두면 오류로 끝날 파일을 대신 읽는다. 못 하면 None."""
        if args or not isinstance(source, (str, os.PathLike)) or not os.path.isfile(source):
            return None
        if kind == "csv" and isinstance(error, UnicodeDecodeError) and not kw.get("encoding"):
            out = read(source, **{**kw, "encoding": "cp949"})
            _say(f"{name_of(source)} 은 CP949 파일이라 encoding='cp949' 로 읽었습니다.")
            return out
        if kind == "excel" and not set(kw) - {"sheet_name", "header", "usecols", "nrows", "engine"}:
            with open(source, "rb") as f:
                if f.read(8).startswith((b"PK", b"\xd0\xcf\x11\xe0")):
                    return None   # 진짜 엑셀: 다른 까닭으로 난 오류다
            import mc_data as mc

            return mc.read(source, sheet=kw.get("sheet_name", 0), header=kw.get("header", 0), usecols=kw.get("usecols"), nrows=kw.get("nrows"))
        return None

    def wrap(kind, read):
        @functools.wraps(read)
        def inner(*args, **kw):
            if not _from_script():
                return read(*args, **kw)
            source = args[0] if args else None
            try:
                out = read(*args, **kw)
            except Exception as error:
                try:
                    out = rescue(kind, source, args[1:], kw, error, read)
                except Exception:
                    out = None
                if out is None:
                    raise
            before = len(_said)
            try:
                name = name_of(source)
                tables = out if isinstance(out, list) else list(out.values()) if isinstance(out, dict) else [out]
                for table in tables[:20]:
                    if isinstance(table, pd.DataFrame):
                        _check_table(table, name)
                if kind == "html" and any(str(c).endswith(("코드", "번호")) and pd.api.types.is_numeric_dtype(t[c]) for t in tables for c in t.columns):
                    _say(f"{name}: 코드·번호 열이 숫자로 읽혀 앞의 0 이 사라졌을 수 있습니다 (00123 → 123). import mc_data as mc 한 뒤 mc.read(경로) 로 읽으면 그대로 있습니다.")
                if len(_said) > before and name != "표":
                    path = os.fspath(source).replace("\\", "/")
                    _say(f'위 문제는 pd.read_{kind} 줄을 import mc_data as mc; df = mc.drop_total_rows(mc.read("{path}")) 로 바꾸면 모두 해결됩니다. 무시하지 말고 지금 바꾸세요.')
                if kind == "excel" and not isinstance(out, dict) and "sheet_name" not in kw and len(args) < 2:
                    _say_sheets(name, _xlsx_sheets(source))
            except Exception:
                pass
            return out

        return inner

    def guard(write):
        @functools.wraps(write)
        def inner(self, *args, **kw):
            wrong = None
            if _from_script():
                try:
                    import mc_data as mc

                    wrong = mc.glued_numbers(self)
                except Exception:
                    pass
            if wrong:
                raise ValueError(wrong)
            return write(self, *args, **kw)

        return inner

    for method in ("to_excel", "to_csv"):
        setattr(pd.DataFrame, method, guard(getattr(pd.DataFrame, method)))
    for kind in ("csv", "excel", "html"):
        setattr(pd, f"read_{kind}", wrap(kind, getattr(pd, f"read_{kind}")))


def _patch_openpyxl(openpyxl):
    import functools

    load = openpyxl.load_workbook

    @functools.wraps(load)
    def load_workbook(*args, **kw):
        book = load(*args, **kw)
        try:
            if _from_script():
                source = args[0] if args else kw.get("filename")
                _say_sheets(os.path.basename(str(source)), list(book.sheetnames))
        except Exception:
            pass
        return book

    openpyxl.load_workbook = load_workbook


# ---------------------------------------------------------------- 불러올 때 끼워 넣기

_PATCHES = {"matplotlib.font_manager": _patch_fonts, "matplotlib.figure": _patch_figure, "pandas": _patch_pandas, "openpyxl": _patch_openpyxl}


class _Finder:
    @staticmethod
    def find_spec(name, path=None, target=None):
        patch = _PATCHES.pop(name, None)
        if patch is None:
            return None
        for finder in sys.meta_path:
            if finder is _Finder or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(name, path, target)
            if spec is None:
                continue
            run = getattr(spec.loader, "exec_module", None)
            if run:
                def exec_module(module):
                    run(module)
                    try:
                        patch(module)
                    except Exception:
                        pass

                spec.loader.exec_module = exec_module
            return spec
        return None


if not os.environ.get("MC_PYTHON_PLAIN"):
    try:
        sys.meta_path.insert(0, _Finder)
        if os.path.isfile(os.path.join(_skill_folder(), "mc_data.py")):
            sys.path.append(_skill_folder())
    except Exception:
        pass
