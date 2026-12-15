# 스캔 기록 OCR (Windows 내장 OCR, 2026-10-22)

> `preprocess.py`는 이 폴더에서 `build_review_pdf.py`(표·사진 확인용 PDF)만 쓴다. OCR은 `evidence-ocr` 스킬(PaddleOCR-VL)로 하고, 아래 Windows 내장 OCR 스크립트는 쓰지 않는다.

글자 층이 없는 스캔 PDF(수사기록 등)를 이 PC 안에서 텍스트로 바꾸고, OCR이 잘 읽지 못하는 표·사진 쪽을 따로 모아 원본으로 확인하게 하는 도구다. 외부로 아무것도 보내지 않는다. NotebookLM이 스캔 PDF를 약 200쪽에서 끊어 보관하고 업로드 처리도 자주 실패해서 만든 대안이다.

## 준비

- Windows 10·11의 한국어 OCR(`Windows.Media.Ocr`, 언어 `ko`). 설치 확인: PowerShell에서 `[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] | Out-Null; [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages`
- Python 패키지: `pymupdf`, `Pillow`, `numpy`

## 스크립트를 따로 돌릴 때

아래는 Windows 내장 OCR 스크립트를 따로 돌릴 때의 순서다.

## 눕혀 스캔한 쪽 (2026-10-22)

90도 누운 채 스캔된 쪽은(PDF 회전 표시 없음) 그대로 OCR하면 한자·글자 조각만 나오고, 그 조각의 숫자 때문에 텍스트 쪽이 표로 잘못 잡힌다. 그래서 preprocess.py는 쪽마다 읽기 품질(두 글자 이상 한글 낱말과 숫자의 비율, 한자 조각 비율)을 재고, 실패한 쪽과 글자가 거의 없는 가로 쪽은 그림을 90도·270도로 돌려 다시 읽어 가장 잘 읽힌 방향을 쓴다. 앞에서 맞았던 방향을 먼저 시도한다. 그래도 실패한 쪽은 '읽기 실패'로 분류해 확인용 PDF에 넣는다. 돌린 쪽은 `_text/<ID>/rotated.json`, 실패 쪽은 `sources.json`의 `unreadable_pages`에 남는다.
- 눕힌 쪽은 두 번 읽어 바로 선 쪽보다 느리다.
- 돌려 읽은 표도 표 OCR의 한계(숫자·칸 오류)는 그대로다.

## 순서 (권 하나 기준)

작업 폴더는 원본 폴더와 다른 곳(scratchpad 등)으로 한다. 원본은 고치지 않는다.

1. 쪽 그림 만들기(300dpi 회색 PNG): `py render.py <원본 PDF> <작업>/png 300`
2. OCR: `powershell -NoProfile -ExecutionPolicy Bypass -File ocr.ps1 <작업>/png <작업>/raw`
   - 쪽마다 `pNNNN.txt`. 한 줄에 `왼쪽 <TAB> 위 <TAB> 높이 <TAB> 글자`(300dpi 화소 좌표).
3. 줄 다시 맞추기: `py rows.py <작업>/raw <작업>/txt` — 같은 높이의 줄을 합쳐 진술조서의 '문·답' 표시와 본문, 표의 같은 행을 한 줄로 만든다. 읽을 텍스트는 이것이다.
4. 표·사진 쪽 고르기: `py detect_tables.py <작업>/png <작업>/raw <작업>/tables.json`
   - 분류: 표(가로선 묶음 + 세로 칸막이, 또는 숫자가 든 짧은 줄이 많은 쪽), 사진, 결재란(확인 대상에서 뺌), 없음. 표·사진은 문서 종류(112 신고사건처리표·신분 서류·해시값·정보 목록·민원 처리카드)로 꼬리표를 단다.
5. 확인용 PDF: `py build_review_pdf.py <원본 PDF> <작업>/tables.json <출력 PDF> <권 이름> <기록 시작쪽>`
   - 표·사진 쪽을 종류별로 묶어 원본 그대로 모으고, 쪽마다 왼쪽 위에 'PDF n쪽 / 기록 약 m쪽 / 분류'를 찍는다. 맨 앞에 목차, 종류별 책갈피.
6. 끝나면 `<작업>/png`는 지운다(용량이 크다).

텍스트는 표·사진 쪽을 포함해 모든 쪽에서 뽑는다. 확인용 PDF는 텍스트를 대신하지 않고, 표의 숫자·이름과 사진을 원본으로 대조하기 위한 보조 자료다.

## 시험 결과

| 항목 | 결과 |
|---|---|
| 속도 | 쪽당 약 2초 |
| 인쇄 본문 | 거의 정확(드물게 한 글자 오인) |
| 표 | 숫자·칸 구조가 많이 틀림 → 확인용 PDF로 원본 대조 |
| 큰 글씨 이름(표지) | 틀리는 경우 있음 → 옮길 때 원본 쪽 그림으로 대조 |
| 인쇄 쪽 번호 | 굵은 큰 숫자를 놓침 → 쪽 번호는 원본 쪽 그림으로 확인 |
| 표·사진 쪽 고르기 | 선이 흐린 서식·몇 줄만 이어진 표 일부를 놓치고, 캡션 칸이 있는 사진 쪽 일부를 표로 잡음 |

'기록 약 m쪽'은 원본 이름의 쪽 범위로 셈한 값이라 실제 인쇄 번호와 1~4쪽 어긋날 수 있다. 인용할 쪽은 쪽 그림의 인쇄 번호로 확인한다.
