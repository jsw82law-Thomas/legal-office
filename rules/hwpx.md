# 한글(HWPX) 파일 만들기 규칙 (2026-10-22 개정)

범용 MD→HWPX 자동 변환기(`md_to_section0.py`·`_system/templates/`·style_map·MD 마커 체계)는 쓰지 않는다. 사용자에게 넘기는 보고서·서면은 md가 아니라 **한글 파일**이고, 한글 파일은 **사건별 한글 생성 도구**로 만든다. 이 파일에는 그 현행 방식이 기재되어 있다.

## 현행 방식

1. **원고는 md로 쓴다.** 서면 스킬의 최종 원고는 게이트 11을 거쳐 `output/`에 저장한다. 작성 중인 원고는 처음부터 `workspace/_원고/<문서 이름>.md`에 두고(버전 없이 하나만), 한글 파일도 이 원고로 만든다. 논리 점검 훅은 한글 생성 명령에 이름이 나오는 `_원고/` 원고를 본다.
2. **한글 파일은 사건별 도구로 만든다.** 도구는 사건 `workspace/_tools/`에 두고(예: 직무유기 법리 검토의 `hwp_from_html.py`·`md_to_lbox_html.py`), 이름은 훅이 아는 것으로 짓는다: `gen_*hwpx*.py`, `hwp_from_html`, `md_to_lbox_html`, `insert_captures`, `repack`, `patch_hwpx_text`, `build_docx`, `md_to_hwpx`(목록은 `${CLAUDE_PLUGIN_ROOT}/tools/gate_common.py`). 변환 방식·수치·글꼴은 그 사건 `strategy.md`에 기재한다. 한글 COM은 `<style>`·h1~h3·`<td>` 서식을 무시하므로 인라인 서식을 쓴다.
3. **조판 확인은 한글 프로그램으로 한다.** 한글 COM(`HWPFrame.HwpObject`)으로 PDF를 **scratchpad**에 만들어 쪽 그림으로 보고 바로 삭제한다. 사건 폴더에 PDF를 남기지 않고 사용자에게 전달하지 않는다(메모리 `feedback_workspace_layout`). kordoc 미리보기는 떠 있는 표를 겹쳐 그리므로 겹침 판단에 쓰지 않는다(`project_hwp_com_render`). 영문 경로(scratchpad)에서 변환하고 결과만 사건 폴더로 복사한다.
4. **파일 위치·이름**: `workspace/` 맨 위에는 사용자에게 넘기는 한글 파일만 두고 이름 끝에 `_v1.1`, `_v1.2`처럼 버전을 붙인다. 지난 판은 `workspace/_이전작업/`, 작업 자료는 `workspace/_작업자료/`.
5. **훅이 막는다.** 위 도구 이름이 든 명령을 돌리기 전에 문체 재측정(`style_gate`, 법률문서 유형)·요지 대조(`summary_gate`, 요지 절이 있는 원고)·논리 점검(`logic_gate`, `logic_gate: on` 사건)·자료 확인(`nlm_gate`) 기록이 있어야 한다. 네 게이트가 같은 명령 목록을 본다.
6. **사용자가 수정한 한글 파일은 md에서 다시 만들지 않는다.** 그 파일 위에 글자만 교체한다(`feedback_workflow_ops` 16). 문단을 추가·교체하기 전에는 `${CLAUDE_PLUGIN_ROOT}/rules/writing.md` 1절 「이미 넘긴 문서를 수정할 때(수정 반영 검증)」를 거친다.
7. **사용자가 전달한 HWP·HWPX**는 메모(`fieldBegin type="MEMO"`)를 먼저 뽑아 검토 질문으로 읽는다(`reference_user_hwp_memos`).
8. **강조 표시는 중요한 곳에만 넣는다** (2026-11-18). 사용자가 제출 전에 스스로 검토하므로 시각적 위계가 필요하다.
   - 진하게+밑줄: 절 제목·결론 문장, 사용자에게 하는 위험 경고(「…하면 기각될 수 있다」 등)
   - 진하게: 반드시 해야 할 조치, 핵심 수치(청구금액·법정형 등), 사용자가 기재할 빈칸 `[      ]`
   - 강조하지 않음: 시행일, 공포번호, 조문번호, 판례 사건번호, 부수적 합계액
   - 한 문단에 강조가 두 곳 이상이면 과하다. 문구 일치 방식으로 강조를 적용하면 같은 문구가 든 다른 문단까지 강조되므로, 생성 뒤 강조된 글자를 전부 뽑아 눈으로 확인한다.
   - 법원 제출 서면은 사건 양식(샘플 서면)의 강조 관행이 우선한다. 샘플에 강조가 없으면 결론 문장 외에는 넣지 않는다.

## 읽기·편집 도구

- 읽기·서식 베끼기·문구 수정·검수: kordoc MCP(`parse_document`·`patch_document`·`fill_form`·`lint_document`·`render_document`).
- HWP→HWPX 변환, PDF 저장: 한글 COM(`project_hwp_com_render`).
- 양식저장 스킬은 샘플의 글자만 뽑아 스타일을 분석한다(서식 추출 없음).
- 외부 범용 스킬 `hwpxskill-main`은 쓰지 않는다(리눅스 경로, 내장 hwpx 스킬과 이름 충돌).

## 복원하지 않는 것

서면 작성 스킬에 범용 HWPX 자동 변환 단계를 되살리지 않는다(`${CLAUDE_PLUGIN_ROOT}/rules/skills.md`). MD 마커(`[case-info]`·`[intro]`·`[date]` 등)는 쓰지 않는다(규칙 #16 삭제).
