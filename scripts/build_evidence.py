"""Build descriptive evidence artifacts from the public aggregate JSON records."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / 'evidence'
SURVEY = EVIDENCE / 'SURVEY_SUMMARY.json'
REGISTRY = EVIDENCE / 'PITFALL_EVIDENCE_REGISTRY.json'


def read(path):
    return json.loads(path.read_bytes())


def metrics(group):
    onset = group['randomized_onset']
    yield 'Randomized fault onset', onset['numerator'], onset['denominator']
    for key, label in (
        ('Reports_Active_Time', 'Confirmed normal active time'),
        ('Reports_Wafer_Review_Rate', 'Normal wafer review rate'),
        ('Baseline_Tuning_Fairness', 'Comparable baseline tuning'),
        ('Norm_Ablated', 'Normalization ablation'),
        ('Cross_Campaign_Tested', 'Held-out campaign'),
    ):
        item = group['indicators'][key]
        yield label, item['yes'], item['denominator']


def survey_plot(out):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt

    groups = read(SURVEY)['by_stratum']
    fig, (ax, count_ax) = plt.subplots(1, 2, figsize=(7.05, 3.03), layout='constrained',
                                      sharey=True, gridspec_kw={'width_ratios': (1, 1.05)})
    palette = ('#0072B2', '#D55E00', '#009E73')
    labels = [x[0] for x in metrics(next(iter(groups.values())))]
    for offset, marker, color, group in zip((-.25, 0, .25), ('o', 's', '^'), palette, groups.values()):
        n = group['included_verified_studies']
        ax.scatter([], [], color=color, marker=marker, s=21, label=f'{group["label"]} (n={n})')
        for i, (_, yes, total) in enumerate(metrics(group)):
            y = i + offset
            if total:
                value = 100 * yes / total
                ax.hlines(y, 0, value, color=color, lw=1)
                ax.scatter([value], [y], s=20, color=color, marker=marker, zorder=3)
                ax.annotate(f'{yes}/{total}', (value, y), xytext=(7, 0), textcoords='offset points',
                            va='center', fontsize=7.5, color='#262626')
            else:
                ax.text(1, y, '—', color='#686868', va='center', fontsize=8)
            count_ax.barh(y, n, height=.16, color='#e8e8e8', zorder=2)
            count_ax.barh(y, total, height=.16, color=color, alpha=.86, zorder=3)
    ax.set(yticks=range(len(labels)), yticklabels=labels, ylim=(len(labels)-.45, -.55),
           xlim=(-2.5, 104), xticks=(0, 25, 50, 75, 100), xlabel='Affirmative among codable studies (%)')
    ax.set_axisbelow(True)
    ax.grid(axis='x', color='#d8d8d8', lw=.7)
    ax.tick_params(axis='y', length=0, labelsize=8)
    ax.tick_params(axis='x', labelsize=8)
    ax.xaxis.label.set_size(8)
    ax.spines[['top', 'right', 'left']].set_visible(False)
    count_ax.set(xlim=(0, 11.25), xticks=(0, 2, 4, 6, 8, 10),
                 xlabel='Codable studies (gray shows total stratum size)')
    count_ax.set_axisbelow(True)
    count_ax.grid(axis='x', color='#d8d8d8', lw=.7)
    count_ax.tick_params(axis='y', left=False, labelleft=False)
    count_ax.tick_params(axis='x', labelsize=8)
    count_ax.xaxis.label.set_size(8)
    count_ax.spines[['top', 'right', 'left']].set_visible(False)
    fig.legend(*ax.get_legend_handles_labels(), loc='outside upper center', ncol=3, frameon=False,
               fontsize=7.8, handletextpad=.25, columnspacing=.85)
    fixed = datetime(2000, 1, 1, tzinfo=timezone.utc)
    fig.savefig(out / 'Fig6_literature_prevalence.pdf', metadata={'CreationDate': fixed, 'ModDate': fixed})
    fig.savefig(out / 'Fig6_literature_prevalence.png', dpi=300)
    plt.close(fig)


def tables(output):
    survey = read(SURVEY)
    registry = read(REGISTRY)
    with (output / 'literature_denominators.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(('stratum', 'stratum_size', 'indicator', 'yes', 'codable'))
        for group in survey['by_stratum'].values():
            writer.writerows((group['label'], group['included_verified_studies'], *line)
                             for line in metrics(group))
    with (output / 'pitfall_evidence.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        fields = ('id', 'title', 'scope', 'evidence_design', 'finding', 'recommendation')
        writer.writerow(fields)
        writer.writerows([row[key] for key in fields] for row in registry['pitfalls'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--figure', action='store_true', help='Render the survey chart with Matplotlib.')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    tables(args.output)
    if args.figure:
        survey_plot(args.output)


if __name__ == '__main__':
    main()
