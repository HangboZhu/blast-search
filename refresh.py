#!/usr/bin/env python3
"""Refresh the offline page from selection, scan comparison and final timings."""
import argparse
import json
from math import isfinite
from pathlib import Path
import re
from statistics import median

PAGE = Path(__file__).with_name('index.html')
TASKS = ('blastn', 'megablast', 'blastx', 'tblastn', 'tblastx')
CONTROLS = ('old', 'rebuilt', 'previous')


def load(folder):
    trial = json.loads((folder / 'selection.json').read_text())
    verify = json.loads((folder / 'verification.json').read_text())
    extra = json.loads((folder / 'ablation.json').read_text())
    rows = {}
    for task in TASKS:
        backend = verify['defaults'][task]
        if backend != 'original' and verify['picks'][task] != 'auto':
            raise ValueError(f'inconsistent default for {task}')
        dbs = ('sprot', 'nr148', 'nr012') if task == 'blastx' else ('rna', 'mito')
        for db in dbs:
            key = task + '-' + db
            a, b = trial['cases'][key], verify['cases'][key]
            if a['output'] != b['output']:
                raise ValueError(f'output changed for {key}')
            datasets = [a, b]
            if task == 'blastn':
                datasets.append(extra['cases'][key])
            for dataset in datasets:
                if not set(CONTROLS).issubset(dataset['samples']):
                    raise ValueError(f'missing reference timings for {key}')
                for mode, times in dataset['samples'].items():
                    if (len(times) != 5 or not all(isfinite(t) and t > 0 for t in times)
                            or median(times) != dataset['metrics'][mode]['seconds']):
                        raise ValueError(f'invalid timings for {key}/{mode}')
            if (set(b['eight']) != set((*CONTROLS, 'auto'))
                    or not all(isfinite(t) and t > 0 for t in b['eight'].values())):
                raise ValueError(f'incomplete eight-thread runs for {key}')
            counters = ('blocks','jobs','diag','conflicts','words','lane_use','coverage','pack_s','conflict_hits')
            profiles = {mode:{k:p[k] for k in counters if k in p} for mode,p in a['profiles'].items()}
            rows[key] = dict(trial=a['samples'], verify=b['samples'], eight=b['eight'],
                             partitions=b['query_partitions'],
                             output=a['output'], profiles=profiles)
            if task == 'blastn':
                c = extra['cases'][key]
                if c['output'] != b['output']:
                    raise ValueError(f'ablation output changed for {key}')
                rows[key]['dispatch'] = b['dispatch']
                rows[key]['ablation'] = dict(c['samples'])
                rows[key]['ablation']['paired-full'] = rows[key]['ablation'].pop('full')
                for old, new in (('full','paired-full'), ('scalar-dp','scalar-dp')):
                    profiles[new] = {k:v for k,v in c['profiles'][old].items() if k in counters}
    return dict(defaults=verify['defaults'], cases=rows)


def embed(page, data):
    payload = json.dumps(data, ensure_ascii=False, separators=(',',':'), allow_nan=False)
    if '<' in payload or '&' in payload:
        raise ValueError('unexpected HTML in measurement data')
    result, n = re.subn(r'(<script id="multi-data" type="application/json">).*?(</script>)',
                        lambda m: m[1] + '\n' + payload + '\n' + m[2], page, flags=re.S)
    if n != 1:
        raise ValueError('missing or duplicate measurement block')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path, help='BLAST-SIMD docs/x86-multisearch')
    args = parser.parse_args()
    PAGE.write_text(embed(PAGE.read_text(), load(args.folder)))
