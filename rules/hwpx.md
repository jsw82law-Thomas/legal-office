# 한글(HWPX) 파일 만들기 규칙 (2026-10-22 개정)

2026-04-20에 범용 MD→HWPX 자동 변환기(`md_to_section0.py`·`_system/templates/`·style_map·MD 마커 체계)를 폐지했고, 그 결정은 그대로다. 다만 2026-10-16부터 사용자에게 넘기는 보고서·서면은 md가 아니라 **한글 파일**이다(메모리 `feedback_workflow_ops` 11 "왜 md 문서죠?"). 그래서 한글 파일은 **사건별 한글 생성 도구**로 만든다. 이 파일은 그 현행 방식을 적는다.

## 현행 방식

1. **원고는 md로 쓴다.** 서면 스킬의 최종 원고는 게이트 11을 거쳐 `output/`에 저장한다. 한글 파일을 만들 때 쓴 원고 사본은 `workspace/_원고/`에 둔다(버전 없이 하나만. 논리 점검 훅이 이 폴더를 본다).
2. **한글 파일은 사건별 도구로 만든다.** 도구는 사건 `workspace/_tools/`에 두고(예: 직무유기 법리 검토의 `hwp_from_html.py`·`md_to_lbox_html.py`), 이름은 훅이 아는 것으로 짓는다: `gen_*hwpx*.py`, `hwp_from_html`, `md_to_lbox_html`, `insert_captures`, `repack`, `patch_hwpx_text`, `build_docx`, `md_to_hwpx`(목록은 `${CLAUDE_PLUGIN_ROOT}/tools/gate_common.py`). 변환 방식·수치·글꼴은 그 사건 `strategy.md`에 적는다. 한글 COM은 `<style>`·h1~h3·`<td>` 서식을 무시하므로 인라인 서식을 쓴다.
3. **조판 확인은 한글 프로그램으로 한다.** 한글 COM(`HWPFrame.HwpObject`)으로 PDF를 **scratchpad**에 만들어 쪽 그림으로 보고 바로 지운다. 사건 폴더에 PDF를 남기지 않고 사용자에게 보내지 않는다(메모리 `feedback_workspace_layout`). kordoc 미리보기는 떠 있는 표를 겹쳐 그리므로 겹침 판단에 쓰지 않는다(`project_hwp_com_render`). 영문 경로(scratchpad)에서 변환하고 결과만 사건 폴더로 복사한다.
4. **파일 위치·이름**: `workspace/` 맨 위에는 사용자에게 넘기는 한글 파일만 두고 이름 끝에 `_v1.1`, `_v1.2`처럼 버전을 붙인다. 지난 판은 `workspace/_이전작업/`, 작업 자료는 `workspace/_작업자료/`.
5. **훅이 막는다.** 위 도구 이름이 든 명령을 돌리기 전에 문체 재측정(`style_gate`, 법률문서 유형)·요지 대조(`summary_gate`, 요지 절이 있는 원고)·논리 점검(`logic_gate`, `logic_gate: on` 사건)·자료 확인(`nlm_gate`) 기록이 있어야 한다. 네 게이트가 같은 명령 목록을 본다(2026-10-22 통일).
6. **사용자가 고친 한글 파일은 md에서 다시 만들지 않는다.** 그 파일 위에 글자만 바꾼다(`feedback_workflow_ops` 16).
7. **사용자가 보낸 HWP·HWPX**는 메모(`fieldBegin type="MEMO"`)를 먼저 뽑아 검토 질문으로 읽는다(`reference_user_hwp_memos`).

## 읽기·편집 도구

- 읽기·서식 베끼기·문구 수정·검수: kordoc MCP(`parse_document`·`patch_document`·`fill_form`·`lint_document`·`render_document`).
- HWP→HWPX 변환, PDF 저장: 한글 COM(`project_hwp_com_render`).
- 양식저장 스킬은 샘플의 글자만 뽑아 스타일을 분석한다(서식 추출 없음).
- 외부 범용 스킬 `hwpxskill-main`은 2026-10-22에 지웠다(리눅스 경로, 내장 hwpx 스킬과 이름 충돌).

## 복원하지 않는 것

서면 작성 스킬에 범용 HWPX 자동 변환 단계를 되살리지 않는다(2026-04-20 결정, `${CLAUDE_PLUGIN_ROOT}/rules/skills.md`). MD 마커(`[case-info]`·`[intro]`·`[date]` 등)는 쓰지 않는다(2026-10-22 규칙 #16 삭제).
