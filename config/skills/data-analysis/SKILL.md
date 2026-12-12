---
name: data-analysis
description: CSV·TSV·엑셀·JSON·parquet 데이터 파일을 읽어 집계·필터·비교·통계(검정·회귀)·예측·군집·그래프·대시보드를 만들 때 사용. 파일이 커서(수만 행 이상, 수 MB 이상) 통째로 읽을 수 없을 때도. 파이썬(pandas / duckdb)과 공용 함수 mc_data 로 처리한다.
---

# 데이터 분석

핵심: **파일을 통째로 읽지 않는다.** 구조만 보고 → 코드로 처리하고 → 결과만 읽는다.
숫자는 반드시 코드를 실행해서 얻는다. 눈으로 세거나 짐작하지 않는다.

## 순서
1. **구조 확인** — `mc.preview(경로)` 로 크기·인코딩·열·앞 5줄·행 수만 본다. 파일 전체를 읽기 도구로 열지 않는다.
2. **할 일 정리** — 원하는 결과(무엇으로 묶어 무엇을 합/평균/개수 낼지)를 한 줄로 정리한다. 애매하면 가장 그럴듯하게 정하고 그렇게 했다고 말한다.
3. **코드 작성·실행** — `generated/분석.py` 에 저장하고 `mc-python generated/분석.py` 로 실행한다. 요약 표(수십 줄 이하)만 `print` 한다.
4. **검산** — 원본 합계와 결과 합계를 `mc.check_total` 로 비교한다. "불일치" 가 나오면 원인을 찾아 고친 뒤 다시 실행한다.
5. **저장** — 표는 `mc.save(df, "이름.xlsx")`(또는 .csv), 그래프는 PNG, 대시보드는 HTML 로 `generated/` 에 저장한다.
6. **보고** — 핵심 숫자 3~5개, 저장한 파일 경로, 계산 방법(무엇으로 묶었는지, 빼거나 비운 값을 어떻게 했는지)을 쉬운 말로 알려준다.

실패하면 오류를 읽고 고쳐서 다시 실행한다. 원본 파일은 고치지 않는다.

## 공용 함수 mc_data (먼저 이것을 쓴다)
모든 분석 스크립트 맨 위:
```python
import mc_data as mc
import pandas as pd
```
`No module named 'mc_data'` 가 나오면(예전 mc-python) 그 앞에 두 줄을 더 넣는다:
```python
import sys, os
sys.path.insert(0, os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "opencode", "skills", "data-analysis"))
```
실행 결과에 `[알림]` 이 나오면(글자로 된 숫자, 소계 행, 안 읽은 시트) 그 말대로 고쳐 다시 실행한다.

| 할 일 | 함수 |
|---|---|
| 파일 구조 보기 | `mc.preview(path)` |
| 읽기 (CSV 인코딩·구분자 자동, 빠른 pyarrow / 엑셀은 calamine) | `df = mc.read(path)` · 엑셀 시트: `mc.read(path, sheet="시트명")` · 모든 시트: `sheet=None` · 제목 줄이 있으면 `header=2` |
| 열 이름 공백 정리 | `df = mc.clean_columns(df)` |
| 글자 숫자 → 숫자 (`1,200` `￦1,200` `1,200원` `(1,200)`·`△1,200`=음수, `-`=빈 값) | `df["금액"] = mc.to_number(df["금액"])` |
| 마크다운 표 → 표 (read_image 가 저장한 `.md`, 숫자 열은 숫자로) | `df = mc.from_markdown("generated/스캔_1쪽.md")` |
| 날짜 (`2026.01.05` `20260105` `2026/1/5`) | `df["일자"] = mc.to_date(df["일자"])` |
| 소계·합계·총계 행 빼기 (안 빼면 두 번 더해짐) | `df = mc.drop_total_rows(df)` |
| 엑셀 병합 셀 채우기 | `df = mc.fill_merged(df, ["지역", "부서"])` |
| 검산 | `mc.check_total("매출", 원본합계, 결과합계)` |
| 결과 표 출력 (마크다운, 천 단위 쉼표. 답에 그대로 옮긴다) | `mc.show(df)` |
| 저장 (CSV 는 엑셀에서 안 깨지는 utf-8-sig) | `mc.save(df, "결과.xlsx")` · 엑셀 안에 차트까지: `mc.save(df, "결과.xlsx", chart="bar")` (`"line"`, `"pie"`) |
| 금액 표시 (`12.3억`, `4,560만`) | `mc.krw(값)` · 그래프 축: `mc.krw_axis(ax)` |
| 그래프 준비 (한글 글꼴·모양) | `mc.chart_style()` → 그린 뒤 `mc.save_chart(fig, "이름.png")` |
| 대화형 HTML 차트 | `mc.save_html(plotly그림, "이름.html", title="...")` |
| 큰 파일 SQL (CP949 도 변환 없이) | `con = mc.duckdb_connect()` · `FROM {mc.csv_sql(path)}` |

## 크기에 따라
| 파일 | 방법 |
|---|---|
| 약 500MB 이하 | `mc.read` + pandas |
| 그보다 크거나, 여러 파일을 합치거나, SQL 이 편할 때 | duckdb (메모리에 다 올리지 않음) |

## pandas 로 집계 (예)
```python
df = mc.clean_columns(mc.read(r"C:\자료\매출.csv"))
df = mc.drop_total_rows(df)
df["금액"] = mc.to_number(df["금액"])
df["일자"] = mc.to_date(df["일자"])

summary = (df.groupby("부서", as_index=False)
             .agg(건수=("금액", "count"), 합계=("금액", "sum"), 평균=("금액", "mean"))
             .sort_values("합계", ascending=False))
print(summary.head(20).to_string(index=False))
mc.check_total("금액", df["금액"].sum(), summary["합계"].sum())
mc.save(summary, "부서별_집계.xlsx")
```

## duckdb 로 집계 (큰 파일, CP949 그대로)
```python
con = mc.duckdb_connect()
src = mc.csv_sql(r"C:\자료\거래내역.csv")          # 인코딩을 찾아 read_csv(..., encoding='cp949') 를 만들어 줌
print(con.sql(f"DESCRIBE SELECT * FROM {src}"))
result = con.sql(f"""
    SELECT 지역, COUNT(*) AS 건수, SUM(매출) AS 합계
    FROM {src}
    WHERE 일자 >= DATE '2026-01-01'
    GROUP BY 지역 ORDER BY 합계 DESC
""").df()
mc.save(result, "지역별_매출.xlsx")
```
- 여러 파일: `read_csv('폴더/*.csv')`. 열 이름에 공백이 있으면 `"열 이름"` 처럼 큰따옴표.
- encoding 오류가 나면(확장이 없는 PC) `src = f"read_csv('{mc.utf8_copy(경로).as_posix()}')"` 로 UTF-8 복사본을 만들어 쓴다.
- 같은 파일을 여러 번 분석하면 한 번 `mc.save(df, "원본.parquet")` 해 두고 그것을 읽는다 (가장 빠름).

## pandas 3 규칙 (어기면 값이 조용히 안 바뀌거나 틀린다)
- 값 바꾸기는 항상 `df.loc[조건, "열"] = 값`. `df["열"][조건] = 값` 이나 `df[조건]["열"] = 값` 은 **아무것도 바꾸지 않는다.**
- 걸러 낸 표를 고칠 때는 `.copy()` 를 붙인다: `sub = df.loc[df["부서"] == "영업"].copy()`.
- `inplace=True` 를 쓰지 않는다. 결과를 다시 담는다: `df = df.dropna(subset=["금액"])`.
- 글자 열 고르기: `df.select_dtypes(include=["object", "string"])` (pandas 3 의 글자 열은 `str` 형식).
- 날짜는 `mc.to_date` 로 바꾼 뒤 `df["일자"].dt.to_period("M")` 처럼 쓴다. 엑셀로 저장하기 전에 시간대가 붙어 있으면 `dt.tz_localize(None)`.
- 합계·평균 전에 그 열이 숫자인지 `df.dtypes` 로 확인한다. 글자 열을 더하면 숫자가 아니라 글자가 이어 붙는다.

## 그래프
보고서·PPT·워드·한글에 넣을 그림은 matplotlib(PNG), 화면에서 눌러 보는 대시보드는 plotly(HTML).
```python
import matplotlib.pyplot as plt, seaborn as sns
mc.chart_style()
fig, ax = plt.subplots(figsize=(8, 4))
sns.barplot(data=summary, x="부서", y="합계", ax=ax, color="#3b6fd8")
mc.krw_axis(ax)
ax.set(title="부서별 매출", xlabel="", ylabel="금액")
mc.save_chart(fig, "부서별_매출.png")
```
```python
import plotly.express as px
fig = px.bar(summary, x="부서", y="합계", text_auto=".3s")
mc.save_html(fig, "부서별_매출.html", title="부서별 매출")   # 인터넷 없이 열림, 앱에서 바로 미리보기
```
- 막대·선·원 말고도: 히트맵 `px.imshow`, 트리맵 `px.treemap`, 상자 `px.box`, 폭포(증감) `plotly.graph_objects.Waterfall`.
- 대시보드의 그림 파일이 필요하면 같은 그래프를 matplotlib 으로 PNG 로 따로 저장한다 (HTML 의 사진기 버튼은 쓰지 않음).

## 통계·예측·군집
검정·회귀·예측·군집·이상치·영향 요인이 필요하면 같은 폴더의 `stats.md` 를 읽고 그 방법을 따른다.

## 자주 하는 실수
- 숫자 열에 쉼표·원·괄호가 섞여 합계가 틀린다 → `mc.to_number`, 바꾸지 못한 개수(알림)를 사용자에게 알린다.
- 소계·합계 행까지 더해서 2배가 된다 → `mc.drop_total_rows` 후 `mc.check_total`.
- 머리글이 첫 줄이 아니다(제목 줄) → `mc.preview` 로 보고 `header=` 를 준다.
- 엑셀 병합 셀이 빈 값으로 읽혀 묶음이 틀린다 → `mc.fill_merged`.
- 결과가 길면 상위 20개만 보여주고 전체는 파일로 준다.
