"""config/ 의 파이썬 도구(mc_data.py, media-mcp.py)와 설치 스크립트의 라이브러리 목록 확인. CI 와 PC 에서: python -m unittest discover -s tests"""
import contextlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def quiet(fn, *args, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*args, **kw)
    return result, out.getvalue()


class Data(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mc = load("mc_data", ROOT / "config/skills/data-analysis/mc_data.py")
        import pandas
        cls.pd = pandas

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def file(self, name, text, encoding="cp949"):
        path = Path(self.dir.name) / name
        path.write_bytes(text.encode(encoding))
        return path

    def test_total_rows(self):
        yes = ["합계", "소 계", "계", "총합계", "총 합계", "서울 소계", "서울소계", "1분기 합계", "합계(천원)", "총계 (단위: 원)", "소계:", "Total", "Seoul Total"]
        no = ["서울", "부산 통계", "회계", "통계", "복합계", "시계", "계약", "합계 검토", "합계구역", None, ""]
        mask = self.mc.total_rows(self.pd.DataFrame({"구분": yes + no}))
        self.assertEqual(list(mask), [True] * len(yes) + [False] * len(no))

    def test_note_column_keeps_rows(self):
        df = self.pd.DataFrame({"지역": ["서울", "합계"], "비고": ["부가세 포함 합계", None], "금액": [1, 1]})
        self.assertEqual(list(self.mc.total_rows(df)), [False, True])

    def test_drop_total_rows_names_them(self):
        df = self.pd.DataFrame({"구분": ["서울", "서울 소계", "합계"], "금액": [5, 5, 5]})
        left, said = quiet(self.mc.drop_total_rows, df)
        self.assertEqual(left["금액"].sum(), 5)
        self.assertIn("서울 소계, 합계", said)

    def test_check_total(self):
        cases = [
            (1000, 1000, True), (1000, 1001, False), (12.5, 12.8, False), (3.2, 3.6, False), (12, 12.3, False),
            (0.3, 0.1 + 0.2, True), (12.3, 12.3456, True), (1234567, 1234566.7, True), (float("nan"), 1, False),
            (1_000_000_000_000, 1_000_000_000_500, False),
        ]
        for expected, actual, same in cases:
            with self.subTest(expected=expected, actual=actual):
                self.assertEqual(quiet(self.mc.check_total, "x", expected, actual)[0], same)
        self.assertIn("원본 12.5 / 결과 12.8", quiet(self.mc.check_total, "x", 12.5, 12.8)[1])
        self.assertTrue(quiet(self.mc.check_total, "x", 12, 12.3, tolerance=0.5)[0])

    def test_html_named_xls(self):
        html = ('<html><body><table><tr><td>매출 현황</td></tr></table><table><tr><th>코드</th><th>지역</th><th>금액</th></tr>'
                "<tr><td>00123</td><td>서울</td><td>1,200</td></tr><tr><td>00124</td><td>부산</td><td>(300)</td></tr></table></body></html>")
        path = self.file("erp.xls", html)
        df, _ = quiet(self.mc.read, path)
        self.assertEqual(list(df.columns), ["코드", "지역", "금액"])
        self.assertEqual(list(df["코드"]), ["00123", "00124"])
        self.assertEqual(df["금액"].sum(), 900)
        self.assertEqual(list(quiet(self.mc.read, path, usecols=["지역"], nrows=1)[0]["지역"]), ["서울"])
        self.assertEqual(list(quiet(self.mc.read, path, sheet=None)[0]), ["표1"])
        self.assertIn("서울", quiet(self.mc.preview, path)[1])

    def test_text_named_xls(self):
        df, _ = quiet(self.mc.read, self.file("tab.xls", "지역\t금액\n서울\t1200\n부산\t300\n"))
        self.assertEqual(df["금액"].sum(), 1500)
        sheets, _ = quiet(self.mc.read, self.file("tab2.xls", "지역\t금액\n서울\t1200\n"), sheet=None)
        self.assertEqual(list(sheets), ["Sheet1"])

    def test_read_makes_money_numbers_and_keeps_codes(self):
        path = self.file("a.csv", '코드,금액,비고,지역번호,건수\n00123,"1,200","1,2",02,3\n00124,"(300)","3,4",031,\n01010,△50,,02,5\n')
        df, _ = quiet(self.mc.read, path)
        self.assertEqual(list(df["코드"]), ["00123", "00124", "01010"])
        self.assertEqual(list(df["금액"]), [1200, -300, -50])
        self.assertEqual(list(df["비고"])[:2], ["1,2", "3,4"])
        self.assertEqual(list(df["지역번호"]), ["02", "031", "02"])
        self.assertEqual(df["건수"].sum(), 8)

    def test_script_is_told_about_other_sheets(self):
        # 단가가 둘째 시트에 있는 파일을 첫 시트만 읽고 "단가 열이 없다"고 답한 일이 있다
        with tempfile.TemporaryDirectory() as d:
            two, one = Path(d, "주문.xlsx"), Path(d, "하나.xlsx")
            with self.pd.ExcelWriter(two) as w:
                self.pd.DataFrame({"품목코드": ["A"], "수량": [2]}).to_excel(w, sheet_name="주문", index=False)
                self.pd.DataFrame({"품목코드": ["A"], "단가": [100]}).to_excel(w, sheet_name="품목표", index=False)
            self.pd.DataFrame({"수량": [2]}).to_excel(one, index=False)

            def run(code):
                return subprocess.run([sys.executable, "-c", "import mc_data as mc\n" + code], capture_output=True, text=True,
                                      encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1",
                                      "PYTHONPATH": str(ROOT / "config/skills/data-analysis")}).stdout
            first = run(f"mc.read({str(two)!r})")
            self.assertIn("'품목표' (열: 품목코드, 단가)", first)
            self.assertIn("지금 읽은 것은 '주문'", first)
            self.assertIn("'주문' (열: 품목코드, 수량)", run(f"mc.read({str(two)!r}, sheet='품목표')"))
            self.assertEqual(run(f"mc.read({str(two)!r}, sheet=None)"), "")
            self.assertEqual(run(f"mc.read({str(one)!r})"), "")

    def test_chart_of_text_values_is_refused(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        for draw in (lambda ax: ax.bar(["서울", "부산"], ["551,00040,000", "323,000"]), lambda ax: ax.barh(["서울", "부산"], ["551", "323"])):
            fig, ax = plt.subplots()
            draw(ax)
            with self.assertRaisesRegex(ValueError, "글자입니다"):
                self.mc.save_chart(fig, Path(self.dir.name) / "x.png")
        fig, ax = plt.subplots(figsize=(6, 3))
        ax.plot([f"2026-{m:02}" for m in range(1, 13)], [m * 1_000_000 for m in range(12)])
        path, _ = quiet(self.mc.save_chart, fig, Path(self.dir.name) / "y.png")
        self.assertTrue(path.is_file())
        self.assertEqual(ax.get_xticklabels()[0].get_rotation(), 45)   # 겹치던 달 이름은 기울인다
        self.assertEqual(ax.yaxis.get_major_formatter()(12_000_000), "12,000,000")

    def test_chart_of_rows_not_added_up_is_refused(self):
        # 월별 매출을 물었는데 첫 숫자 열(수량)을 200행 그대로 꺾은선으로 그린 일이 있다
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        days = list(self.pd.to_datetime([f"2026-01-{d:02}" for d in range(1, 11)] * 2))
        for draw in (lambda ax: ax.plot(sorted(days), range(20)), lambda ax: ax.bar(["서울", "부산", "서울"], [1, 2, 3]),
                     lambda ax: ax.barh(["서울", "부산", "서울"], [1, 2, 3])):
            fig, ax = plt.subplots()
            draw(ax)
            with self.assertRaisesRegex(ValueError, "합치지 않은 원본 행"):
                self.mc.save_chart(fig, Path(self.dir.name) / "x.png")
        for draw in (lambda ax: [ax.bar(["서울", "부산"], [1, 2]), ax.bar(["서울", "부산"], [3, 4], bottom=[1, 2])],
                     lambda ax: [ax.plot(days[:10], range(10)), ax.plot(days[:10], range(10)), ax.axvline(days[3])],
                     lambda ax: ax.plot(days, range(20), "o", linestyle="None"), lambda ax: ax.hist([1, 1, 2, 3, 3, 3]),
                     lambda ax: ax.pie([1, 2, 3])):
            fig, ax = plt.subplots()
            draw(ax)
            quiet(self.mc.save_chart, fig, Path(self.dir.name) / "y.png")
        plt.close("all")

    def test_show_keeps_the_numbers_readable(self):
        df = self.pd.DataFrame({"코드": ["00123", "00124"], "연도": [2026, 2026], "금액": [17556000, -300], "비율": [12.5, None]})
        _, said = quiet(self.mc.show, df)
        self.assertEqual(said.splitlines(), ["| 코드 | 연도 | 금액 | 비율 |", "|---|---|---|---|", "| 00123 | 2026 | 17,556,000 | 12.5 |", "| 00124 | 2026 | -300 |  |"])

    def test_save_prints_what_it_saved_once(self):
        df = self.pd.DataFrame({"코드": ["00123"], "금액": [2697000]})
        _, said = quiet(self.mc.save, df, Path(self.dir.name) / "a.xlsx")
        self.assertIn("| 00123 | 2,697,000 |", said)
        _, said = quiet(self.mc.save, df, Path(self.dir.name) / "a.csv")
        self.assertNotIn("00123", said)   # 방금 출력한 표는 또 출력하지 않는다
        _, said = quiet(self.mc.save, self.pd.DataFrame({"n": range(1000)}), Path(self.dir.name) / "b.csv")
        self.assertIn("모두 1,000줄 가운데 앞 20줄", said)

    def test_save_puts_a_real_chart_in_the_workbook(self):
        from openpyxl import load_workbook
        df = self.pd.DataFrame({"지역": ["서울", "부산", "합계"], "금액": [10, 20, 30]})
        for kind in ("bar", "line", "pie"):
            path = Path(self.dir.name) / f"{kind}.xlsx"
            quiet(self.mc.save, df, path, chart=kind)
            sheet = load_workbook(path).active
            self.assertEqual([c.value for c in sheet["B"]], ["금액", 10, 20, 30])
            self.assertEqual(len(sheet._charts), 1)
            self.assertEqual(sheet._charts[0].series[0].val.numRef.f, "'Sheet1'!$B$2:$B$3")   # 합계 행은 빠진다
        _, said = quiet(self.mc.save, self.pd.DataFrame({"a": ["x"]}), Path(self.dir.name) / "n.xlsx", chart="bar")
        self.assertIn("차트를 넣지 못했습니다", said)

    def test_duckdb_folder_with_an_apostrophe(self):
        folder = Path(self.dir.name) / "O'Brien 홍"
        (folder / "duckdb_extensions").mkdir(parents=True)
        connection = mock.MagicMock()
        with mock.patch.dict(sys.modules, {"duckdb": mock.MagicMock(connect=lambda path: connection)}), mock.patch.object(self.mc, "_runtime_dir", return_value=folder):
            self.mc.duckdb_connect()
        self.assertIn("O''Brien 홍/duckdb_extensions'", connection.execute.call_args_list[0].args[0])

    def test_real_xlsx_and_broken_file(self):
        path = Path(self.dir.name) / "a.xlsx"
        self.pd.DataFrame({"지역": ["서울"], "금액": [7]}).to_excel(path, index=False)
        self.assertEqual(self.mc.read(path)["금액"].sum(), 7)
        broken = Path(self.dir.name) / "b.xls"
        broken.write_bytes(b"\x01\x02\x00\x03" * 50)
        with self.assertRaises(Exception):
            quiet(self.mc.read, broken)


class Compare(unittest.TestCase):
    OLD = ["제1조(목적) 이 규정은 사용료를 정한다.", "제2조(사용료) 야적장 사용료는 월 1,250원으로 한다.", "제3조(비밀) 비밀을 지킨다.", "제4조(시행) 바로 시행한다."]
    NEW = ["제1조(목적) 이 규정은  사용료를 정한다.", "제2조(사용료) 야적장 사용료는 월 1,380원으로 한다.", "제4조(시행) 바로 시행한다.", "제5조(납부) 전자 납부를 할 수 있다."]

    @classmethod
    def setUpClass(cls):
        cls.mc = load("mc_compare", ROOT / "config/skills/data-analysis/mc_compare.py")
        load("mc_data", ROOT / "config/skills/data-analysis/mc_data.py")

    def test_finds_every_change(self):
        rows, spaces = self.mc.compare(self.OLD, self.NEW)
        self.assertEqual([r[0] for r in rows], ["변경", "삭제", "추가"])
        self.assertEqual(spaces, 1)
        self.assertEqual(self.mc.mark(*rows[0][1:])[1], "제2조(사용료) 야적장 사용료는 월 **1,380원으로** 한다.")

    def test_old_and_new_by_file_name(self):
        for a, b in (("규정_2025.hwpx", "규정_2026.hwpx"), ("규정(구).docx", "규정(신).docx"), ("안_개정전.pdf", "안_개정후.pdf"), ("보고서.docx", "보고서_최종.docx")):
            self.assertEqual(self.mc.order(a, b)[:2], (a, b))
            self.assertEqual(self.mc.order(b, a)[:2], (a, b))
        self.assertEqual(self.mc.order("신규계약.docx", "구매계약.docx"), ("신규계약.docx", "구매계약.docx", "준 차례"))

    def test_pdf_lines_cut_at_the_page_width(self):
        text = ["2. 사용 신청 기준: 신청일부터 11일 안에 처리하고 결과를 서면으로 알린", "다.", "- 1 -", "제3조(비밀) 비밀을 지킨다."]
        self.assertEqual(self.mc._join(text), [text[0] + " 다.", text[3]])

    def test_documents_and_saved_tables(self):
        from docx import Document
        from hwpx import HwpxDocument
        with tempfile.TemporaryDirectory() as d:
            old, new = Path(d, "규정_2025.docx"), Path(d, "규정_2026.hwpx")
            doc = Document()
            for line in self.OLD:
                doc.add_paragraph(line)
            t = doc.add_table(1, 2)
            t.cell(0, 0).text, t.cell(0, 1).text = "창고", "1,800"
            doc.save(old)
            doc = HwpxDocument.new()
            for line in self.NEW:
                doc.add_paragraph(line)
            t = doc.add_table(1, 2)
            t.cell(0, 0).text, t.cell(0, 1).text = "창고", "1,950"
            doc.save(str(new))
            for ext in ("docx", "xlsx", "hwpx"):
                out = Path(d, "generated", "대조표." + ext)
                _, said = quiet(self.mc.main, [f'"{new}"', str(old), "--save", str(out)])
                self.assertIn("바뀐 곳: 모두 4곳 (변경 2, 삭제 1, 추가 1)", said)
                self.assertIn("창고 \\| **1,800** | 창고 \\| **1,950**", said)
                self.assertTrue(any("1,380원으로 한다." in line for line in self.mc.lines_of(out)), ext)


class Media(unittest.TestCase):
    def setUp(self):
        self.media = load("media_mcp", ROOT / "config/mcp/media-mcp.py")

    def test_asks_again_after_a_failure(self):
        reply = {"data": [{"model_name": "flux1-schnell", "model_info": {"mode": "image_generation"}}]}
        with mock.patch.object(self.media, "gateway", side_effect=[RuntimeError("연결 안 됨"), {"data": []}, reply]) as gateway:
            with self.assertRaisesRegex(RuntimeError, "목록을 읽지 못해.*연결 안 됨"):
                self.media.model(None, "이미지")
            with self.assertRaisesRegex(RuntimeError, "정해지지 않았습니다"):
                self.media.model(None, "이미지")
            self.assertEqual(self.media.model(None, "이미지"), "flux1-schnell")
            self.assertEqual(self.media.model(None, "이미지"), "flux1-schnell")
            self.assertEqual(gateway.call_count, 3)

    def test_download_goes_direct_first(self):
        res = mock.MagicMock()
        res.__enter__.return_value.read.return_value = b"png"
        with mock.patch.object(self.media.DIRECT, "open", return_value=res), mock.patch("urllib.request.urlopen") as proxied:
            self.assertEqual(self.media.download("http://10.0.0.1/a.png"), b"png")
            proxied.assert_not_called()
        with mock.patch.object(self.media.DIRECT, "open", side_effect=urllib.error.URLError("x")), mock.patch("urllib.request.urlopen", return_value=res):
            self.assertEqual(self.media.download("http://example.com/a.png"), b"png")


    def test_image_tool_refuses_data_charts(self):
        refused = [
            "Line chart showing monthly sales from 매출.csv, months on x-axis", "bar graph of revenue by region", "월별 매출 추이 그래프",
            "거래처별 원형 차트를 그려줘", "A clean histogram", "sales.xlsx 를 보기 좋은 그림으로",
        ]
        fine = ["a cat on a sofa", "회사 로고, 파란색", "graphic design poster", "office worker pointing at a whiteboard", "선 그림 고양이", "plot twist movie poster"]
        with mock.patch.object(self.media, "gateway", return_value={"data": [{"b64_json": "aGk="}]}), mock.patch.object(self.media, "IMAGE_MODEL", "flux"), tempfile.TemporaryDirectory() as folder:
            for prompt in refused:
                with self.subTest(prompt), self.assertRaisesRegex(RuntimeError, "mc-python"):
                    self.media.call("generate_image", {"prompt": prompt, "output_dir": folder})
            for prompt in fine:
                with self.subTest(prompt):
                    self.assertIn("저장했습니다", self.media.call("generate_image", {"prompt": prompt, "output_dir": folder}))
            poster = {"prompt": "a manager next to a wall with a bar chart", "output_dir": folder}
            self.assertIn("저장했습니다", self.media.call("generate_image", {**poster, "decorative_chart": True}))
            with self.assertRaises(RuntimeError):
                self.media.call("generate_image", {"prompt": "chart from a.csv", "output_dir": folder, "decorative_chart": True})


class Startup(unittest.TestCase):
    """runtime/sitecustomize.py: mc-python 이 켜질 때 하는 일. 새 파이썬을 띄워 본다."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = Path(self.dir.name)
        (self.home / "site").mkdir()
        (self.home / "fonts").mkdir()
        shutil.copy(ROOT / "runtime/sitecustomize.py", self.home / "site")
        skills = self.home / "config/opencode/skills/data-analysis"
        skills.mkdir(parents=True)
        shutil.copy(ROOT / "config/skills/data-analysis/mc_data.py", skills)

    def run_script(self, code, **env):
        script = self.home / "s.py"
        script.write_text(code, encoding="utf-8")
        settings = {"PYTHONPATH": str(self.home / "site"), "XDG_CONFIG_HOME": str(self.home / "config"), "MULTICODE_FONTS": str(self.home / "fonts"),
                    "PYTHONUTF8": "1", "MPLBACKEND": "Agg", "MPLCONFIGDIR": str(self.home / "mpl"), "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, str(script)], cwd=self.home, env={**os.environ, **settings, **env}, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout, done.stderr

    def test_plain_pandas_is_told_about_totals_and_text_numbers(self):
        (self.home / "매출.csv").write_bytes('지역,금액\n서울,"1,000"\n부산,"(2,000)"\n서울 소계,"1,000"\n'.encode("cp949"))
        out, err = self.run_script("import pandas as pd\nprint(len(pd.read_csv('매출.csv')))")
        self.assertEqual(out.strip(), "3")   # 값은 그대로
        for part in ("encoding='cp949'", "mc.to_number(df['금액'])", "(2,000) 은 음수", "mc.drop_total_rows(df)", "서울 소계"):
            self.assertIn(part, err)
        out, err = self.run_script("import mc_data as mc\nmc.read('매출.csv'); print('끝')")
        self.assertNotIn("[알림]", err)   # mc_data 안에서 부른 pandas 에는 알리지 않는다
        self.assertRegex(out, "끝\n.알림. 매출.csv 에 소계·합계 행이 있는데 빼지 않았습니다 .서울 소계")   # 안 빼고 끝나면 마지막에 알린다
        out, _ = self.run_script("import mc_data as mc\nmc.preview('매출.csv'); mc.drop_total_rows(mc.read('매출.csv'))")
        self.assertNotIn("빼지 않았습니다", out)
        with self.assertRaises(AssertionError):   # 끄면 원래대로 오류
            self.run_script("import pandas as pd\npd.read_csv('매출.csv')", MC_PYTHON_PLAIN="1")

    def test_glued_numbers_are_not_saved(self):
        (self.home / "매출.csv").write_text('지역,금액\n서울,"551,000"\n서울,"40,000"\n서울,"(2,000)"\n', encoding="utf-8")
        out, err = self.run_script(
            "import pandas as pd, mc_data as mc, os\n"
            "r = pd.read_csv('매출.csv').groupby('지역', as_index=False)['금액'].sum()\n"
            "for save in (lambda: r.to_excel('a.xlsx'), lambda: r.to_csv('a.csv'), lambda: mc.save(r, 'a.xlsx')):\n"
            "    try: save()\n"
            "    except ValueError as e: print(e)\n"
            "print(os.path.exists('a.xlsx'), os.path.exists('a.csv'), os.path.exists('generated/a.xlsx'))\n"
            "pd.DataFrame({'번호': ['1234567890123456'], '메모': ['1,200,300'], '큰돈': ['1,234,567,890,123']}).to_csv('ok.csv')")
        self.assertEqual(out.count("글자로 이어 붙었습니다"), 3)
        self.assertIn("False False False", out)
        self.assertTrue((self.home / "ok.csv").is_file())
        self.assertIn('mc.drop_total_rows(mc.read("매출.csv"))', err)

    def test_plain_table_stays_quiet(self):
        (self.home / "a.csv").write_text("name,n\nx,1\ny,2\n", encoding="utf-8")
        _, err = self.run_script("import pandas as pd\npd.read_csv('a.csv')")
        self.assertEqual(err, "")

    def test_fake_xls_and_other_sheets(self):
        rows = "<tr><td>00123</td><td>1,000</td></tr><tr><td>00124</td><td>(300)</td></tr>"
        (self.home / "erp.xls").write_bytes(f"<html><table><tr><th>코드</th><th>금액</th></tr>{rows}</table></html>".encode("cp949"))
        out, err = self.run_script(
            "import pandas as pd, openpyxl\ndf = pd.read_excel('erp.xls')\nprint(df['금액'].sum(), df['코드'][0])\n"
            "pd.read_html('erp.xls', encoding='cp949')\n"
            "with pd.ExcelWriter('b.xlsx') as w: df.to_excel(w, sheet_name='주문'); df.to_excel(w, sheet_name='품목 & 단가')\n"
            "openpyxl.load_workbook('b.xlsx')\npd.read_excel('b.xlsx')"
        )
        self.assertIn("700 00123", out)
        self.assertIn("앞의 0", err)
        self.assertEqual(err.count("시트가 2개 있습니다: 주문, 품목 & 단가"), 1)

    def test_plain_savefig_gets_the_same_chart_checks(self):
        (self.home / "매출.csv").write_text("지역,수량,금액\n서울,1,20000000\n부산,2,30000000\n서울,3,40000000\n", encoding="utf-8")
        out, _ = self.run_script(
            "import mc_data as mc, matplotlib.pyplot as plt\ndf = mc.read('매출.csv')\n"
            "for save in (lambda f: f.savefig('a.png'), lambda f: plt.savefig('a.png')):\n"
            "    fig, ax = plt.subplots(); ax.bar(df['지역'], df['수량'])\n"
            "    try: save(fig)\n"
            "    except ValueError as e: print(e)\n"
            "t = df.groupby('지역', as_index=False)['금액'].sum()\n"
            "fig, ax = plt.subplots(); ax.bar(t['지역'], t['금액']); fig.subplots_adjust(left=0.01); fig.savefig('b.png')\n"
            "print('왼쪽', plt.imread('b.png')[:, :3, :3].min())\n"
            "print(ax.yaxis.get_major_formatter()(12_000_000))")
        self.assertEqual(out.count("매출.csv: 지역, 수량, 금액"), 2)
        self.assertFalse((self.home / "a.png").exists())
        self.assertTrue((self.home / "b.png").is_file())
        self.assertIn("12,000,000", out)
        self.assertIn("왼쪽 1.0", out)   # 길어진 눈금 글자가 왼쪽 끝에서 잘리지 않는다

    def test_missing_file_still_fails_as_usual(self):
        out, _ = self.run_script("import pandas as pd\nfor f in (pd.read_csv, pd.read_excel):\n    try: f('none.xlsx')\n    except FileNotFoundError: print('ok')")
        self.assertEqual(out.split(), ["ok", "ok"])

    def test_bundled_font_backs_up_any_font(self):
        import matplotlib
        shutil.copy(Path(matplotlib.get_data_path()) / "fonts/ttf/STIXGeneral.ttf", self.home / "fonts")
        out, _ = self.run_script(
            "import matplotlib.pyplot as plt, seaborn as sns\nfrom matplotlib import font_manager as fm\n"
            "print(plt.rcParams['font.sans-serif'][0])\n"
            "sns.set_theme()\nprint([p.path if hasattr(p, 'path') else str(p) for p in fm.fontManager._find_fonts_by_props(fm.FontProperties())][-1])\n"
            "fig, ax = plt.subplots(); ax.set_title('x'); fig.savefig('a.png'); fig.savefig('a.pdf'); fig.savefig('a.svg')"
        )
        first, last = out.split("\n")[:2]
        self.assertEqual(first, "STIXGeneral")
        self.assertIn("STIXGeneral", last)


class Installer(unittest.TestCase):
    def test_python_libraries_match_the_runtime(self):
        lines = (ROOT / "runtime/requirements.txt").read_text(encoding="utf-8").splitlines()
        runtime = {line.split("==")[0].strip() for line in lines if "==" in line and not line.startswith("#")} - {"pip"}
        script = (ROOT / "install-python.ps1").read_text(encoding="utf-8-sig")
        listed = set()
        for body in re.findall(r"^\$(?:More)?Libs\s*=\s*@\(([^)]*)\)", script, re.M):
            listed |= set(re.findall(r"'([^']+)'", body))
        self.assertEqual(listed, runtime)


if __name__ == "__main__":
    unittest.main()
