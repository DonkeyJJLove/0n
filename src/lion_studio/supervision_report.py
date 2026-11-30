"""Read a local startup qualification without starting Studio or any model."""
import argparse
import json
from pathlib import Path

from .supervision import Supervisor


def read_report(workspace, run_id=None):
    reader = Supervisor(None, workspace, {})
    if run_id is None:
        runs = reader.history(limit=1)
        if not runs:
            raise ValueError('Brak zapisanego testu startowego.')
        run_id = runs[0]['run_id']
    events = reader.events(run_id)
    components = {}
    analysis = None
    state = 'INCOMPLETE'
    reason = 'SUPERVISION_NO_FINAL_RECORD'
    for event in events:
        kind = event['event']
        if kind == 'RUN_STARTED':
            components = {key: {'id': key, 'status': 'PENDING'} for key in event['components']}
        elif kind == 'COMPONENT_STARTED' and event['id'] in components:
            components[event['id']]['status'] = 'RUNNING'
        elif kind == 'COMPONENT_FINISHED':
            item = event['component']
            components[item['id']] = item
        elif kind == 'ANALYSIS_FINISHED':
            analysis = event['analysis']
        elif kind == 'RUN_FINISHED':
            state, reason = event['state'], event['error_code']
    return {'run_id': run_id, 'state': state, 'error_code': reason, 'components': list(components.values()),
            'analysis': analysis, 'events': events}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Odczytaj lokalny przebieg nadzoru Studio.')
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--run', help='Identyfikator przebiegu (domyślnie najnowszy).')
    parser.add_argument('--json', action='store_true', help='Pełna oś czasu, dowody i wynik analizy LOCAL.')
    args = parser.parse_args(argv)
    try:
        report = read_report(args.workspace, args.run)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(2, f'Nie można odczytać testu. {error}\n')
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(report['run_id'], report['state'], report['error_code'] or '')
        for item in report['components']:
            print(item['status'], item['id'], item.get('summary', ''))
        if report['analysis']:
            print('LOCAL', report['analysis']['status'], report['analysis']['summary'])
    return 0 if report['state'] == 'READY' else 1


if __name__ == '__main__':
    raise SystemExit(main())
