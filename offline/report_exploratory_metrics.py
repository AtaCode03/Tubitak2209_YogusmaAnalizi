"""15 dk takip ve 0 sn negatiflik için keşifsel tahmin değerlendirmesi."""
import csv
import json
import sqlite3
from contextlib import closing

from offline.report_experiments import DATABASE, OUTPUT, METHODS, SCENARIOS, BREAKS, read_blocks, interventions, suitability
from offline.evaluate_experiments import seconds
from offline.events import find_events
from offline.labels import label_at
from offline.split_data import RESEARCH_CONFIG
from core.windows import VARIABLES

TRIALS = {5, 6, 7, 9, 10, 12, 13, 14, 15}


def metrics(pairs):
    tp = sum(p == 1 and y == 1 for p, y in pairs)
    tn = sum(p == 0 and y == 0 for p, y in pairs)
    fp = sum(p == 1 and y == 0 for p, y in pairs)
    fn = sum(p == 0 and y == 1 for p, y in pairs)
    def ratio(a, b):
        return round(a / b, 6) if b else ''
    return dict(N=len(pairs), TP=tp, TN=tn, FP=fp, FN=fn,
                accuracy=ratio(tp + tn, len(pairs)), precision=ratio(tp, tp + fp),
                recall=ratio(tp, tp + fn), F1=ratio(2 * tp, 2 * tp + fp + fn))


def main():
    config = json.loads(RESEARCH_CONFIG.read_text(encoding='utf-8'))
    multiplier = config['max_measurement_age_median_multiplier'] + 0.05
    records = []
    with closing(sqlite3.connect(DATABASE.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        for exp in db.execute('SELECT * FROM experiments WHERE ended_at IS NOT NULL ORDER BY id').fetchall():
            eid = exp['id']
            rows = db.execute('SELECT * FROM measurements WHERE experiment_id=? ORDER BY measured_at', (eid,)).fetchall()
            raw = {seconds(r['measured_at']): tuple(r[v] for v in VARIABLES) for r in rows}
            events = db.execute('SELECT * FROM experiment_events WHERE experiment_id=? ORDER BY started_at,id', (eid,)).fetchall()
            breaks = [seconds(r['started_at']) for r in events if r['event_type'] in BREAKS]
            _, blocks = read_blocks(raw, breaks, multiplier)
            if not blocks:
                continue
            scenario = suitability(exp, raw, blocks, interventions(events), after_seconds=900)['scenario']
            prepared = [(b, [e.start for e in find_events(b, 0)]) for b in blocks]
            predictions = db.execute('''SELECT p.risk,p.predicted_at,m.measured_at,m.dpu_c,s.method,s.horizon_minutes
                FROM predictions p JOIN measurements m ON m.id=p.measurement_id
                JOIN method_settings s ON s.id=p.setting_id WHERE m.experiment_id=?
                ORDER BY p.predicted_at,p.id''', (eid,)).fetchall()
            for p in predictions:
                tick = seconds(p['predicted_at'])
                measured = seconds(p['measured_at'])
                if p['method'] not in METHODS or p['horizon_minutes'] not in (5, 10, 15):
                    continue
                if p['risk'] not in (0, 1) or p['dpu_c'] is None or p['dpu_c'] <= 0 or measured > tick:
                    continue
                match = next(((b, starts) for b, starts in prepared if b[0].timestamp <= tick <= b[-1].timestamp
                              and b[0].timestamp <= measured <= b[-1].timestamp), None)
                if not match:
                    continue
                b, starts = match
                if tick - measured > (config['max_measurement_age_median_multiplier'] + 0.05) * (
                    sorted([y.timestamp-x.timestamp for x,y in zip(b,b[1:])])[len(b[1:])//2] if len(b)>1 else 0):
                    continue
                label, issue = label_at(tick, p['horizon_minutes'] * 60, 0, b[-1].timestamp, None, starts)
                records.append(dict(experiment=eid, scenario=scenario, horizon=p['horizon_minutes'],
                                    method=p['method'], tick=tick, risk=p['risk'], label=label, issue=issue))
    out = OUTPUT.parent / 'Kesifsel_Duyarlilik_0sn_15dk'
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    for scope in ('dokuz_deneme', 'tum_kayitlar'):
        subset = [r for r in records if scope == 'tum_kayitlar' or r['experiment'] in TRIALS]
        for scenario in ('tum', 'control', 'lid_open', 'warm_product', 'unclear'):
            for h in (5, 10, 15):
                for method in METHODS:
                    group = [r for r in subset if r['horizon'] == h and r['method'] == method
                             and (scenario == 'tum' or r['scenario'] == scenario)]
                    known = [(r['risk'], r['label']) for r in group if r['label'] is not None]
                    summary.append(dict(kapsam=scope, senaryo=scenario, dakika=h, yontem=METHODS[method],
                                        kayit=len(group), etiketsiz=len(group)-len(known), **metrics(known)))
    with (out / 'tahmin_metrikleri.csv').open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0]), delimiter=';')
        w.writeheader()
        w.writerows(summary)
    (out / 'Metrik_Notlari.md').write_text(
        '# Keşifsel tahmin metrikleri\n\n'
        'İşlem sonrası takip için 15 dakika alternatifi değerlendirilmiştir. '
        'Tahmin etiketinde herhangi bir negatif DPU başlangıcı kullanılmıştır (0 sn). '
        'Bu eşik deneyler sonrasında seçilmiştir. Başvurudaki 120 saniyelik risk tanımı korunur.\n\n'
        'Metrikler kayıtlı kararlar üzerinden, tahmin anında DPU pozitifken ve tüm tahmin ufku '
        'kesintisiz gözlenebildiğinde hesaplanır. Süresi eksik takipler etiketsizdir. '
        'Yöntemlerin örnek sayıları farklı olabilir. Bu tablo bağımsız veya eşleştirilmiş yöntem karşılaştırması değildir. '
        'Dokuz deneme grubu 5, 6, 7, 9, 10, 12, 13, 14 ve 15 numaralı kayıtları içerir. '
        'Tüm kayıtlar ön denemeleri de içerir. Boş metrik paydanın sıfır olduğunu gösterir.\n\n'
        'Yeniden üretme: `python -m offline.report_exploratory_metrics`\n', encoding='utf-8')
    for row in summary:
        if row['kapsam'] == 'dokuz_deneme' and row['senaryo'] == 'tum':
            print(row)
    print('Output:', out)


if __name__ == '__main__':
    main()
