import argparse
import json

from .app import create_host


def main():
    parser = argparse.ArgumentParser(description='Two modules, one document state owner.')
    parser.add_argument('text', nargs='?', default='Modular project')
    args = parser.parse_args()
    with create_host() as host:
        host.execute('org.example.document.replace', {'text': args.text}, grants={'document.write'})
        result = host.execute('org.example.statistics.summarize', {}, grants={'document.read'})
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
