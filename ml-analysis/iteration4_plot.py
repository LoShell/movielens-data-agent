"""Offline iteration 4 report figures. Requires matplotlib >= 3.6."""
import argparse
import csv
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

BLUE, TEAL, INK = '#355592', '#08796D', '#172943'
TASKS = [('pca', False), ('pca', True), ('kmeans', False), ('kmeans', True)]
LABELS = ['PCA 专项', 'PCA 批量', 'K-means 专项', 'K-means 批量']


def load(root):
    with (root / 'token-summary.csv').open(encoding='utf-8-sig', newline='') as f:
        records = list(csv.DictReader(f))
    pairs = json.loads((root / 'comparison.json').read_text(encoding='utf-8-sig'))
    cases = {r['case']: r for r in records}
    if len(records) != 8 or len(cases) != 8 or len(pairs) != 4:
        raise ValueError('Expected eight cases and four pairs')
    rows, savings = [], []
    for i, (kind, batch) in enumerate(TASKS):
        s, p = f'E{2*i+1}', f'E{2*i+2}'
        pair = next((v for v in pairs if (v['standard'], v['ptc']) == (s, p)), None)
        if not pair or pair['verified'] is not True or (pair['task'], pair['batch']) != (kind, batch):
            raise ValueError(f'Unverified pair: {s}/{p}')
        for key, mode in [(s, 'standard'), (p, 'ptc')]:
            r = cases[key]
            if (r['status'], r['kind'], r['batch'].lower(), r['mode']) != (
                    'succeeded', kind, str(batch).lower(), mode):
                raise ValueError(f'Unexpected task or status: {key}')
            a, b, t = (int(r[k]) for k in ('inputTokens', 'outputTokens', 'totalTokens'))
            sec = float(r['durationSeconds'])
            if min(a, b) < 0 or t <= 0 or t != pair[mode+'Tokens'] or not math.isfinite(sec) or sec < 0:
                raise ValueError(f'Invalid metrics: {key}')
            if a + b != t:
                raise ValueError(f'{key}: input + output differs from total. Check provider usage.')
            rows.append((t, sec, a, b))
        rate = 100 * (1 - rows[-1][0] / rows[-2][0])
        if not math.isclose(rate, pair['savingsPercent'], abs_tol=1e-6):
            raise ValueError(f'Inconsistent savings: {s}/{p}')
        savings.append(rate)
    return rows, savings


def panel(title, note, height=5.5):
    fig, ax = plt.subplots(figsize=(11, height))
    fig.subplots_adjust(left=.21, right=.95, bottom=.13, top=.77)
    fig.text(.055, .90, title, fontsize=19, weight='bold')
    fig.text(.055, .83, note, fontsize=11, color='#475B70')
    ax.grid(axis='x', color='#E5EBF1')
    ax.set_axisbelow(True)
    ax.tick_params(length=0, pad=8)
    for spine in ax.spines.values():
        spine.set_visible(False)
    return fig, ax


def draw(root):
    rows, rates = load(root)
    fonts = {f.name for f in font_manager.fontManager.ttflist}
    font = next((f for f in ('Microsoft YaHei', 'SimHei', 'Noto Sans CJK SC',
                'Noto Sans CJK JP', 'PingFang SC', 'Noto Serif CJK JP', 'SimSun') if f in fonts), None)
    if not font:
        raise RuntimeError('Install a Chinese font such as Microsoft YaHei or Noto Sans CJK')
    plt.rcParams.update({'font.family': font, 'font.size': 11, 'axes.unicode_minus': False,
                         'text.color': INK, 'xtick.color': INK, 'ytick.color': INK})
    out = root / 'figures'
    out.mkdir(exist_ok=True)

    def save(fig, name):
        fig.savefig(out / name, dpi=240, facecolor='white')
        plt.close(fig)

    for col, title, note, filename in [
        (0, '四组任务的 Token 消耗', '每组按模式统计全部模型请求的总 Token。', '01-tokens.png'),
        (1, '四组任务的运行耗时', '单位为秒。每种配置仅运行一次，耗时包含模型响应和工具执行。', '04-duration.png')]:
        fig, ax = panel(title, note)
        for j, (label, color) in enumerate([('Standard', BLUE), ('PTC', TEAL)]):
            vals = [r[col] for r in rows[j::2]]
            bars = ax.barh([i + (j-.5)*.36 for i in range(4)], vals, .31, color=color, label=label)
            ax.bar_label(bars, labels=[f'{v:,.0f}' if not col else f'{v:.1f}' for v in vals], padding=5)
        ax.set_yticks(range(4), LABELS)
        ax.invert_yaxis()
        ax.set_xlim(0, max(r[col] for r in rows)*1.17)
        fig.legend(loc='upper right', bbox_to_anchor=(.96,.97), frameon=False, ncol=2)
        save(fig, filename)

    fig, ax = panel('PTC 相对 Standard 的 Token 节省率', '节省率 = (Standard 用量 − PTC 用量) / Standard 用量 × 100%')
    bars = ax.barh(LABELS, rates, .55, color=[BLUE, TEAL]*2)
    ax.bar_label(bars, labels=[f'{r:.2f}%' for r in rates], padding=6)
    ax.invert_yaxis()
    ax.set_xlim(min(0, min(rates)*1.3), 110)
    ax.axvline(0, color=INK, lw=.6)
    save(fig, '02-savings.png')

    fig, ax = panel('输入与输出 Token 构成', '条形长度表示实际用量，右侧数字依次为输入和输出 Token。', 7)
    y = [i + i//2*.35 for i in range(8)]
    ax.barh(y, [r[2] for r in rows], .72, color=BLUE, label='输入')
    ax.barh(y, [r[3] for r in rows], .72, left=[r[2] for r in rows], color=TEAL, label='输出')
    ax.set_yticks(y, [LABELS[i//2] + ('  Standard' if i%2 == 0 else '  PTC') for i in range(8)], fontsize=10)
    ax.invert_yaxis()
    peak = max(r[0] for r in rows)
    ax.set_xlim(0, peak*1.35)
    for pos, (t, _, a, b) in zip(y, rows):
        ax.text(t + peak*.015, pos, f'{a:,} + {b:,}', va='center', fontsize=10)
    fig.legend(loc='upper right', bbox_to_anchor=(.96,.97), frameon=False, ncol=2)
    save(fig, '03-breakdown.png')
    print(out.resolve())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='Existing verified experiment directory')
    draw(parser.parse_args().output)
