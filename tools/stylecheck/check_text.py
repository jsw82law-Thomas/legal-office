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
