"""Read the BLASTP timing archives without switching the BLAST-SIMD checkout."""
import csv
from collections import defaultdict
from io import StringIO
from math import isfinite
from statistics import median
from subprocess import check_output

X86 = '72577acdd7e1df5dd8194411aef7541f46a5886d'
ARM = '10da335b8ff922c6c07aaf71974d8ac678b90273'
BASE = 'https://github.com/HangboZhu/BLAST-SIMD/blob/'
SPLIT = '原版来自同期独立测试组。比较单项变化请用本组对照。'


def read(repo, rev, name):
    text = check_output(['git', '-C', repo, 'show', f'{rev}:docs/{name}.tsv'], text=True)
    return list(csv.DictReader(StringIO(text), delimiter='\t'))


def collect(rows):
    times = defaultdict(dict)
    for row in rows:
        mode, n = row['mode'], int(row['round'])
        if n in times[mode]:
            raise ValueError(f'duplicate {mode} round {n}')
        times[mode][n] = float(row.get('wall') or row['wall_s'])
    return {m: [v[i] for i in range(1, len(v)+1)] for m, v in times.items()}


def archive(repo):
    data = defaultdict(dict)

    def add(case, key, title, rev, name, times, ref, threads=1, note=''):
        code = key + ('-8t' if threads == 8 else '')
        if code in data[case] or ref not in times:
            raise ValueError((case, code, ref))
        count = len(times[ref])
        if count not in (1, 3, 5) or any(len(v) != count or not all(
                isfinite(t) and t > 0 for t in v) for v in times.values()):
            raise ValueError((case, code, 'invalid timings'))
        data[case][code] = dict(title=title, threads=threads, samples=times, ref=ref,
                                note=note, source=f'{BASE}{rev}/docs/{name}.tsv')

    # BLASTP final verification did not re-time the two NCBI binaries.
    for db in ('sprot', 'nr148', 'nr012'):
        for threads in (1, 8):
            def values(name):
                return collect(r for r in read(repo, X86, name)
                               if r['db'] == db and int(r['threads']) == threads)
            chosen, verified = values('x86-selection'), values('x86-verify')
            verified.update({k: chosen[k] for k in ('old', 'rebuilt')})
            add('blastp-'+db, 'verify', '默认复核 · score-unroll', X86, 'x86-verify', verified,
                'scan-avx512', threads, '官方和重编时间取自下方三库选型组。旧 Hit 和默认版在同一次复核中计时。')
            add('blastp-'+db, 'selection', '三库选型 · score-unroll', X86, 'x86-selection',
                chosen, 'auto', threads, '此处 auto 是切换前的 Hit-Level。')

    for key, title, name, ref in (
            ('score', '评分访存与循环展开', 'score-timings', 'previous-x86'),
            ('paired', '跨序列版本配对复测', 'score-archive', 'previous-cross'),
            ('matched', '即时评分同核复测', 'score-matched8', 'auto'),
            ('cross', '跨 Subject 调度', 'cross-timings', 'previous-x86'),
            ('predict', '命中间距与种子预测', 'predict-timings', 'previous-x86'),
            ('probe', '预延伸与分桶', 'probe-timings', 'previous-x86'),
            ('extension', '多候选并行延伸', 'extension-timings', 'previous-x86'),
            ('recheck', '跨序列版本复测', 'score-recheck', 'auto')):
        groups = defaultdict(list)
        for r in read(repo, X86, name):
            groups[r.get('db', 'sprot'), int(r.get('threads', 1))].append(r)
        for (db, threads), rows in groups.items():
            case = 'sample-sprot' if key == 'recheck' else 'blastp-'+db
            times = collect(rows)
            add(case, key, title, X86, name, times, ref, threads, SPLIT if 'old' in times else '')

    # Older experiments contain separate component and full-build rounds.
    for key, title, rev in (
            ('word', 'Word + Hit', X86), ('nr', 'Word + Hit', X86),
            ('avx512', 'AVX-512 命中与延伸', X86), ('x86', '首轮移植与 AVX2', X86),
            ('arm-hit', 'NEON 四路命中', ARM), ('scan', '打包、预取与扫描', ARM),
            ('gapped', '有间隙动态规划', ARM), ('wide', 'Int8 与混合延伸', ARM),
            ('i16', 'Int16 与方向调度', ARM), ('table', '评分表与 TBL', ARM),
            ('hit-filter', '命中筛选与补位', ARM), ('base', '首轮 NEON', ARM)):
        name = 'timings' if key == 'base' else key+'-timings'
        groups = defaultdict(list)
        for r in read(repo, rev, name):
            groups[r.get('experiment', ''), r['group']].append(r)
        for (exp, group), rows in groups.items():
            db = ('nr012' if group == 'vol012' else 'nr148') if key == 'nr' else 'sprot'
            case = ('arm-' if rev == ARM else 'blastp-') + db
            times = collect(rows)
            threads = 8 if group in ('threaded', 'repeat8', 'pair8') else 1
            ref = next(k for k in ('auto', 'scan-neon-hit', 'previous-fused', 'previous') if k in times)
            if key == 'arm-hit':
                ref = 'scan-seed'
            elif group == 'components':
                ref = 'scalar'
            elif key == 'x86':
                ref = 'rebuilt'
            note = ''
            if 'old' not in times and threads == 1 and group != 'components':
                base = collect(groups[exp, 'formal'])
                times.update({k: base[k] for k in ('old', 'rebuilt')})
                note = SPLIT
            kind = {'selection':'选型', 'default':'默认复核'}.get(exp, {
                'formal':'正式组', 'components':'组件对照', 'threaded':'验证',
                'vol012':'单次复核', 'repeat8':'三轮复测', 'pair8':'配对复测'}.get(group, '分项实验'))
            code = '-'.join(filter(None, (key, exp, group)))
            add(case, code, title+' · '+kind, rev, name, times, ref, threads, note)

    # Parameter sweeps used the small subset. Never divide by full-library times.
    for name, title in (('extension-sweep', '队列、补位与混合阈值'), ('probe-sweep', '预延伸深度'),
                        ('probe-order', '原序与排序'), ('predict-sweep', '预测门槛'),
                        ('cross-sweep', '跨序列门槛'), ('score-sample', '评分访存')):
        groups = defaultdict(dict)
        for r in read(repo, X86, name):
            runs = [float(r[k]) for k in r if k.startswith('run')]
            if median(runs) != float(r['median']):
                raise ValueError((name, r))
            mode, key = r['mode'], name
            if name == 'probe-order':
                key += '-'+mode
                mode = 'ordered' if int(r['order']) else 'unordered'
            elif name == 'probe-sweep':
                key += '-'+r['depth']
            elif name == 'extension-sweep' and mode != 'immediate':
                mode += ' · '+ '/'.join(r[k] for k in ('queue','refill','min_busy'))
            elif 'min_steps_x100' in r and int(r['min_steps_x100']):
                mode += f" · {int(r['min_steps_x100']) / 100:.2f}"
            if mode in groups[key]:
                raise ValueError((name, mode))
            groups[key][mode] = runs
        for key, times in groups.items():
            suffix = key[len(name):].lstrip('-')
            ref = next(k for k in ('immediate', 'auto', 'unordered') if k in times)
            note = {'extension-sweep':'参数依次为队列长度、补位阈值和最低活跃路数。',
                    'predict-sweep':'数字为预测步数门槛。', 'cross-sweep':'数字为预测步数门槛。'}.get(name, '')
            add('sample-sprot', key, title+(' · '+suffix if suffix else ''), X86, name, times, ref, note=note)
    return dict(data)
