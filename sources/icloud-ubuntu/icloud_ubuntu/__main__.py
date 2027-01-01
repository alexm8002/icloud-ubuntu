import argparse
import sys
from .core import Manager


def main():
    parser = argparse.ArgumentParser(description='iCloud Ubuntu')
    parser.add_argument('command', choices=('library', 'gui', 'tray', 'run', 'cleanup', 'start', 'stop', 'status', 'logs', 'keep', 'release', 'configure', 'reconnect'), nargs='?', default='gui')
    parser.add_argument('--service', choices=('drive', 'photos'), default='drive')
    parser.add_argument('path',nargs='?')
    args = parser.parse_args()
    if args.command == 'library':
        return Manager().open_library()
    if args.command in ('keep','release'):
        if not args.path:
            parser.error('Fichier manquant')
        from .offline import dialog
        return dialog(Manager(),args.command,args.path)
    if args.command in ('gui', 'tray', 'configure', 'reconnect'):
        from .gui import launch
        return launch(args.command)
    try:
        client = Manager().client(args.service)
        result = client.snapshot() if args.command == 'status' else getattr(client, args.command)()
        if result:
            print(result)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
