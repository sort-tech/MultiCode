---
name: office-xlsx
description: 엑셀(.xlsx) 파일을 읽어 정리·집계하거나, 서식 있는 새 엑셀 표를 만들 때 사용. openpyxl / pandas 로 작업한다. 큰 CSV·데이터 분석은 data-analysis 스킬.
---

# 엑셀 읽기 / 집계 / 만들기

- 계산은 머릿속으로 하지 말고 반드시 파이썬으로 실제 실행해서 숫자를 얻는다.
- 스크립트는 `generated/` 에 저장하고 `mc-python 경로` 로 실행한다.
- 라이브러리는 mc-python 에 들어 있다. `mc-python` 명령이 없다고 나오면 사용자에게 MoruDesk 설치(install.cmd)를 다시 실행하라고 안내한다.
- CSV 이거나 파일이 크면(수만 행 이상, 10MB 이상) data-analysis 스킬의 방법을 따른다.
- 스캔 PDF·그림을 read_image 로 읽어 생긴 `generated/<그림 이름>.md` 의 표는 직접 해석하지 말고 data-analysis 의 `mc.from_markdown(".md 경로")` 로 읽는다 (read_image 결과에 붙은 코드를 그대로 쓴다). 구분선·합계 행·`(30,000)`·`△5,000` 음수를 알아서 처리한다.

## 읽고 요약
```python
import mc_data as mc
mc.preview("파일.xlsx")   # 모든 시트의 열 이름과 앞 5줄 (CSV, 확장자만 .xls 인 파일도)
```

## 집계해서 새 파일로 저장
```python
import mc_data as mc
import pandas as pd
from pathlib import Path
df = mc.drop_total_rows(mc.clean_columns(mc.read("파일.xlsx")))   # 다른 시트: mc.read(경로, sheet="시트명")
df["금액"] = mc.to_number(df["금액"])
summary = df.groupby("부서")["금액"].agg(["count", "sum", "mean"]).reset_index()
Path("generated").mkdir(exist_ok=True)
with pd.ExcelWriter("generated/집계결과.xlsx") as w:
    df.to_excel(w, sheet_name="원본", index=False)
    summary.to_excel(w, sheet_name="집계", index=False)
```

## 서식이 필요한 새 표
openpyxl 로 머리글 굵게(`Font(bold=True)`), 열 너비(`ws.column_dimensions['A'].width = 20`), 숫자 형식(`cell.number_format = '#,##0'`)을 지정한다.
원본은 덮어쓰지 말고 `generated/` 에 저장한 뒤 경로와 핵심 숫자를 알려준다.

## 엑셀 안에 차트
표 하나와 차트면 한 줄로 된다(합계 행은 차트에서 빠진다): `mc.save(summary, "집계결과.xlsx", chart="bar")` — `"line"`, `"pie"` 도 된다.
시트가 여럿이거나 모양을 직접 정할 때만 openpyxl 로 만든다:
```python
from openpyxl import load_workbook
from openpyxl.chart import BarChart, Reference
wb = load_workbook("generated/집계결과.xlsx"); ws = wb["집계"]
n = ws.max_row                      # 맨 아래에 합계 행을 넣었다면 n - 1 (차트 범위에 합계 행을 넣지 않는다)
chart = BarChart(); chart.title = "부서별 금액"
chart.add_data(Reference(ws, min_col=3, min_row=1, max_row=n), titles_from_data=True)   # 3번째 열 = sum
chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=n))
ws.add_chart(chart, "F2"); wb.save("generated/집계결과.xlsx")
```
