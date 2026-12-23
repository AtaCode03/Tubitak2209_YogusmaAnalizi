"""Sonradan belirlenen 0 sn / 15 dk seçenekleri için keşifsel duyarlılık özeti."""

import csv
import sqlite3
from contextlib import closing
from pathlib import Path

from core.windows import VARIABLES
from offline.events import find_events
from offline.labels import utc
from offline.report_experiments import (
    AFTER, BEFORE, BREAKS, DATABASE, OUTPUT, interventions, read_blocks, suitability,
)
from offline.split_data import RESEARCH_CONFIG
from offline.evaluate_experiments import seconds
import json


def main():
    config = json.loads(RESEARCH_CONFIG.read_text(encoding='utf-8'))
    multiplier = config['max_measurement_age_median_multiplier'] + 0.05
    result = []
    with closing(sqlite3.connect(DATABASE.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        for exp in db.execute('SELECT * FROM experiments WHERE ended_at IS NOT NULL ORDER BY id').fetchall():
            rows = db.execute('SELECT * FROM measurements WHERE experiment_id=? ORDER BY measured_at', (exp['id'],)).fetchall()
            raw = {seconds(r['measured_at']): tuple(r[v] for v in VARIABLES) for r in rows}
            events = db.execute('SELECT * FROM experiment_events WHERE experiment_id=? ORDER BY started_at,id', (exp['id'],)).fetchall()
            actions = interventions(events)
            breaks = [seconds(r['started_at']) for r in events if r['event_type'] in BREAKS]
            _, blocks = read_blocks(raw, breaks, multiplier)
            primary = suitability(exp, raw, blocks, actions)
            exploratory = suitability(exp, raw, blocks, actions, after_seconds=900)
            counts = [sum(len(find_events(b, duration)) for b in blocks) for duration in (0, 120)]
            result.append((exp['id'], primary['scenario'], primary['decision'], exploratory['decision'],
                           *counts, round(exploratory['before'] / 60, 2) if exploratory['before'] is not None else '',
                           round(exploratory['after'] / 60, 2) if exploratory['after'] is not None else '',
                           ' | '.join(exploratory['reasons'])))
    output = OUTPUT.parent / 'Kesifsel_Duyarlilik_0sn_15dk'
    output.mkdir(parents=True, exist_ok=True)
    with (output / 'deney_karsilastirma.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f, delimiter=';')
        writer.writerow(('Deney', 'Senaryo', 'Başvuru uygunluğu', '15 dk takip uygunluğu', '0 sn negatif dizi',
                         '120 sn risk olayı', 'Önce (dk)', 'Sonra (dk)', 'Keşifsel gerekçeler'))
        writer.writerows(result)
    (output / 'Aciklama.md').write_text(
        '# Keşifsel duyarlılık analizi\n\n'
        'Bu analiz deneyler tamamlandıktan sonra hazırlanmıştır. Başvurunun ana koşulları 120 saniye negatif DPU, '
        'işlem öncesi 15 ve sonrası 20 dakika kayıttır. Alternatifte negatif ölçüm için süre koşulu aranmaz; '
        'işlem sonrası takip 15 dakika kabul edilir. Diğer uygunluk koşulları korunur. '
        'Kontrollerde toplam kesintisiz süre 30 dakika olarak ele alınır. '
        'Negatif dizinin kayıt sonunda kesilmesi gerçek olay süresini belirsiz bırakır. '
        'Bu sonuçlar ana hipotezin bağımsız doğrulaması değildir.\n\n'
        'Yeniden üretme: `python -m offline.report_exploratory`\n', encoding='utf-8')
    print(output)
    print('Kayıt:', len(result), 'Alternatif uygun:', sum(r[3] == 'Uygun ana deneme' for r in result))


if __name__ == '__main__':
    main()
