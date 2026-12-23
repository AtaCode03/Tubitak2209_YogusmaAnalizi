"""Yayımlanan deney kutusu kayıtlarından sonuç raporu tablolarını ve grafiklerini üretir."""

import argparse
import csv
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from html import escape
from math import ceil, floor
from pathlib import Path
from statistics import median

from core.contracts import Measurement
from core.methods import linear_trend, threshold
from core.physics import calculate_measurement
from core.windows import VARIABLES, grid_windows
from offline.evaluate_experiments import score_method, seconds
from offline.evaluate_test import DPU_SLOPE, split_at_breaks
from offline.events import Sample, continuity_blocks, find_events
from offline.freeze_configuration import DEFAULT_FROZEN, sha256
from offline.labels import label_at, utc
from offline.metrics import ratio
from offline.split_data import RESEARCH_CONFIG
from runtime.timeutil import format_tr
from storage.database import ROOT

DATABASE = ROOT / 'published/experiments.sqlite3'
T4_REPORT = ROOT / 'raporaeklenecekler/03_Tablolar_ve_Kanitlar/Adim_06_T4_parametre_aramasi.json'
OUTPUT = ROOT / 'raporaeklenecekler/05_Sonuclar_ve_Ciktilar/Deney_Kutusu'
METHODS = {'threshold': 'Güvenlik paylı eşik', 'linear': 'Doğrusal eğim', 'random_forest': 'Random Forest'}
SCENARIOS = {'control': 'Müdahalesiz kontrol', 'lid_open': 'Kapak açılması', 'warm_product': 'Ilık ürün eklenmesi',
             'unclear': 'Senaryosu belirsiz'}
# Proje ekibinin 22.12.2026 tarihli beyanı; özgün veritabanı kaydı değiştirilmez.
PILOTS = {1, 2, 3, 4}
CONFIRMED_SCENARIOS = {7: 'control'}
BEFORE, AFTER, LID_TARGET, REPETITIONS = 900, 1200, 15, 3
# Alış zamanındaki mikrosaniyelik oynama, tek paket kaybını (tam iki aralık) rastgele
# boşluk saydırmasın diye iki kat sınırına aralığın %5'i kadar pay eklenir.
JITTER = 0.05
# "Veri kesintisi" ve "Eksik paket" yazılım durumlarıdır; etkileri zaman boşluğu kuralıyla ölçülür.
BREAKS = {'Geçersiz paket', 'ESP32 yeniden başladı'}
UNDEFINED = 'hesaplanamadı'


def interventions(events):
    """Kapanış ve çıkarma işlemleri aynı olay türüyle kaydedildiği için notlardan ayrılır."""
    result = []
    for row in events:
        note = row['description'].casefold()
        if row['event_type'] == 'Kapak kapatıldı' or (row['event_type'] == 'Kapak açıldı' and 'kapat' in note):
            kind = 'close'
        elif row['event_type'] == 'Kapak açıldı':
            kind = 'open'
        elif row['event_type'] == 'Ilık ürün eklendi':
            kind = 'remove' if 'çıkar' in note else 'add'
        else:
            continue
        result.append((kind, seconds(row['started_at'])))
    return result


def lid_periods(actions):
    periods, opened = [], None
    for kind, time in actions:
        if kind == 'open' and opened is None:
            opened = time
        elif kind == 'close' and opened is not None:
            periods.append((opened, time))
            opened = None
    if opened is not None:
        periods.append((opened, None))
    return periods


def read_blocks(raw, breaks, multiplier):
    nominal, blocks = continuity_blocks([Sample(t, v[-1]) for t, v in raw.items()], multiplier)
    return nominal, list(split_at_breaks(blocks, breaks)) if blocks else []


def negative_runs(blocks):
    """0 saniye koşuluyla tüm negatif diziler; sonu kayıt veya blok sınırına denk gelen dizi sansürlüdür."""
    for block in blocks:
        for run in find_events(block, 0):
            minimum = min(s.dpu for s in block if run.start <= s.timestamp <= run.end)
            confirmed = next((s.timestamp for s in block if s.timestamp >= run.start + 120
                              and s.timestamp <= run.end), None)
            yield dict(run=run, minimum=minimum, confirmed=confirmed, censored=run.end == block[-1].timestamp)


def responses(blocks, actions):
    """Her müdahaleden sonraki en düşük DPU; takip, sonraki müdahalede veya kesintisiz bölümün sonunda biter."""
    starts = sorted([('open', t) for t, _ in lid_periods(actions)] + [a for a in actions if a[0] in ('add', 'remove')],
                    key=lambda item: item[1])
    for index, (kind, start) in enumerate(starts):
        if kind == 'remove':
            continue
        stop = starts[index + 1][1] if index + 1 < len(starts) else float('inf')
        block = next((b for b in blocks if b[0].timestamp <= start < b[-1].timestamp), ())
        after = [s for s in block if start < s.timestamp <= stop]
        if after:
            before = [s for s in block if s.timestamp <= start][-1]
            lowest = min(after, key=lambda s: s.dpu)
            yield dict(kind=kind, start=start, before=before.dpu, lowest=lowest.dpu, delay=lowest.timestamp - start,
                       last=after[-1].dpu, followed=after[-1].timestamp - start)


def suitability(experiment, raw, blocks, actions, after_seconds=AFTER):
    pilot = experiment['id'] in PILOTS
    scenario, reasons = CONFIRMED_SCENARIOS.get(experiment['id'], experiment['scenario']), []
    result = dict(pilot=pilot, before=None, after=None, baseline_dpu=None, longest=0, intervention=None)
    if not raw:
        return dict(result, decision='Ölçümsüz kayıt', scenario=scenario,
                    reasons=['Hiç ölçüm yok; süre '
                             f"{seconds(experiment['ended_at']) - seconds(experiment['started_at']):.0f} sn"])
    result['longest'] = max(block[-1].timestamp - block[0].timestamp for block in blocks)
    start = next((t for kind, t in actions if kind == ('add' if scenario == 'warm_product' else 'open')), None)
    if scenario == 'control':
        if actions:
            reasons.append('Kontrolde müdahale kaydı var')
        if result['longest'] < BEFORE + after_seconds:
            reasons.append(f"En uzun kesintisiz bölüm {text(result['longest'] / 60, 1)} dk (<{(BEFORE + after_seconds) / 60:g} dk)")
        reasons.append('Kontrol başlangıcı işaretlenmemiş')
        if scenario != experiment['scenario']:
            reasons.append(f"Kayıtta '{SCENARIOS[experiment['scenario']]}' seçilmiş; kontrol olduğunu proje ekibi doğruladı")
    elif start is None:
        scenario = 'unclear'
        reasons.append(f"Senaryo '{SCENARIOS[experiment['scenario']]}' seçilmiş, müdahale kaydı yok")
    else:
        block = next((b for b in reversed(blocks) if b[0].timestamp <= start), None)
        before = [s for s in block or () if s.timestamp <= start]
        end = block[-1].timestamp if block else start
        result.update(intervention=start, before=start - before[0].timestamp if before else 0,
                      after=max(0, end - start), baseline_dpu=before[-1].dpu if before else None)
        if result['before'] < BEFORE:
            reasons.append(f"Müdahale öncesi kesintisiz kayıt {text(result['before'] / 60, 1)} dk (<15 dk)")
        if result['after'] < after_seconds:
            reasons.append(f"Müdahale sonrası kesintisiz kayıt {text(result['after'] / 60, 1)} dk (<{after_seconds / 60:g} dk)")
        if result['baseline_dpu'] is None or result['baseline_dpu'] <= 0:
            reasons.append('Müdahale öncesi DPU pozitif değil')
        periods = lid_periods(actions)
        for opened, closed in periods:
            if closed is None:
                reasons.append('Kapağın kapanışı kaydedilmemiş')
            elif abs(closed - opened - LID_TARGET) > 5:
                reasons.append(f'Kapak {closed - opened:.0f} sn açık kalmış (hedef 15 sn)')
        if scenario == 'warm_product' and not periods:
            reasons.append('Kapak açılış/kapanış zamanı kaydedilmemiş')
        if len(periods) > 1:
            reasons.append(f'Aynı denemede kapak {len(periods)} kez açılmış')
        if any(kind == 'remove' for kind, _ in actions):
            reasons.append('Ürün takip süresi dolmadan çıkarılmış')
    decision = 'Ön deneme' if pilot else 'Yetersiz kayıt' if reasons else 'Uygun ana deneme'
    return dict(result, scenario=scenario, decision=decision, reasons=reasons)


def analyze(db, experiment, config, selected, multiplier):
    identity = experiment['id']
    rows = db.execute('SELECT * FROM measurements WHERE experiment_id=? ORDER BY measured_at', (identity,)).fetchall()
    if len({row['series_id'] for row in rows}) > 1:
        raise ValueError(f'Deney {identity}: birden fazla sensör serisi')
    raw = {seconds(row['measured_at']): tuple(row[v] for v in VARIABLES) for row in rows}
    events = [dict(r) for r in db.execute(
        'SELECT * FROM experiment_events WHERE experiment_id=? ORDER BY started_at, id', (identity,))]
    actions = interventions(events)
    breaks = [seconds(row['started_at']) for row in events if row['event_type'] in BREAKS]
    nominal, blocks = read_blocks(raw, breaks, multiplier)
    step = config['prediction_step_seconds']
    grid, sensitivity = {}, {d: 0 for d in (0, config['event_min_duration_seconds'], 300)}
    references = []
    for block in blocks:
        found = {d: find_events(block, d) for d in sensitivity}
        for d, items in found.items():
            sensitivity[d] += len(items)
        references.extend(found[120])
        starts = [event.start for event in found[120]]
        readings = ((s.timestamp, raw[s.timestamp]) for s in block)
        for tick, values, windows in grid_windows(readings, step, config['windows_minutes'], nominal * multiplier):
            if values is not None and values[-1] > 0:
                grid[tick] = (windows, {h: label_at(tick, h * 60, 120, block[-1].timestamp, None, starts)[0]
                                        for h in config['horizons_minutes']})
    predictions = db.execute('''SELECT p.*, m.measured_at, m.dpu_c, s.method, s.horizon_minutes, s.parameters_json
        FROM predictions p JOIN measurements m ON m.id=p.measurement_id JOIN method_settings s ON s.id=p.setting_id
        WHERE m.experiment_id=? ORDER BY p.predicted_at, p.id''', (identity,)).fetchall()
    horizons = {row['horizon_minutes'] for row in predictions}
    if len(horizons) > 1:
        raise ValueError(f'Deney {identity}: birden fazla tahmin süresi')
    horizon = horizons.pop() if horizons else None
    methods = {name: [] for name in METHODS}
    checks = dict(lookahead=0, stale=0, settings=0, threshold=0, linear=0, linear_checked=0, physics=0)
    for row in rows:
        computed = calculate_measurement(Measurement(row['series_id'], datetime.fromisoformat(row['measured_at']),
                                                     *(row[v] for v in VARIABLES[:3])))
        checks['physics'] += abs(computed.dpu_c - row['dpu_c']) > 1e-6
    for row in predictions:
        name, tick, parameters = row['method'], seconds(row['predicted_at']), json.loads(row['parameters_json'])
        windows, labels = grid.get(tick, ({}, {}))
        methods[name].append(dict(row, tick=tick, risk=bool(row['risk']), label=labels.get(horizon), windows=windows))
        age = tick - seconds(row['measured_at'])
        checks['lookahead'] += age < 0
        checks['stale'] += age > nominal * multiplier
        checks['settings'] += parameters != selected[str(horizon)][name]['parameters']
        if name == 'threshold':
            checks['threshold'] += threshold.predict(row['dpu_c'], parameters['margin_c']) != bool(row['risk'])
        if name == 'linear' and parameters['window_minutes'] in windows:
            checks['linear_checked'] += 1
            slope = windows[parameters['window_minutes']][DPU_SLOPE]
            checks['linear'] += linear_trend.predict(row['dpu_c'], slope, horizon) != bool(row['risk'])
    recorded = {name: {row['tick'] for row in items} for name, items in methods.items()}
    for items in methods.values():
        for row in items:
            row['common'] = (len(row['windows']) == len(config['windows_minutes'])
                             and all(row['tick'] in ticks for ticks in recorded.values()))
    first, last = (min(raw), max(raw)) if raw else (0, -1)
    expected = max(0, floor(last / step) - ceil(first / step) + 1)
    return dict(experiment=dict(experiment), raw=raw, blocks=blocks, nominal=nominal, actions=actions, horizon=horizon,
                runs=list(negative_runs(blocks)), references=references, sensitivity=sensitivity, methods=methods,
                expected=expected, checks=checks, suitability=suitability(experiment, raw, blocks, actions))


def evaluate_rows(items, references, horizon, minimum, step):
    result = score_method(items, step, references, horizon, minimum if minimum is not None else float('inf'))
    if minimum is None:
        result['display'].update(timely_events=None, timely_using_last_nonnegative=None)
    return result


def summarize(analyses, minimum, step):
    """Oranları ortalamak yerine sayıları toplar; süreler karıştırılmaz."""
    rows = []
    for horizon in (5, 10, 15):
        chosen = [a for a in analyses if a['horizon'] == horizon]
        for name in METHODS:
            scored = [evaluate_rows(a['methods'][name], a['references'], horizon, minimum, step) for a in chosen]
            count = {k: sum(s['records'][k] for s in scored) for k in ('tp', 'fp', 'fn', 'tn', 'false_alarm_periods',
                                                                       'false_alarm_duration_seconds')}
            shown = {k: sum(s['display'][k] for s in scored) for k in ('eligible_events', 'warned_events', 'missed_events')}
            leads = [s['display']['median_lead_seconds'] for s in scored if s['display']['median_lead_seconds'] is not None]
            if len(leads) > 1:
                raise NotImplementedError('Birden çok deneyde uyarı var; medyan ham sürelerden hesaplanmalı')
            items = [row for a in chosen for row in a['methods'][name]]
            timely = None if minimum is None else sum(s['display']['timely_events'] for s in scored)
            tp, fp, fn = count['tp'], count['fp'], count['fn']
            rows.append(dict(
                horizon=horizon, method=name, experiments=[a['experiment']['id'] for a in chosen],
                expected=sum(a['expected'] for a in chosen), recorded=len(items),
                missing=sum(a['expected'] for a in chosen) - len(items), warnings=sum(r['risk'] for r in items),
                unknown_label=sum(r['label'] is None for r in items),
                known_label=sum(r['label'] is not None for r in items),
                known_not_common=sum(r['label'] is not None and not r['common'] for r in items),
                common=sum(r['label'] is not None and r['common'] for r in items), **count,
                precision=ratio(tp, tp + fp), recall=ratio(tp, tp + fn), f1=ratio(2 * tp, 2 * tp + fp + fn), **shown,
                warned_rate=ratio(shown['warned_events'], shown['eligible_events']),
                timely_rate=None if timely is None else ratio(timely, shown['eligible_events']),
                median_lead=median(leads) if leads else None))
    return rows


def paired_rows(analysis):
    """Ek betimsel tablo: eşik ve Random Forest'ın birlikte karar verdiği, etiketi belli adımlar."""
    left, right = ({r['tick']: r for r in analysis['methods'][m] if r['label'] is not None}
                   for m in ('threshold', 'random_forest'))
    return [(left[t], right[t]) for t in sorted(left.keys() & right.keys())]


def text(value, digits=2):
    if value is None:
        return UNDEFINED
    if isinstance(value, float):
        return f'{value:.{digits}f}'.replace('.', ',')
    return str(value)


def tr(time):
    return format_tr(utc(time), '%d.%m.%Y %H:%M:%S')


def clock(time):
    return format_tr(utc(time), '%H:%M:%S')


def minutes(value):
    return '–' if value is None else text(value / 60, 1)


def action_near(actions, start):
    names = {'open': 'Kapak açılması', 'add': 'Ilık ürün eklenmesi', 'close': 'Kapak kapanışı', 'remove': 'Ürün çıkarılması'}
    past = [(k, t) for k, t in actions if t <= start and k in ('open', 'add')]
    return f'{names[past[-1][0]]}, {clock(past[-1][1])} ({start - past[-1][1]:.0f} sn önce)' if past else 'Yok'


def build_tables(analyses, summary, strict, minimum, step):
    tables = {}
    rows = []
    for a in analyses:
        e, s = a['experiment'], a['suitability']
        rows.append((e['id'], e['description'], SCENARIOS[e['scenario']], SCENARIOS[s['scenario']], tr(seconds(e['started_at'])), len(a['raw']),
                     text((max(a['raw']) - min(a['raw'])) / 60, 1) if a['raw'] else '0', minutes(s['longest']),
                     minutes(s['before']), minutes(s['after']), a['horizon'] or '–', s['decision'], '; '.join(s['reasons'])))
    tables['01_deney_uygunluk'] = ('Deney uygunluğu', ('Deney', 'Not', 'Kayıtlı senaryo', 'Değerlendirilen senaryo', 'Başlangıç (TR)', 'Ölçüm',
        'Kayıt (dk)', 'En uzun kesintisiz (dk)', 'Müdahale öncesi (dk)', 'Müdahale sonrası (dk)', 'Tahmin süresi (dk)',
        'Karar', 'Gerekçe'), rows)
    rows, short = [], []
    for a in analyses:
        for item in a['runs']:
            run = item['run']
            base = (a['experiment']['id'], tr(run.start))
            tail = (text(run.end - run.start, 0), text(item['minimum']), action_near(a['actions'], run.start))
            if item['confirmed'] is not None:
                rows.append((*base, tr(item['confirmed']), *tail))
            else:
                short.append((*base, tr(run.end), *tail,
                              'Kayıt negatifken bitti; 120 sn koşulu belirlenemez' if item['censored']
                              else 'DPU yeniden sıfır veya üstüne çıktı'))
    tables['02_risk_olaylari'] = ('Risk olayları (en az 120 sn negatif DPU)', ('Deney', 'İlk negatif ölçüm (TR)',
        '120 sn koşulunun sağlandığı an (TR)', 'Süre (sn)', 'En düşük DPU (°C)', 'İlgili müdahale'), rows)
    tables['03_kisa_negatif_bolumler'] = ('120 saniyeyi karşılamayan negatif bölümler', ('Deney', 'İlk negatif ölçüm (TR)',
        'Son negatif ölçüm (TR)', 'Süre (sn)', 'En düşük DPU (°C)', 'İlgili müdahale', 'Bitiş durumu'), short)
    header = ('Tahmin süresi (dk)', 'Yöntem', 'Deneyler', 'Ortak adım', 'TP', 'FP', 'FN', 'TN', 'Kesinlik', 'Duyarlılık', 'F1',
              'Değerlendirilebilir olay', 'Önceden uyarılan oranı', 'Asgari süreyi sağlayan oranı', 'Kaçırılan olay',
              'Yanlış alarm', 'Yanlış alarm süresi (sn)', 'Erken uyarı medyanı (sn)')

    def metric_row(r):
        return (r['horizon'], METHODS[r['method']], ', '.join(f'#{i}' for i in r['experiments']) or '–', r['common'],
                r['tp'], r['fp'], r['fn'], r['tn'], text(r['precision']), text(r['recall']), text(r['f1']),
                r['eligible_events'], text(r['warned_rate']), text(r['timely_rate']), r['missed_events'],
                r['false_alarm_periods'], r['false_alarm_duration_seconds'], text(r['median_lead']))
    tables['04_yontem_karsilastirma'] = ('Üç yöntemin ortak adımlarda karşılaştırması', header, [metric_row(r) for r in summary])
    tables['05_karar_dokumu'] = ('Kaydedilmiş kararların dökümü', ('Tahmin süresi (dk)', 'Yöntem', 'Beklenen adım',
        'Kaydedilmiş karar', 'Karar üretilemeyen adım', 'Uyarı', 'Etiketi belirlenemeyen', 'Etiketi belli',
        'Etiketi belli, ortak koşul dışında', 'Ortak adım'),
        [(r['horizon'], METHODS[r['method']], r['expected'], r['recorded'], r['missing'], r['warnings'], r['unknown_label'],
          r['known_label'], r['known_not_common'], r['common']) for r in summary])
    rows = []
    for scenario, label in SCENARIOS.items():
        members = [a for a in analyses if a['suitability']['scenario'] == scenario and a['raw']]
        for r in summarize(members, minimum, step):
            if r['experiments']:
                rows.append((label, *metric_row(r)))
    tables['06_senaryo_sonuclari'] = ('Senaryo bazında sonuçlar', ('Senaryo', *header), rows)
    rows = []
    for a in analyses:
        if not a['raw']:
            rows.append((a['experiment']['id'], SCENARIOS[a['suitability']['scenario']], '–', *['–'] * 9))
            continue
        pairs = paired_rows(a)
        low = min(v[-1] for v in a['raw'].values())
        rows.append((a['experiment']['id'], SCENARIOS[a['suitability']['scenario']], a['horizon'], text(low),
                     a['sensitivity'][0], a['sensitivity'][120], a['sensitivity'][300],
                     '/'.join(str(len(a['methods'][m])) for m in METHODS), a['expected'],
                     sum(r['risk'] for items in a['methods'].values() for r in items),
                     '/'.join(str(sum(r['label'] is not None for r in a['methods'][m])) for m in METHODS),
                     f"{len(pairs)} ({sum(x['label'] == x['risk'] == 0 for x, _ in pairs)}/"
                     f"{sum(y['label'] == y['risk'] == 0 for _, y in pairs)})"))
    tables['07_deney_sonuclari'] = ('Deney bazında sonuçlar', ('Deney', 'Senaryo', 'Tahmin süresi (dk)', 'En düşük DPU (°C)',
        'Negatif dizi (0 sn)', 'Risk olayı (120 sn)', 'Olay (300 sn)', 'Kaydedilmiş karar eşik/eğim/RF', 'Beklenen adım',
        'Uyarı', 'Etiketi belli karar eşik/eğim/RF', 'Eşik–RF birlikte, etiketi belli (TN eşik/RF)'), rows)
    known = [sum(r['label'] is not None for a in group for r in a['methods']['threshold']) for group in (analyses, strict)]
    tables['08_bosluk_kurali_duyarliligi'] = ('Boşluk kuralı duyarlılığı', ('Boşluk sınırı', 'Etiketi belli eşik kararı',
        'Risk olayı (120 sn)', 'Ortak adım'), [(name, value, sum(len(a['references']) for a in group),
        sum(r['label'] is not None and r['common'] for a in group for items in a['methods'].values() for r in items))
        for name, value, group in (('2 × medyan + %5 zaman oynaması payı (ana)', known[0], analyses),
                                   ('Tam 2 × medyan', known[1], strict))])
    names = {'open': 'Kapak açılması', 'add': 'Ilık ürün eklenmesi'}
    tables['10_mudahale_tepkisi'] = ('Müdahaleden sonra DPU değişimi (betimsel)', ('Deney', 'Durum', 'Müdahale',
        'Müdahale zamanı (TR)', 'Önceki son DPU (°C)', 'Sonraki en düşük DPU (°C)', 'Düşüş (°C)',
        'En düşük değere kadar geçen süre (sn)', 'Takip sonundaki DPU (°C)', 'Takip süresi (dk)'),
        [(a['experiment']['id'], a['suitability']['decision'], names[r['kind']], tr(r['start']), text(r['before']),
          text(r['lowest']), text(r['before'] - r['lowest']), text(r['delay'], 0), text(r['last']), minutes(r['followed']))
         for a in analyses for r in responses(a['blocks'], a['actions'])])
    return tables


INK, MUTED, GRID, BLUE, AMBER, RED = '#0b0b0b', '#52514e', '#e1e0d9', '#2a78d6', '#eda100', '#d03b3b'


def label(x, y, value, size=12, color=INK, anchor='start', weight='normal'):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(value)}</text>')


def svg(width, height, parts, description):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'role="img" font-family="Segoe UI, Arial, sans-serif"><title>{escape(description)}</title>'
            f'<rect width="100%" height="100%" fill="#ffffff"/>' + '\n'.join(parts) + '</svg>\n')


def panel(a, top, span, low, high, width=900, height=150, left=56):
    right, origin = width - 20, min(a['raw'])
    x = lambda t: left + (t - origin) / 60 / span * (right - left)
    y = lambda v: top + 34 + (high - v) / (high - low) * height
    parts = [label(left, top + 12, f"Deney {a['experiment']['id']} · {a['experiment']['description']}", 13, weight='600'),
             label(right, top + 12, f"{tr(origin)} TR · {a['suitability']['decision']}", 11, MUTED, 'end')]
    for value in range(ceil(low / 5) * 5, floor(high) + 1, 5):
        parts.append(f'<line x1="{left}" x2="{right}" y1="{y(value):.1f}" y2="{y(value):.1f}" '
                     f'stroke="{RED if value == 0 else GRID}" stroke-width="1"/>')
        parts.append(label(left - 8, y(value) + 4, str(value).replace('-', '−'), 11, MUTED, 'end'))
    for minute in range(0, floor(span) + 1, 5):
        parts.append(label(x(origin + minute * 60), y(low) + 15, str(minute), 11, MUTED, 'middle'))
    for opened, closed in lid_periods(a['actions']):
        stop = closed if closed is not None else opened
        parts.append(f'<rect x="{x(opened):.1f}" y="{y(high):.1f}" width="{max(2, x(stop) - x(opened)):.1f}" '
                     f'height="{height}" fill="{AMBER}" fill-opacity="0.35"/>')
        parts.append(label(x(opened) - 4, y(high) + 11, f'Kapak açık {stop - opened:.0f} sn', 11, INK, 'end'))
    for kind, time in a['actions']:
        if kind in ('add', 'remove'):
            parts.append(f'<line x1="{x(time):.1f}" x2="{x(time):.1f}" y1="{y(high):.1f}" y2="{y(low):.1f}" '
                         f'stroke="{AMBER}" stroke-width="2"/>')
            crowded = any(0 < x(t) - x(time) < 80 for k, t in a['actions'] if k in ('add', 'remove'))
            parts.append(label(x(time) + (-5 if crowded else 5), y(high) + 11,
                               'Ürün eklendi' if kind == 'add' else 'Ürün çıkarıldı', 11, anchor='end' if crowded else 'start'))
    for block in a['blocks']:
        points = ' '.join(f'{x(s.timestamp):.1f},{y(s.dpu):.1f}' for s in block)
        if len(block) == 1:
            points += ' ' + points
        parts.append(f'<polyline points="{points}" fill="none" stroke="{BLUE}" stroke-width="2" '
                     'stroke-linejoin="round" stroke-linecap="round"/>')
    return parts


def scenario_chart(members, title):
    values = [v[-1] for a in members for v in a['raw'].values()]
    low, high = min(-1, floor(min(values)) - 1), ceil(max(values)) + 3
    span = max((max(a['raw']) - min(a['raw'])) / 60 for a in members)
    parts = [label(20, 26, title, 16, weight='600'),
             label(20, 45, 'Yatay eksen: ilk ölçümden itibaren dakika. Dikey eksen: DPU (°C). Kırmızı çizgi: DPU = 0. '
                   'Kopuk çizgi: veri boşluğu.', 12, MUTED)]
    for index, a in enumerate(members):
        parts += panel(a, 66 + index * 218, span, low, high)
    return svg(900, 66 + len(members) * 218, parts, title)


def lead_chart(analyses):
    """Uyarı süresi yoksa, bunun nedenini negatif DPU görülen denemelerin karar adımlarıyla gösterir."""
    members = [a for a in analyses if a['runs']]
    title = 'Erken uyarı süresi hesaplanamadı: risk olayı ve uyarı yok'
    parts = [label(20, 26, title, 16, weight='600')]
    top = 48
    for a in members:
        run = a['runs'][0]['run']
        begin = run.start - 900
        x = lambda t: 170 + (t - begin) / 1080 * 700
        parts.append(label(20, top + 8, f"#{a['experiment']['id']}: ilk negatif DPU {clock(run.start)} TR; "
                           f"tahmin süresi {a['horizon']} dk", 12, MUTED))
        for index, name in enumerate(METHODS):
            y = top + 48 + index * 32
            parts.append(label(160, y + 4, METHODS[name], 12, INK, 'end'))
            parts.append(f'<line x1="170" x2="870" y1="{y}" y2="{y}" stroke="{GRID}"/>')
            shown = [r for r in a['methods'][name] if begin <= r['tick'] <= run.end]
            for row in shown:
                fill = BLUE if row['risk'] else '#ffffff'
                parts.append(f'<circle cx="{x(row["tick"]):.1f}" cy="{y}" r="5" fill="{fill}" stroke="{BLUE}" stroke-width="2"/>')
            if not shown:
                parts.append(label(180, y - 5, 'Karar yok: 15 dakikalık geçmiş dolmadı', 11, MUTED))
        bottom = top + 130
        parts.append(f'<rect x="{x(run.start):.1f}" y="{top + 30}" width="{x(run.end) - x(run.start):.1f}" height="100" '
                     f'fill="{RED}" fill-opacity="0.2"/>')
        parts.append(label(x(run.start), top + 25, f'DPU < 0 ({run.end - run.start:.0f} sn)', 11))
        for opened, _ in lid_periods(a['actions']):
            if opened >= begin:
                parts.append(f'<line x1="{x(opened):.1f}" x2="{x(opened):.1f}" y1="{top + 30}" y2="{bottom}" '
                             f'stroke="{AMBER}" stroke-width="2"/>')
                parts.append(label(x(opened) - 4, top + 25, 'Kapak açıldı', 11, INK, 'end'))
        for minute in range(-15, 1, 5):
            parts.append(label(x(run.start + minute * 60), bottom + 16, str(minute).replace('-', '−'), 11, MUTED, 'middle'))
        parts.append(label(520, bottom + 34, 'İlk negatif ölçüme göre dakika', 11, MUTED, 'middle'))
        top += 190
    parts.append(label(20, top + 4, 'Boş daire: "risk yok" kararı. Dolu daire: uyarı.', 12, MUTED))
    return svg(900, top + 20, parts, title)


def markdown(tables):
    parts = ['# Deney kutusu sonuç tabloları', '',
             'Bu dosya `offline.report_experiments` tarafından üretilir; elle düzenlenmez. Zamanlar TR (UTC+3).',
             '"hesaplanamadı": paydası sıfır olan veya gerekli ölçümü bulunmayan değer.', '']
    for number, (title, header, rows) in enumerate(tables.values(), 1):
        parts += [f'## Tablo {number}. {title}', '']
        if rows:
            parts += ['| ' + ' | '.join(header) + ' |', '|' + '---|' * len(header)]
            parts += ['| ' + ' | '.join(str(c).replace('|', '/') for c in row) + ' |' for row in rows]
        else:
            parts.append('Kayıt yok.')
        parts.append('')
    return '\n'.join(parts)


def run(database, output, t4_report=T4_REPORT, frozen=DEFAULT_FROZEN):
    before = sha256(database)
    config = json.loads(RESEARCH_CONFIG.read_text(encoding='utf-8'))
    selected = {h: row['selected'] for h, row in
                json.loads(t4_report.read_text(encoding='utf-8'))['by_horizon_minutes'].items()}
    manifest = frozen / 'manifest.json'
    minimum = (json.loads(manifest.read_text(encoding='utf-8'))['selected']['minimum_intervention_seconds']
               if manifest.is_file() else config['minimum_intervention_seconds'])
    factor, step = config['max_measurement_age_median_multiplier'], config['prediction_step_seconds']
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        experiments = db.execute('SELECT * FROM experiments WHERE ended_at IS NOT NULL ORDER BY id').fetchall()
        analyses, strict = ([analyze(db, e, config, selected, m) for e in experiments] for m in (factor + JITTER, factor))
    measured = [a for a in analyses if a['raw']]
    summary = summarize(measured, minimum, step)
    tables = build_tables(analyses, summary, strict, minimum, step)
    output.mkdir(parents=True, exist_ok=True)
    for name, (_, header, rows) in tables.items():
        with (output / f'{name}.csv').open('w', encoding='utf-8-sig', newline='') as stream:
            csv.writer(stream, delimiter=';').writerows([header, *rows])
    with (output / '09_karar_adimlari.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream, delimiter=';')
        writer.writerow(('Deney', 'Tahmin süresi (dk)', 'Yöntem', 'Karar zamanı (TR)', 'Karar', 'Referans etiket', 'Ortak adım'))
        for a in analyses:
            for name, items in a['methods'].items():
                writer.writerows((a['experiment']['id'], a['horizon'], METHODS[name], tr(r['tick']), int(r['risk']),
                                  'belirlenemedi' if r['label'] is None else r['label'], int(r['common'])) for r in items)
    (output / 'Tablolar.md').write_text(markdown(tables), encoding='utf-8')
    charts = {'grafik_1_kontrol': ('control', 'Müdahalesiz kontrol denemelerinde DPU'),
              'grafik_2_kapak': ('lid_open', 'Kapak açılması denemelerinde DPU'),
              'grafik_3_ilik_urun': ('warm_product', 'Ilık ürün eklenmesi denemelerinde DPU'),
              'grafik_5_belirsiz': ('unclear', 'Müdahale kaydı bulunmayan denemede DPU')}
    for name, (scenario, title) in charts.items():
        members = [a for a in measured if a['suitability']['scenario'] == scenario]
        if members:
            (output / f'{name}.svg').write_text(scenario_chart(members, title), encoding='utf-8')
    (output / 'grafik_4_erken_uyari.svg').write_text(lead_chart(analyses), encoding='utf-8')
    if sha256(database) != before:
        raise RuntimeError('Kaynak veritabanı analiz sırasında değişti')
    checks = {key: sum(a['checks'][key] for a in analyses) for key in analyses[0]['checks']}
    report = dict(database_sha256=before, settings_frozen=manifest.is_file(), minimum_intervention_seconds=minimum,
                  consistency_errors=checks, summary=summary,
                  suitable={s: sum(a['suitability']['scenario'] == s and a['suitability']['decision'] == 'Uygun ana deneme'
                                   for a in analyses) for s in ('control', 'lid_open', 'warm_product')},
                  required_repetitions=REPETITIONS)
    (output / 'analiz_ozeti.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=DATABASE)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    report = run(args.database, args.output)
    print(json.dumps({k: v for k, v in report.items() if k != 'summary'}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
