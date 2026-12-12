"""두 문서(한글·워드·PDF·엑셀·CSV·글)의 바뀐 곳을 찾아 신·구 대조표로 보여 준다. /compare 명령이 쓴다.

    mc-python -m mc_compare "구.hwpx" "신.hwpx"
    mc-python -m mc_compare "구.hwpx" "신.hwpx" --save generated/신구대조표.docx     (.docx .xlsx .hwpx)

한 줄(문단, 표의 한 행, PDF 는 한 문장)씩 견준다. 띄어쓰기만 다른 줄은 바뀐 것으로 세지 않고 개수만 알린다.
"""
import argparse
import difflib
import re
import sys
import warnings
from pathlib import Path

SHOWN = 60      # 화면에 보이는 바뀐 곳. 넘으면 전체를 파일로 남긴다
CELL = 400      # 화면의 한 칸 글자 수


# ---------------------------------------------------------------- 글 뽑기

def lines_of(path):
    """문서의 글을 줄 목록으로. 표와 시트는 한 행이 한 줄("값 | 값")이다."""
    p = Path(path)
    if not p.is_file():
        sys.exit(f"[오류] 파일이 없습니다: {p}")
    ext = p.suffix.lower()
    if ext in (".hwp", ".hwpx"):
        from hwpx import HwpxDocument
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            raw = HwpxDocument.open(str(p)).text.plain().splitlines()
    elif ext == ".docx":
        raw = _docx(p)
    elif ext == ".pdf":
        raw = _pdf(p)
    elif ext in (".xlsx", ".xlsm", ".xls", ".xlsb"):
        raw = _excel(p)
    elif ext in (".txt", ".md", ".csv", ".tsv", ".html", ".htm"):
        import mc_data
        raw = p.read_text(encoding=mc_data.detect_encoding(p), errors="replace").splitlines()
    else:
        sys.exit(f"[오류] {p.name}: 비교할 수 있는 형식은 hwp, hwpx, docx, pdf, xlsx, xls, csv, txt 입니다."
                 + (" .doc 는 워드에서 .docx 로 저장한 뒤 비교하세요." if ext == ".doc" else ""))
    out = [" ".join(line.replace("\t", " | ").split()) for line in raw]
    out = [line for line in out if line.strip(" |")]
    if not out:
        sys.exit(f"[오류] {p.name} 에서 글을 찾지 못했습니다. 스캔한 문서라면 read_image 로 글자를 읽어 .txt 로 저장한 뒤 비교하세요.")
    return out


def _docx(p):
    from docx import Document
    from docx.table import Table

    def walk(part):
        for block in part.iter_inner_content():
            if isinstance(block, Table):
                for row in block.rows:
                    cells = []
                    for cell in row.cells:      # 합친 칸은 같은 칸이 여러 번 나온다
                        if not cells or cell._tc is not cells[-1]._tc:
                            cells.append(cell)
                    yield " | ".join(" ".join(c.text.split()) for c in cells)
            else:
                yield from block.text.splitlines()
    return list(walk(Document(str(p))))


# '다.' 는 넣지 않는다: 줄이 잘린 '…알린 / 다.' 와 구별되지 않는다
_STARTS = re.compile(r"\s*(제\s*\d+\s*[조장절관항]|부\s*칙|별\s*[표첨지]|\d+(\.\d+)*[.)]|[가나라마바사아자차카타파하][.)]\s|\(\d+\)|[①-⑳○●◦□■※▶•·*-])")
_ENDS = re.compile(r"[.?!:;。]\s*[)\"'”’]?\s*$")


def _pdf(p):
    import pypdfium2
    doc = pypdfium2.PdfDocument(str(p))
    return _join(line for page in doc for line in page.get_textpage().get_text_bounded().splitlines())


def _join(lines):
    """PDF 는 쪽 너비에서 줄이 잘려 있다. 문장이 끝나지 않은 줄은 다음 줄과 잇는다."""
    out = []
    for line in lines:
        line = line.strip()
        if not line or re.fullmatch(r"[-–—\s]*\d+(\s*/\s*\d+)?[-–—\s]*", line):     # 빈 줄과 쪽 번호
            continue
        if out and len(out[-1]) >= 20 and not _ENDS.search(out[-1]) and not _STARTS.match(line):
            out[-1] += " " + line
        else:
            out.append(line)
    return out


def _excel(p):
    import mc_data
    sheets = mc_data._read(p, sheet=None, header=None)

    def text(v):
        if v is None or v != v:
            return ""
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        s = str(v)
        return s[:-9] if s.endswith(" 00:00:00") else s
    out = []
    for name, df in sheets.items():
        for row in df.astype(object).itertuples(index=False):
            cells = [text(v) for v in row]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                out.append(" | ".join(([f"[{name}]"] if len(sheets) > 1 else []) + cells))
    return out


# ---------------------------------------------------------------- 견주기

def _key(line):
    return re.sub(r"\s+", "", line)


def compare(old, new):
    """바뀐 곳 [(구분, 구, 신)] 과 띄어쓰기만 다른 줄 수."""
    a, b = [_key(x) for x in old], [_key(x) for x in new]
    rows, spaces = [], 0
    for kind, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if kind == "equal":
            spaces += sum(x != y for x, y in zip(old[i1:i2], new[j1:j2]))
        else:
            rows += _pair(old[i1:i2], new[j1:j2])
    return rows, spaces


def _pair(old, new):
    """통째로 바뀐 덩어리 안에서 비슷한 줄끼리 짝을 짓는다. 짝이 없는 줄은 삭제·추가다."""
    rows, gone, j = [], [], 0

    def flush(upto):
        nonlocal gone, j
        if gone:
            rows.append(("삭제", "\n".join(gone), ""))
        if upto > j:
            rows.append(("추가", "", "\n".join(new[j:upto])))
        gone, j = [], upto

    for line in old:
        best, at = 0.59, None       # 이만큼도 안 비슷하면 다른 줄이다
        for k in range(j, min(len(new), j + 200)):
            m = difflib.SequenceMatcher(None, line, new[k], autojunk=False)
            if m.real_quick_ratio() > best and m.quick_ratio() > best and m.ratio() > best:
                best, at = m.ratio(), k
        if at is not None:
            flush(at)
            rows.append(("변경", line, new[at]))
            j = at + 1
        else:
            gone.append(line)
    flush(len(new))
    return rows


def mark(old, new):
    """바뀐 낱말을 ** 로 감싼다."""
    a, b = re.findall(r"\s+|[^\s]+", old), re.findall(r"\s+|[^\s]+", new)
    out = ["", ""]
    for kind, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        pair = "".join(a[i1:i2]), "".join(b[j1:j2])
        same = _key(pair[0]) == _key(pair[1])
        for side, part in enumerate(pair):
            out[side] += part if same or not part.strip() else f"**{part.strip()}**" + (" " if part[-1].isspace() else "")
    return out


_OLD = re.compile(r"(^|[^가-힣])구([^가-힣]|$)|개정\s*전|변경\s*전|수정\s*전|이전|기존|원본|현행|\bold\b|before", re.I)
_NEW = re.compile(r"(^|[^가-힣])신([^가-힣]|$)|개정\s*후|변경\s*후|수정\s*후|개정안|수정본|최종|\bnew\b|after", re.I)


def order(first, second):
    """어느 쪽이 예전 문서인지 파일 이름으로 정한다. 알 수 없으면 준 차례대로. (구, 신, 까닭)"""
    x, y = Path(first).stem.replace("_", " "), Path(second).stem.replace("_", " ")
    for old, new, a, b in ((x, y, first, second), (y, x, second, first)):
        if (_OLD.search(old) and not _OLD.search(new)) or (_NEW.search(new) and not _NEW.search(old)):
            return a, b, "파일 이름"
    nx, ny = [[int(n) for n in re.findall(r"\d+", s)] for s in (x, y)]
    if nx and ny and nx != ny and re.sub(r"\d+", "", x) == re.sub(r"\d+", "", y):
        return (first, second, "파일 이름의 숫자") if nx < ny else (second, first, "파일 이름의 숫자")
    return first, second, "준 차례"


# ---------------------------------------------------------------- 내보내기

HEAD = ["번호", "구분", "구", "신"]


def save(rows, path, old, new):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.resolve() in (Path(old).resolve(), Path(new).resolve()):
        sys.exit("[오류] 원본과 같은 이름으로는 저장하지 않습니다.")
    table = [[str(n), *row] for n, row in enumerate(rows, 1)]
    title, names = "신·구 대조표", f"구: {Path(old).name} / 신: {Path(new).name}"
    ext = p.suffix.lower()
    if ext == ".docx":
        from docx import Document
        from docx.oxml.ns import qn
        from docx.shared import Mm, Pt
        doc = Document()
        page = doc.sections[0]
        page.page_width, page.page_height, page.left_margin, page.right_margin = Mm(210), Mm(297), Mm(20), Mm(20)
        style = doc.styles["Normal"]
        style.font.name, style.font.size = "맑은 고딕", Pt(10)
        style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "맑은 고딕")
        head = doc.add_paragraph().add_run(title)
        head.bold, head.font.size = True, Pt(16)
        doc.add_paragraph(names)
        t = doc.add_table(rows=1, cols=4, style="Table Grid")
        t.autofit = False
        for c, v in zip(t.rows[0].cells, HEAD):
            c.paragraphs[0].add_run(v).bold = True
        for row in table:
            cells = t.add_row().cells
            texts = row[:2] + (mark(*row[2:]) if row[1] == "변경" else row[2:])
            for c, v in zip(cells, texts):
                for k, piece in enumerate(v.split("**")):
                    c.paragraphs[0].add_run(piece).bold = k % 2 == 1
        for col, w in zip(t.columns, (12, 14, 72, 72)):
            col.width = Mm(w)
            for c in col.cells:
                c.width = Mm(w)
        doc.save(str(p))
    elif ext == ".xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font
        book = Workbook()
        ws = book.active
        ws.title = "신구대조표"
        ws.append([names])
        ws.append(HEAD)
        for c in ws[2]:
            c.font = Font(bold=True)
        for r, row in enumerate(table, 3):
            for k, v in enumerate(row, 1):
                cell = ws.cell(r, k)
                cell.value = int(v) if k == 1 else v
                if k > 1:
                    cell.data_type = "s"        # "=…" 로 시작하는 글이 수식이 되지 않게
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        for col, w in zip("ABCD", (7, 8, 60, 60)):
            ws.column_dimensions[col].width = w
        ws.freeze_panes = "A3"
        book.save(str(p))
    elif ext == ".hwpx":
        from hwpx import HwpxDocument
        doc = HwpxDocument.new()
        st = doc.styles
        st.ensure_font("맑은 고딕")
        big, body, bold = (st.ensure_run(bold=b, size=s, font="맑은 고딕") for b, s in ((True, 16), (False, 10), (True, 10)))
        doc.add_paragraph(title, char_pr_id_ref=big)
        doc.add_paragraph(names, char_pr_id_ref=body)
        t = doc.add_table(len(table) + 1, 4)
        t.set_column_widths([t.width * k // 100 for k in (8, 8, 42, 42)])
        for r, row in enumerate([HEAD] + table):
            for c, v in enumerate(row):
                t.cell(r, c).text = v.replace("\n", " / ")
                for run in t.cell(r, c).paragraphs[0].runs:
                    run.char_pr_id_ref = body if r else bold
        doc.save(str(p))
    else:
        sys.exit("[오류] --save 는 .docx, .xlsx, .hwpx 로 저장할 수 있습니다.")
    print(f"저장: {p.resolve()}")


def show(rows):
    def cell(s):
        s = s.replace("\n", " / ").replace("|", "\\|")
        if len(s) <= CELL:
            return s
        at = max(0, s.find("**") - 80)      # 긴 문단은 바뀐 낱말이 보이게 자른다
        s = ("… " if at else "") + s[at:at + CELL] + " …(줄임)"
        return s + "**" if s.count("**") % 2 else s
    print("\n| " + " | ".join(HEAD) + " |\n|---|---|---|---|")
    for n, (kind, a, b) in enumerate(rows[:SHOWN], 1):
        if kind == "변경":
            a, b = mark(a, b)
        print(f"| {n} | {kind} | {cell(a) or '(없음)'} | {cell(b) or '(없음)'} |")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mc_compare", description="두 문서의 신·구 대조표")
    ap.add_argument("old", help="예전 문서")
    ap.add_argument("new", help="새 문서")
    ap.add_argument("--save", help="대조표를 저장할 파일 (.docx .xlsx .hwpx)")
    ap.add_argument("--as-given", action="store_true", help="파일 이름을 보지 않고 준 차례대로 구, 신으로 본다")
    a = ap.parse_args(argv)
    a.old, a.new = a.old.strip("\"'"), a.new.strip("\"'")       # cmd 로 실행되면 따옴표가 글자 그대로 붙어 온다
    a.save = a.save and a.save.strip("\"'")
    old, new, why = (a.old, a.new, "준 차례") if a.as_given else order(a.old, a.new)
    rows, spaces = compare(lines_of(old), lines_of(new))
    print(f"구: {Path(old).name}\n신: {Path(new).name}   ({why}로 정함)")
    counts = {k: sum(r[0] == k for r in rows) for k in ("변경", "삭제", "추가")}
    print(f"바뀐 곳: 모두 {len(rows)}곳 (" + ", ".join(f"{k} {n}" for k, n in counts.items()) + ")")
    if spaces and ".pdf" not in (Path(old).suffix.lower(), Path(new).suffix.lower()):     # PDF 는 줄이 잘린 자리마다 다르다
        print(f"띄어쓰기만 다른 줄 {spaces}개는 세지 않았습니다.")
    if rows:
        show(rows)
    if len(rows) > SHOWN:
        print(f"\n[알림] 바뀐 곳이 많아 앞 {SHOWN}곳만 보였습니다. 전체는 저장한 파일에 있습니다.")
        a.save = a.save or "generated/신구대조표.xlsx"
    if a.save and rows:
        save(rows, a.save, old, new)


if __name__ == "__main__":
    main()
