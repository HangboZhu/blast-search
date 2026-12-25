#!/usr/bin/env python3
"""Build the offline dashboard from the BLAST-SIMD checkout and its archived trials."""
import argparse
import csv
import json
from math import isfinite
from pathlib import Path
import re
from statistics import median
from history import archive

PAGE = Path(__file__).with_name('index.html')
TASKS = ('blastn', 'megablast', 'blastx', 'tblastn', 'tblastx')
CONTROLS = ('old', 'rebuilt', 'previous')
TRIALS = {'word': ('scalar', 'word', 'hit', 'word-hit'),
          'extension': ('fixed32', 'refill32', 'predict32', 'cross32')}
SCORE_COUNTERS = ('fast_jobs', 'saved_steps', 'left_steps', 'right_steps')


def audited(root, summary, raw):
    """Require one intact raw timing per reported trial, keyed by thread count."""
    data = json.loads((root / summary).read_text())
    by_key = {}
    with (root / raw).open() as f:
        for r in csv.DictReader(f, delimiter='\t'):
            key = r['case'], r['mode'], int(r['threads']), int(r['round'])
            if key in by_key:
                raise ValueError(f'duplicate timing {key}')
            by_key[key] = float(r['wall']), r['sha256']
    for case, item in data['cases'].items():
        for mode, times in item['samples'].items():
            if len(times) != 5 or median(times) != item['metrics'][mode]['seconds']:
                raise ValueError(f'invalid timings for {case}/{mode}')
            for index, t in enumerate(times, 1):
                key = case, mode, 1, index
                if not isfinite(t) or t <= 0 or by_key.pop(key) != (t, item['output']['sha256']):
                    raise ValueError(f'timing or output mismatch {key}')
        for mode, t in item.get('eight', {}).items():
            key = case, mode, 8, 1
            if not isfinite(t) or t <= 0 or by_key.pop(key) != (t, item['eight_sha256']):
                raise ValueError(f'timing or output mismatch {key}')
    if by_key:
        raise ValueError(f'unexpected timing in {raw}')
    return data


def check_extensions(case, mode, profile, reference):
    """The scanner can change, but every candidate and logical step must be accounted for."""
    p = profile
    queued = p.get('admitted', 0)
    if (reference['fast_jobs'] != reference['jobs']
            or any(p[k] != reference[k] for k in ('jobs', 'left_steps', 'right_steps'))
            or p['jobs'] <= 0 or p['left_steps'] + p['right_steps'] <= 0
            or p['fast_jobs'] + queued != p['jobs']
            or queued != p.get('vector_jobs', 0) + p.get('early', 0)
            or not 0 <= p['saved_steps'] <= 3 * p['fast_jobs']
            or (not queued and p['saved_steps'] != reference['saved_steps'])):
        raise ValueError(f'inconsistent extension counters for {case}/{mode}')


def translated(folder, group, verify, selection):
    root = folder.parent / ('x86-translated-' + group)
    data = audited(root, 'results.json', 'timings.tsv')
    result = {}
    modes = ('old', 'rebuilt', 'current', *TRIALS[group])
    for case, base in verify['cases'].items():
        if case.split('-')[0] not in ('blastx', 'tblastn', 'tblastx'):
            continue
        item = data['cases'][case]
        samples, eight = item['samples'], item['eight']
        if (any(item[k] != base[k] for k in ('output', 'query_partitions', 'eight_sha256'))
                or set(samples) != set(modes) or set(eight) != set(modes)):
            raise ValueError(f'inconsistent {case}/{group}')
        for mode, times in samples.items():
            m = item['metrics'][mode]
            wins = sum(t < main for t, main in zip(times, samples['current']))
            if (wins != m['main_wins']
                    or any(m[k] != median(samples[k])/m['seconds'] for k in modes[:3])):
                raise ValueError(f'invalid summary {case}/{mode}')
        default = verify['defaults'][case.split('-')[0]]
        reference = selection['cases'][case]['profiles'][default]
        for mode in ('current', *TRIALS[group]):
            check_extensions(case, mode, item['profiles'][mode], reference)
        fields = ('jobs', 'lane_use', 'job_coverage', 'refill_share', 'mixed_fraction',
                  'word_lane_use', 'hit_lane_use', 'hit_coverage', 'word_coverage', *SCORE_COUNTERS)
        profiles = {m: {k: item['profiles'][m][k] for k in fields if k in item['profiles'][m]}
                    for m in TRIALS[group]}
        result[case] = dict(samples=samples, eight=eight, profiles=profiles)
    if len(result) != 7 or result.keys() != data['cases'].keys():
        raise ValueError(f'unexpected matrix for {group}')
    return result


def gpu_groups(root):
    """Keep A100 comparisons within the same eight-thread, five-round study."""
    groups = {}
    digest = None

    def add(key, title, path, ref, target, note):
        nonlocal digest
        samples = {}
        with (root / path).open() as stream:
            for row in csv.DictReader(stream, delimiter='\t'):
                mode = row['mode']
                index = int(row.get('iteration') or row['round']) - 1
                seconds = float(row.get('elapsed_s') or row['wall_s'])
                trials = samples.setdefault(mode, [None] * 5)
                if (index not in range(5) or trials[index] is not None
                        or not isfinite(seconds) or seconds <= 0):
                    raise ValueError(f'invalid timing in {path}: {mode} round {index + 1}')
                digest = digest or row['sha256']
                if (not re.fullmatch('[0-9a-f]{64}', digest) or row['sha256'] != digest
                        or row.get('queries', '500') != '500'):
                    raise ValueError(f'inconsistent BLASTP output in {path}')
                trials[index] = seconds
        if ref not in samples or target not in samples or any(None in v for v in samples.values()):
            raise ValueError(f'incomplete GPU comparison in {path}')
        groups[key] = dict(title=title, samples=samples, threads=8, ref=ref, target=target,
                           note=note, source='https://github.com/HangboZhu/BLAST-SIMD/blob/main/docs/gpu-blastp/' + path)

    add('build', '完整搜索 · 正式构建', 'traceback/compiler-timings.tsv', 'upstream', 'main-O3',
        '三组 GPU 运行都用动态回溯和原求解器。选 GPU 求解器 -O2 作对照可查看单文件编译优化的收益。')
    if set(groups['build']['samples']) != {'upstream', 'main-O2', 'feature', 'main-O3'}:
        raise ValueError('missing or unexpected GPU build')
    add('scan', 'GPU 扫描与目标补位', 'timings.tsv', 'previous-x86', 'gpu-refill',
        '将查词、双命中筛选和无间隙延伸移到 GPU，初步有间隙评分仍由 CPU 完成。')
    add('gap', 'GPU 有间隙评分', 'gapped-timings.tsv', 'gpu-refill', 'gpu-gap128',
        '在 GPU 扫描基础上比较 CPU 评分和两种 GPU 窗口宽度。')
    add('candidate', '候选补位', 'candidates/timings.tsv', 'gpu-gap128', 'gpu-gap128-refill',
        '先固定有间隙评分的设备，再比较即时延伸、固定组批与动态补位。')
    add('diagonal', '对角线依赖', 'diagonal/timings.tsv', 'gpu-gap128-refill', 'gpu-gap128-overlap',
        '在候选补位基础上延后处理重叠命中，对必须提前计算的候选最多预读四步。')
    add('trace', 'CPU 动态回溯', 'traceback/timings.tsv', 'static', 'dynamic',
        '初筛在 GPU，最终比对在 CPU。动态调度后仍按原顺序提交结果。')
    add('composition', 'CPU 组成校正', 'traceback/paired.tsv', 'dynamic', 'both',
        '同样启用动态回溯，单独比较组成校正开关。正式构建的 4.63× 使用原求解器。')
    return groups


def load(folder):
    trial = audited(folder, 'selection.json', 'selection.tsv')
    verify = audited(folder, 'verification.json', 'verification.tsv')
    extra = audited(folder, 'ablation.json', 'ablation.tsv')
    trials = {key: translated(folder, key, verify, trial) for key in TRIALS}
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
            if set(b['eight']) != set((*CONTROLS, 'auto')):
                raise ValueError(f'incomplete eight-thread runs for {key}')
            counters = ('blocks','jobs','diag','conflicts','words','lane_use','coverage','pack_s',
                        'conflict_hits', *SCORE_COUNTERS)
            profiles = {mode:{k:p[k] for k in counters if k in p} for mode,p in a['profiles'].items()}
            rows[key] = dict(trial=a['samples'], verify=b['samples'], eight=b['eight'],
                             partitions=b['query_partitions'],
                             output=a['output'], profiles=profiles)
            for group, results in trials.items():
                if key in results:
                    rows[key][group] = results[key]
            if task == 'blastn':
                c = extra['cases'][key]
                if c['output'] != b['output']:
                    raise ValueError(f'ablation output changed for {key}')
                rows[key]['dispatch'] = b['dispatch']
                rows[key]['ablation'] = dict(c['samples'])
                rows[key]['ablation']['paired-full'] = rows[key]['ablation'].pop('full')
                for old, new in (('full','paired-full'), ('scalar-dp','scalar-dp')):
                    profiles[new] = {k:v for k,v in c['profiles'][old].items() if k in counters}
    return dict(defaults=verify['defaults'], cases=rows, history=archive(folder.resolve().parents[1]),
                gpu=gpu_groups(folder.parent / 'gpu-blastp'))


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
    parser.add_argument('--check', action='store_true', help='validate data and fail on a stale page')
    args = parser.parse_args()
    original = PAGE.read_text()
    updated = embed(original, load(args.folder))
    if args.check:
        if original != updated:
            parser.error('embedded data is out of date')
    else:
        PAGE.write_text(updated)
