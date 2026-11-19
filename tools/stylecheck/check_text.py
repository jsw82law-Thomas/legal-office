# -*- coding: utf-8 -*-
"""답변 초안 사전 검사: 채팅 답변을 출력하기 전에 Stop 훅과 같은 규칙(rules.check_text)으로 검사한다.

계기(2026-11-19): Stop 훅은 답변을 출력한 뒤에야 검사하므로, 걸릴 때마다 정정 답변을 한 번 더 출력해
토큰을 낭비하였다. 사용자: "니가 애초에 답변을 하기 전에 검증을 해야 한다고! … 답변을 다시 하는 걸 막는거라고!"

사용법(Git Bash):
    python -I <이 폴더>/check_text.py <<'EOF'
    (답변 초안)
    EOF
위반이 없으면 「위반 0건」을 출력하고 종료 코드 0, 있으면 위반 목록을 출력하고 종료 코드 1.
인용 「…」·따옴표·코드는 Stop 훅과 같이 검사하지 않는다.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rules import check_text


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    if len(sys.argv) > 1:
        text = open(sys.argv[1], encoding='utf-8').read()
    else:
        text = sys.stdin.buffer.read().decode('utf-8', 'replace')
    hits = check_text(text)
    if not hits:
        print('위반 0건')
        return 0
    for name, ctx in hits:
        print(f'[{name}] …{ctx}…')
    print(f'위반 {len(hits)}건')
    return 1


if __name__ == '__main__':
    sys.exit(main())
