"""Streamlit ekranları ve kayıt oynatma denetimleri."""

import json
from bisect import bisect_right
from datetime import datetime, timedelta, timezone
from html import escape
from statistics import median
from pathlib import Path
from tempfile import TemporaryDirectory

import altair as alt
import pandas as pd
import streamlit as st

from core.contracts import Measurement
from core.physics import calculate_measurement
from core.validation import MeasurementValidationError
from offline.freeze_configuration import DEFAULT_FROZEN, sha256
from offline.split_data import RESEARCH_CONFIG
from runtime import collector
from runtime.mode import is_viewer
from runtime.live_worker import DEMO_DB, DEMO_STATE, LIVE_STATE
from runtime.sources import experiment_database
from runtime.timeutil import TR, format_tr, to_tr, utc_bounds
from runtime.worker import DEFAULT_REPLAY_DATABASE, ROOT
from storage import publish
from storage.database import DEFAULT_DATABASE, connect, initialize
from storage.export_csv import export_experiment
from storage.repositories import add_event, create_experiment, finish_experiment, mark_first_display

METHODS = {'threshold': 'Güvenlik paylı eşik', 'linear': 'Doğrusal eğim', 'random_forest': 'Random Forest'}
SCENARIOS = {'lid_open': 'Kapak açılması', 'warm_product': 'Ilık ürün eklenmesi', 'control': 'Müdahalesiz kontrol'}
MEASURES = {'air_temperature_c': 'Ortam sıcaklığı', 'surface_temperature_c': 'Yüzey sıcaklığı',
            'dew_point_c': 'Çiğ noktası', 'relative_humidity_pct': 'Bağıl nem', 'dpu_c': 'DPU'}
METHOD_COLORS = ['#8D5300', '#AD350B', '#6743A4']
PREDICTION_STEP = json.loads(RESEARCH_CONFIG.read_text(encoding='utf-8'))['prediction_step_seconds']


def list_experiments(path):
    if not path.is_file():
        return []
    with connect(path) as db:
        return [dict(row) for row in db.execute('SELECT * FROM experiments ORDER BY id DESC')]


def experiment_label(row):
    return f"#{row['id']} · {row['description'] or SCENARIOS.get(row['scenario'], row['scenario'])}"


def list_replays(path):
    if not path.is_file():
        return []
    with connect(path) as db:
        return [dict(row) for row in db.execute('''SELECT e.*, MIN(s.horizon_minutes) AS horizon_minutes
            FROM experiments e LEFT JOIN measurements m ON m.experiment_id=e.id
            LEFT JOIN predictions p ON p.measurement_id=m.id LEFT JOIN method_settings s ON s.id=p.setting_id
            WHERE e.scenario='replay' GROUP BY e.id ORDER BY e.id DESC''')]


def replay_label(row):
    start = format_tr(row['started_at'], '%d.%m.%Y')
    horizon = row['horizon_minutes']
    suffix = f' · {horizon} dk tahmin' if horizon is not None else ''
    return f"Örnek kayıt {row['id']} · {start}{suffix}"


def forecast_at(timestamp, current, decisions_by_time, max_age_seconds):
    """Son tamamlanmış tahmin adımını ve eksik kararın açıklamasını döndürür."""
    now = datetime.fromisoformat(timestamp)
    step_epoch = int(now.timestamp()) // PREDICTION_STEP * PREDICTION_STEP
    step = datetime.fromtimestamp(step_epoch, timezone.utc)
    step_key = step.isoformat(timespec='microseconds')
    table = {row['method']: row for row in decisions_by_time.get(step_key, ())}
    if current['dpu_c'] <= 0:
        return {}, 'Mevcut risk durumuna bak', 'Yüzey çiğ noktasında veya altında.', step
    if (now - datetime.fromisoformat(current['measured_at'])).total_seconds() > max_age_seconds:
        return {}, 'Ölçüm güncelleniyor', 'Yeni ölçüm bekleniyor.', step
    if table:
        return table, 'Geçmiş ölçümler birikiyor', 'Bu yöntem için pencere henüz dolmadı.', step
    upcoming = (step + timedelta(seconds=PREDICTION_STEP)).astimezone(TR)
    return {}, 'Sonraki tahmin bekleniyor', f'Bir sonraki adım {upcoming:%H:%M:%S} TR.', step


@st.cache_data(show_spinner=False, max_entries=10)
def replay_data(path, experiment_id, version):
    with connect(path) as db:
        measurements = [dict(row) for row in db.execute('''SELECT * FROM measurements
            WHERE experiment_id=? ORDER BY measured_at, id''', (experiment_id,))]
        predictions = [dict(row) for row in db.execute('''SELECT p.*, s.method, s.horizon_minutes
            FROM predictions p JOIN measurements m ON p.measurement_id=m.id
            JOIN method_settings s ON p.setting_id=s.id WHERE m.experiment_id=? ORDER BY p.predicted_at, p.id''',
            (experiment_id,))]
    return measurements, predictions


def manual_check():
    with st.expander('Elle ölçüm hesabı'):
        with st.form('measurement'):
            air = st.number_input('Ortam sıcaklığı (°C)', value=20.0)
            humidity = st.number_input('Bağıl nem (%)', min_value=0.01, max_value=100.0, value=50.0)
            surface = st.number_input('Elma yüzey sıcaklığı (°C)', value=8.0)
            submitted = st.form_submit_button('Hesapla')
        if submitted:
            try:
                result = calculate_measurement(Measurement('manual', datetime.now(timezone.utc), air, humidity, surface))
            except MeasurementValidationError as exc:
                st.error(str(exc))
                return
            left, right = st.columns(2)
            left.metric('Çiğ noktası', f'{result.dew_point_c:.3f} °C')
            right.metric('DPU', f'{result.dpu_c:.3f} °C')
            st.info(result.current_status)


def recorded_experiments(path):
    if not path.is_file():
        return []
    with connect(path) as db:
        return [dict(row) for row in db.execute('''SELECT * FROM experiments e WHERE EXISTS
            (SELECT 1 FROM measurements WHERE experiment_id=e.id) ORDER BY e.id DESC''')]


def recorded_label(row):
    start = format_tr(row['started_at'], '%d.%m.%Y %H:%M')
    suffix = ' · sürüyor' if row['ended_at'] is None else ''
    return f'Deney {experiment_label(row)} · {start} (TR){suffix}'


def status_band(name, status, timestamp, tone='idle'):
    symbol = {'ok': '●', 'idle': 'Ⅱ', 'error': '!', 'waiting': '…'}[tone]
    st.html(f'<div class="status-band"><strong>{escape(name)}</strong>'
            f'<span class="{tone}">{symbol} {escape(status)}</span>'
            f'<time>{timestamp:%d.%m.%Y} <b>{timestamp:%H:%M:%S}</b> TR</time></div>')


def monitor():
    source, selection = st.columns([3, 2])
    modes = ['Kayıtlı deneyler']
    if not is_viewer():
        modes.extend(['Kayıt oynatma', 'Canlı USB', 'Canlı akış denemesi'])
    mode = source.radio('İzleme kaynağı', modes, horizontal=True)
    if mode in ('Canlı USB', 'Canlı akış denemesi'):
        live_view(demo=mode == 'Canlı akış denemesi')
        return
    recorded = mode == 'Kayıtlı deneyler'
    database = experiment_database() if recorded else DEFAULT_REPLAY_DATABASE
    rows = recorded_experiments(database) if recorded else list_replays(database)
    if not rows:
        st.info('Ölçümü olan deney yok.' if recorded else 'Henüz oynatma kaydı yok.')
    else:
        by_id = {row['id']: row for row in rows}
        label = recorded_label if recorded else replay_label
        experiment_id = selection.selectbox('Deney' if recorded else 'Ticari depo doğrulama verisi (T4)',
                                            tuple(by_id), format_func=lambda value: label(by_id[value]))
        measurements, predictions = replay_data(database, experiment_id, database.stat().st_mtime_ns)
        if measurements:
            name = f'Deney {experiment_label(by_id[experiment_id])}' if recorded else f'Örnek kayıt {experiment_id}'
            playback(database, experiment_id, measurements, predictions, name, recorded)
        else:
            st.info('Bu deneyde ölçüm bulunamadı.')
    manual_check()


@st.fragment(run_every=5)
def live_view(demo):
    path, database = (DEMO_STATE, DEMO_DB) if demo else (LIVE_STATE, DEFAULT_DATABASE)
    name = 'Benzetim' if demo else 'Canlı USB'
    try:
        state = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        status_band(name, 'Henüz başlatılmadı', datetime.now(TR), 'waiting')
        return
    except (PermissionError, json.JSONDecodeError):
        status_band(name, 'Bağlantı güncelleniyor', datetime.now(TR), 'waiting')
        return
    status = state['status']
    last_received = state['last_received_at']
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(last_received)).total_seconds() if last_received else None
    if status == 'receiving' and age is not None and age > 60:
        status = 'disconnected'
    message, tone = {
        'receiving': ('Ölçüm akışı bağlı', 'ok'),
        'disconnected': ('Veri akışı kesildi', 'error'),
        'invalid': ('Geçersiz ölçüm alındı', 'error'),
        'stopped': ('Benzetim tamamlandı' if demo else 'USB kaydı durduruldu', 'idle'),
    }.get(status, ('İlk ölçüm bekleniyor', 'waiting'))
    if database.is_file():
        with connect(database) as db:
            row = db.execute('SELECT * FROM experiments WHERE id=?', (state['experiment_id'],)).fetchone()
        if row:
            name += f' · Deney {experiment_label(row)}'
    status_band(name, message, datetime.now(TR), tone)
    setting_label = 'sabitlenmiş tahmin süresi' if state.get('frozen') else 'deneme tahmin ayarı'
    st.caption(f"Deney #{state['experiment_id']} · {state['horizon']} dk {setting_label}")
    diagnostics = st.columns(3)
    diagnostics[0].metric('Kayıp paket', state['missing_packets'])
    diagnostics[1].metric('Reddedilen paket', state['rejected_packets'])
    minimum = state['minimum_heap_bytes']
    diagnostics[2].metric('En düşük boş RAM', f'{minimum / 1024:.1f} KiB' if minimum is not None else '—')
    if not state['last_sample_at']:
        return
    with connect(database) as db:
        measurements = [dict(row) for row in db.execute('''SELECT * FROM measurements WHERE experiment_id=?
            ORDER BY measured_at DESC LIMIT 120''', (state['experiment_id'],))][::-1]
        if not measurements:
            return
        predictions = [dict(row) for row in db.execute('''SELECT p.*, s.method, s.horizon_minutes FROM predictions p
            JOIN measurements m ON m.id=p.measurement_id JOIN method_settings s ON s.id=p.setting_id
            WHERE m.experiment_id=? AND p.predicted_at>=? ORDER BY p.predicted_at, p.id''',
            (state['experiment_id'], measurements[0]['measured_at']))]
    current = measurements[-1]
    st.subheader('Güncel ölçümler' if status == 'receiving' else 'Son kaydedilen ölçümler')
    st.caption(format_tr(current['measured_at']) + ' TR')
    for col, (field, label) in zip(st.columns(5), MEASURES.items(), strict=True):
        unit = '%' if field == 'relative_humidity_pct' else '°C'
        col.metric(label, f'{current[field]:.2f} {unit}')
    if status == 'receiving':
        st.subheader('Erken uyarı tahminleri')
        if current['dpu_c'] <= 0:
            st.warning('Yüzey çiğ noktasında veya altında.')
        start = datetime.fromisoformat(state['stream_started_at'])
        grouped = {}
        for row in predictions:
            if datetime.fromisoformat(row['predicted_at']) >= start:
                grouped.setdefault(row['predicted_at'], []).append(row)
        decisions, waiting, detail, tick = forecast_at(current['measured_at'], current, grouped, 60)
        shown = forecast_cards(decisions, waiting, detail, tick)
        if shown:
            with connect(database) as db:
                for id_ in shown:
                    mark_first_display(db, id_, datetime.now(timezone.utc))
    measurement_chart(measurements, predictions, current['measured_at'], 'DPU ve uyarılar',
                      events=chart_events(database, state['experiment_id']))


def forecast_cards(decisions, waiting, waiting_detail, decision_time):
    visible = []
    for col, (method, method_name) in zip(st.columns(3), METHODS.items(), strict=True):
        row = decisions.get(method)
        if row is None:
            status, style = waiting, 'waiting'
            detail = f'<small>{waiting_detail}</small>'
        elif row['risk']:
            status, style = 'Erken uyarı', 'alert'
            if row['first_displayed_at'] is None:
                visible.append(row['id'])
        else:
            status, style = 'Risk öngörülmedi', 'clear'
        if row is not None:
            detail = f'<small>{decision_time.astimezone(TR):%H:%M:%S} TR itibarıyla · {row["horizon_minutes"]} dk tahmin</small>'
        col.html(f'<div class="forecast-card {style}"><strong>{method_name}</strong><p>{status}</p>{detail}</div>')
    return visible


def time_axis():
    return alt.X('Zaman:T', title='Ölçüm zamanı (TR)',
                 axis=alt.Axis(format='%H:%M'))


@st.cache_data(show_spinner=False, max_entries=32)
def chart_frame(measurements, count):
    frame = pd.DataFrame(measurements, columns=['measured_at', *MEASURES])
    frame['Zaman'] = pd.to_datetime(frame['measured_at'], utc=True).dt.tz_convert(TR).dt.tz_localize(None)
    intervals = frame['Zaman'].diff().dt.total_seconds()
    median_interval = intervals.median() if count > 1 else 0
    frame['Kesit'] = (intervals > 2 * median_interval).cumsum()
    return frame


def draw_chart(chart):
    chart = chart.properties(height=285).configure_axis(labelColor='#385455', titleColor='#142B2D')
    st.altair_chart(chart, width='stretch')


def chart_events(database, experiment_id):
    with connect(database) as db:
        return [dict(row) for row in db.execute('''SELECT started_at, event_type, description
            FROM experiment_events WHERE experiment_id=? ORDER BY started_at, id''', (experiment_id,))]


def event_overlay(events, start, stop):
    rows = [{'Zaman': to_tr(event['started_at']).replace(tzinfo=None),
             'Müdahale': event['event_type'], 'Not': event['description'], 'Sıra': i % 3}
            for i, event in enumerate(events) if start <= event['started_at'] <= stop]
    if not rows:
        return None
    data = pd.DataFrame(rows)
    tooltip = [alt.Tooltip('Zaman:T', title='TR', format='%d.%m %H:%M:%S'), 'Müdahale:N', 'Not:N']
    rules = alt.Chart(data).mark_rule(color='#AD350B', strokeDash=[3, 3], strokeWidth=2).encode(
        x=time_axis(), tooltip=tooltip)
    layers = rules
    for level in range(3):
        subset = data[data['Sıra'] == level]
        if subset.empty:
            continue
        labels = alt.Chart(subset).mark_text(align='left', dx=4, fontSize=11, color='#AD350B').encode(
            x=time_axis(), y=alt.value(12 + 15 * level), text='Müdahale:N', tooltip=tooltip)
        layers += labels
    return layers


def measurement_chart(measurements, predictions, timestamp, view, count=None, events=()):
    frame = chart_frame(measurements, count if count is not None else len(measurements))
    overlay = event_overlay(events, measurements[0]['measured_at'], timestamp)
    cursor = alt.Chart(pd.DataFrame({'Zaman': [to_tr(timestamp).replace(tzinfo=None)]})).mark_rule(
        color='#23494C', strokeDash=[4, 4], strokeWidth=1.4).encode(x=time_axis())
    if view == 'DPU ve uyarılar':
        risks = frame.rename(columns={'dpu_c': 'Fark'})
        trend = alt.Chart(risks).mark_line(color='#007568', strokeWidth=2.5, point=True).encode(
            x=time_axis(), y=alt.Y('Fark:Q', title='DPU (°C)'), detail='Kesit:N',
            tooltip=[alt.Tooltip('Zaman:T', title='TR', format='%d.%m %H:%M:%S'),
                     alt.Tooltip('Fark:Q', title='DPU (°C)', format='.2f')])
        zero = alt.Chart(pd.DataFrame({'Sınır': [0]})).mark_rule(color='#9A481D', strokeDash=[5, 4]).encode(y='Sınır:Q')
        measurement_times = [row['measured_at'] for row in measurements]
        warnings = [{'Zaman': to_tr(row['predicted_at']).replace(tzinfo=None), 'Yöntem': METHODS[row['method']],
                     'Fark': measurements[bisect_right(measurement_times, row['predicted_at']) - 1]['dpu_c'],
                     'Süre': row['horizon_minutes']} for row in predictions
                    if row['risk'] and measurement_times[0] <= row['predicted_at'] <= timestamp]
        layers = zero + trend + cursor
        if warnings:
            markers = alt.Chart(pd.DataFrame(warnings)).mark_point(filled=True, size=95, stroke='white').encode(
                x=time_axis(), y='Fark:Q', shape='Yöntem:N',
                color=alt.Color('Yöntem:N', scale=alt.Scale(domain=list(METHODS.values()), range=METHOD_COLORS)),
                tooltip=[alt.Tooltip('Yöntem:N'), alt.Tooltip('Zaman:T', title='TR', format='%d.%m %H:%M:%S'),
                         alt.Tooltip('Süre:Q', title='Tahmin süresi (dk)')])
            layers += markers
        if overlay is not None:
            layers += overlay
        draw_chart(layers)
        st.caption('Sıfır çizgisi mevcut risk sınırı. İşaretler yöntemlerin geçmiş uyarılarını gösterir.')
        return
    fields = ('relative_humidity_pct',) if view == 'Bağıl nem' else (
        'air_temperature_c', 'surface_temperature_c', 'dew_point_c')
    long = frame.melt(id_vars=['Zaman', 'Kesit'], value_vars=fields, var_name='Alan', value_name='Ölçüm')
    long['Seri'] = long['Alan'].map(MEASURES)
    unit = '%' if view == 'Bağıl nem' else '°C'
    trend = alt.Chart(long).mark_line(point=True, strokeWidth=2).encode(
        x=time_axis(), y=alt.Y('Ölçüm:Q', title=f'Ölçüm ({unit})', scale=alt.Scale(zero=False)),
        detail='Kesit:N', color=alt.Color('Seri:N', title=None, scale=alt.Scale(range=['#007568', '#B55429', '#6743A4'])),
        tooltip=[alt.Tooltip('Zaman:T', title='TR', format='%d.%m %H:%M:%S'), 'Seri:N',
                 alt.Tooltip('Ölçüm:Q', format='.2f')])
    layers = trend + cursor
    if overlay is not None:
        layers += overlay
    draw_chart(layers)


def playback(database, experiment_id, measurements, predictions, name, recorded):
    measurement_times = [r['measured_at'] for r in measurements]
    grouped = {}
    for prediction in predictions:
        grouped.setdefault(prediction['predicted_at'], []).append(prediction)
    events = chart_events(database, experiment_id)
    event_times = {event['started_at'] for event in events if event['started_at'] >= measurement_times[0]}
    timeline = sorted(set(measurement_times) | grouped.keys() | event_times)
    warning_steps = [i for i, tick in enumerate(timeline) if any(row['risk'] for row in grouped.get(tick, ()))]
    epochs = [datetime.fromisoformat(value).timestamp() for value in measurement_times]
    gaps = [b - a for a, b in zip(epochs, epochs[1:]) if b > a]
    max_age = 2 * median(gaps) if gaps else PREDICTION_STEP
    prefix = f'recorded-{experiment_id}' if recorded else f'replay-{experiment_id}'
    cursor, running = f'{prefix}-step', f'{prefix}-running'
    st.session_state.setdefault(cursor, 1)
    st.session_state.setdefault(running, False)
    scheduled = st.session_state[running]

    @st.fragment(run_every=1 if scheduled else None)
    def render():
        # Yenileme aralığı yalnızca tam ekran yeniden çalıştığında değişir.
        if scheduled != st.session_state[running]:
            st.rerun()
        if scheduled:
            st.session_state[cursor] = min(st.session_state[cursor] + 1, len(timeline))
            if st.session_state[cursor] == len(timeline):
                st.session_state[running] = False
                st.rerun()

        def toggle():
            if not st.session_state[running] and st.session_state[cursor] == len(timeline):
                st.session_state[cursor] = 1
            st.session_state[running] = not st.session_state[running]

        timestamp = timeline[st.session_state[cursor] - 1]
        status = 'Oynatılıyor' if scheduled else 'Duraklatıldı'
        status_band(name, f'Kayıt · {status}', to_tr(timestamp), 'ok' if scheduled else 'idle')
        controls = st.columns(4)
        controls[0].button('Duraklat' if st.session_state[running] else 'Oynat', on_click=toggle,
                           key=f'{prefix}-play', disabled=len(timeline) < 2)
        controls[1].button('Bir adım ilerle', key=f'{prefix}-next', on_click=lambda: st.session_state.update(
            {cursor: min(st.session_state[cursor] + 1, len(timeline)), running: False}))
        controls[2].button('Başa dön', key=f'{prefix}-reset', on_click=lambda: st.session_state.update(
            {cursor: 1, running: False}))
        next_warning = bisect_right(warning_steps, st.session_state[cursor] - 1)
        controls[3].button('Sonraki uyarıya git', key=f'{prefix}-warning', disabled=next_warning == len(warning_steps),
                           on_click=lambda: st.session_state.update({cursor: warning_steps[next_warning] + 1, running: False}))
        if len(timeline) > 1:
            st.slider(f'Oynatma adımı · {st.session_state[cursor]} / {len(timeline)}', 1, len(timeline), key=cursor,
                      on_change=lambda: st.session_state.update({running: False}))
        index = bisect_right(measurement_times, timestamp) - 1
        current = measurements[index]
        dpu = current['dpu_c']
        if dpu < 0:
            st.warning('Mevcut yoğuşma riski · Yüzey çiğ noktasının altında.')
        elif dpu == 0:
            st.info('Risk sınırında · Yüzey sıcaklığı çiğ noktasına eşit.')
        else:
            st.success('Yüzey çiğ noktasının üzerinde.')
        for col, (label, field, unit) in zip(st.columns(5), (
            ('Ortam sıcaklığı', 'air_temperature_c', '°C'), ('Bağıl nem', 'relative_humidity_pct', '%'),
            ('Yüzey sıcaklığı', 'surface_temperature_c', '°C'), ('Çiğ noktası', 'dew_point_c', '°C'),
            ('DPU', 'dpu_c', '°C')), strict=True):
            col.metric(label, f'{current[field]:.2f} {unit}',
                       help='Yüzey sıcaklığı eksi çiğ noktası.' if field == 'dpu_c' else None)
        decisions, waiting, waiting_detail, decision_time = forecast_at(timestamp, current, grouped, max_age)
        st.subheader('Erken uyarı tahminleri')
        if predictions:
            st.caption(f"Oynatılan tahmin süresi: {predictions[0]['horizon_minutes']} dakika")
        visible = forecast_cards(decisions, waiting, waiting_detail, decision_time)
        known = st.session_state.setdefault(f'{prefix}-shown', set())
        pending = set(visible) - known
        if not recorded and pending:
            with connect(database) as db:
                displayed_at = datetime.now(timezone.utc)
                for prediction_id in pending:
                    mark_first_display(db, prediction_id, displayed_at)
            known.update(pending)

        st.subheader('Ölçüm grafiği')
        view = st.radio('Gösterilecek ölçüm', ('DPU ve uyarılar', 'Sıcaklıklar', 'Bağıl nem'), horizontal=True,
                        key=f'{prefix}-chart')
        measurement_chart(measurements[max(0, index - 119):index + 1], predictions, timestamp, view, index + 1, events)

    render()


def finish_and_publish(experiment_id):
    with connect(DEFAULT_DATABASE) as db:
        closed = finish_experiment(db, experiment_id, datetime.now(timezone.utc))
    if not closed:
        return False, 'Deney zaten kapalı veya bulunamadı. Yayın yapılmadı.'
    try:
        collector.stop(experiment_id)
    except Exception:
        return False, 'Deney kapandı. Toplayıcı durdurulamadı. Kontrol edip Yayınla düğmesine basın.'
    return publish_records()


def publish_records():
    try:
        return publish.publish()
    except Exception:
        return False, 'Yayın başarısız oldu. Yerel kayıtlar korunuyor. Yayınla düğmesiyle tekrar deneyin.'


def remember_publication(result):
    ok, message = result
    st.session_state['last-publication'] = (datetime.now(TR), ok, message)


def collector_settings(port, horizon, frozen):
    ports, horizons = st.columns(2)
    port = ports.text_input('Seri port', value=port)
    choices = (5, 10, 15)
    horizon = horizons.selectbox('Tahmin süresi (dk)', choices, index=choices.index(horizon), disabled=frozen)
    if frozen:
        horizons.caption('Sabitlenmiş yapılandırma kullanılacak.')
    return port.strip().upper(), horizon


def start_collector(experiment_id, port, horizon):
    key = f'collector-error-{experiment_id}'
    st.session_state[f'collector-settings-{experiment_id}'] = (port, horizon)
    st.session_state.pop(key, None)
    try:
        collector.start(experiment_id, port, setup={'default_horizon_minutes': horizon})
    except (ValueError, RuntimeError) as exc:
        st.session_state[key] = str(exc)
    except Exception:
        st.session_state[key] = 'Toplayıcı başlatılamadı. Seri portu ve yerel yapılandırmayı kontrol edin.'


@st.fragment(run_every=5)
def collector_panel(experiment_id, default_port, default_horizon, frozen):
    try:
        state = collector.status()
    except (OSError, ValueError, KeyError):
        st.error('Toplayıcı durumu okunamadı. Yerel durum dosyasını kontrol edin.')
        return
    own = state.get('experiment_id') == experiment_id
    error = st.session_state.get(f'collector-error-{experiment_id}') or (own and state['error'])
    if error:
        st.error(f'Hata: {error}')
    elif own and state['running']:
        # Durum dosyası ilk ölçümden önce de güncellenebilir.
        try:
            live = json.loads(LIVE_STATE.read_text(encoding='utf-8'))
            received = live.get('last_received_at')
            if live.get('experiment_id') != experiment_id or not received or state['age_seconds'] is None:
                st.caption('Bağlanıyor')
            else:
                age = max(0, (datetime.now(TR) - to_tr(received)).total_seconds())
                if live['status'] == 'receiving' and age <= 60:
                    st.caption(f'Veri geliyor ({age:.0f} sn önce)')
                else:
                    st.warning(f'Geçerli ölçüm bekleniyor. Son veri {age:.0f} sn önce.')
        except (OSError, ValueError, KeyError):
            st.caption('Bağlanıyor')
    elif state['running']:
        st.warning(f"Toplayıcı Deney #{state['experiment_id']} için çalışıyor.")
    else:
        st.warning('Toplayıcı çalışmıyor. Deney açık, ölçüm alınmıyor.')
    if not state['running']:
        port, horizon = st.session_state.get(f'collector-settings-{experiment_id}', (default_port, default_horizon))
        with st.form(f'restart-{experiment_id}'):
            port, horizon = collector_settings(port, default_horizon if frozen else horizon, frozen)
            if st.form_submit_button('Toplayıcıyı yeniden başlat'):
                start_collector(experiment_id, port, horizon)
                st.rerun()


def experiments():
    st.title('Deney yönetimi')
    st.warning('Yayın herkese açıktır: açıklama ve notlarda kişisel bilgi olmamalı.')
    config = json.loads((ROOT / 'config/runtime.json').read_text(encoding='utf-8'))
    default_port = config['serial_port']
    default_horizon = config['default_horizon_minutes']
    manifest = DEFAULT_FROZEN / 'manifest.json'
    frozen = manifest.is_file()
    if frozen:
        default_horizon = json.loads(manifest.read_text(encoding='utf-8'))['selected']['selected_horizon_minutes']
    with st.form('new-experiment', border=True):
        st.subheader('Yeni deney')
        scenario = st.selectbox('Senaryo', tuple(SCENARIOS), format_func=SCENARIOS.get)
        description = st.text_input('Açıklama')
        port, horizon = collector_settings(default_port, default_horizon, frozen)
        if st.form_submit_button('Deneyi başlat'):
            initialize(DEFAULT_DATABASE)
            with connect(DEFAULT_DATABASE) as db:
                experiment_id = create_experiment(db, scenario, datetime.now(timezone.utc), description)
            st.session_state['active-experiment'] = experiment_id
            start_collector(experiment_id, port, horizon)
    if st.button('Yayınla', help='Tamamlanan deneyleri herkese açık olarak yayımlar.'):
        remember_publication(publish_records())
    if 'last-publication' in st.session_state:
        when, ok, message = st.session_state['last-publication']
        notify = st.success if ok else st.warning
        notify(f'Son yayın denemesi · {when:%d.%m.%Y %H:%M:%S} TR · {message}')
    active = {row['id']: row for row in list_experiments(DEFAULT_DATABASE) if row['ended_at'] is None}
    if not active:
        st.info('Açık deney yok.')
        return
    experiment_id = st.selectbox('Açık deney', tuple(active), format_func=lambda value: experiment_label(active[value]),
                                 key='active-experiment')
    st.success(f"Deney #{experiment_id} sürüyor · {SCENARIOS.get(active[experiment_id]['scenario'], 'Deney')}")
    collector_panel(experiment_id, default_port, default_horizon, frozen)
    with st.form('experiment-event'):
        event_choices = ['Kontrol başlangıcı'] if active[experiment_id]['scenario'] == 'control' else [
            'Kapak açıldı', 'Kapak kapatıldı', 'Ilık ürün eklendi']
        event = st.selectbox('Deney olayı', event_choices)
        note = st.text_input('Müdahale notu')
        if st.form_submit_button('Müdahaleyi kaydet'):
            with connect(DEFAULT_DATABASE) as db:
                add_event(db, experiment_id, event, datetime.now(timezone.utc), description=note)
            st.success('Müdahale kaydedildi.')
    if st.button('Deneyi bitir'):
        remember_publication(finish_and_publish(experiment_id))
        st.rerun()
    with connect(DEFAULT_DATABASE) as db:
        events = db.execute('''SELECT started_at, event_type, description FROM experiment_events
            WHERE experiment_id=? ORDER BY started_at DESC, id DESC''', (experiment_id,)).fetchall()
    if events:
        st.subheader('Müdahale günlüğü')
        frame = pd.DataFrame([dict(row) for row in events])
        frame['started_at'] = frame['started_at'].map(format_tr)
        st.dataframe(frame.rename(columns={
            'started_at': 'Zaman (TR)', 'event_type': 'Müdahale', 'description': 'Not'}), hide_index=True)


def history():
    st.title('Geçmiş kayıtlar')
    source = st.radio('Kayıt kaynağı', ['Deney'] if is_viewer() else ['Oynatma', 'Deney'], horizontal=True)
    path = DEFAULT_REPLAY_DATABASE if source == 'Oynatma' else experiment_database()
    load_rows, format_label = (list_replays, replay_label) if source == 'Oynatma' else (list_experiments, experiment_label)
    rows = {row['id']: row for row in load_rows(path)}
    if not rows:
        st.info('Bu kaynakta henüz deney yok.')
        return
    experiment_id = st.selectbox('Kayıt seç', tuple(rows), format_func=lambda value: format_label(rows[value]))
    start_date = to_tr(rows[experiment_id]['started_at']).date()
    ended = rows[experiment_id]['ended_at']
    end_date = to_tr(ended).date() if ended else datetime.now(TR).date()
    bounds = st.date_input('Tarih aralığı (TR)', (start_date, end_date), key=f'history-{source}-{experiment_id}')
    if len(bounds) != 2:
        return
    start, stop = utc_bounds(*bounds)
    with TemporaryDirectory() as temp, connect(path) as db:
        files = export_experiment(db, experiment_id, Path(temp), start, stop)
        for label, file in zip(('Ölçümler ve tahminler', 'Müdahaleler'), files, strict=True):
            frame = pd.read_csv(file)
            st.subheader(label)
            if frame.empty:
                st.info('Seçilen tarih aralığında kayıt yok.')
            else:
                preferred = ['measured_at', 'series_id', *MEASURES, 'method', 'risk', 'horizon_minutes',
                             'started_at', 'event_type', 'description']
                if 'method' in frame:
                    frame['method'] = frame['method'].map(METHODS)
                    frame['risk'] = frame['risk'].map({0: 'Risk öngörülmedi', 1: 'Erken uyarı'})
                for field in ('measured_at', 'started_at'):
                    if field in frame:
                        frame[field] = frame[field].map(format_tr)
                columns = [name for name in preferred if name in frame]
                display = frame[columns].rename(columns={**MEASURES, 'measured_at': 'Ölçüm (TR)',
                    'series_id': 'Sensör serisi', 'method': 'Yöntem', 'risk': 'Karar', 'horizon_minutes': 'Süre (dk)',
                    'started_at': 'Zaman (TR)', 'event_type': 'Müdahale', 'description': 'Not'})
                st.dataframe(display, hide_index=True)
            st.download_button(f'{label} CSV indir', file.read_bytes(), file_name=file.name, mime='text/csv')


def compare():
    st.title('Yöntem karşılaştırması')
    report_path = ROOT / 'data/processed/parameter_search/parameter_search_report.json'
    if not report_path.is_file():
        st.info('T4 karşılaştırma raporu bulunamadı.')
        return
    report = json.loads(report_path.read_text(encoding='utf-8'))['by_horizon_minutes']
    test_path = ROOT / 'data/processed/t5_evaluation/t5_report.json'
    frozen_path = DEFAULT_FROZEN / 'manifest.json'
    test_valid = False
    if test_path.is_file() and frozen_path.is_file():
        test_report = json.loads(test_path.read_text(encoding='utf-8'))
        test_valid = test_report.get('frozen_manifest_sha256') == sha256(frozen_path)
    if test_valid:
        source = st.radio('Karşılaştırma kaynağı', ('T4 doğrulaması', 'T5 bağımsız testi'), horizontal=True)
        if source == 'T5 bağımsız testi':
            report = {h: {'common_steps': row['common_steps'], 'selected': {
                method: {'metrics': result['records']} for method, result in row['methods'].items()}}
                for h, row in test_report['by_horizon_minutes'].items()}
    else:
        st.caption('T4 doğrulaması · Bağımsız T5 testi, ayarlar sabitlendikten sonra raporlanacak.')
    horizon = st.selectbox('Tahmin süresi (dakika)', tuple(report))
    st.caption(f"{report[horizon]['common_steps']:,} ortak adım".replace(',', '.'))
    rows = []
    for method, candidate in report[horizon]['selected'].items():
        values = candidate['metrics']
        rows.append({'Yöntem': METHODS[method], 'Kesinlik': values['precision'], 'Duyarlılık': values['recall'],
                     'F1': values['f1'], '24 sensör saatinde yanlış alarm': values['false_alarms_per_24_sensor_hours']})
    frame = pd.DataFrame(rows)
    metric = st.radio('Grafikte göster', ('F1', 'Kesinlik', 'Duyarlılık', '24 sensör saatinde yanlış alarm'),
                      horizontal=True)
    domain = [0, 1] if metric != '24 sensör saatinde yanlış alarm' else alt.Undefined
    chart = alt.Chart(frame).mark_bar(color='#007568', cornerRadiusEnd=4).encode(
        y=alt.Y('Yöntem:N', sort=list(METHODS.values()), title=None),
        x=alt.X(f'{metric}:Q', scale=alt.Scale(domain=domain), title=metric),
        tooltip=['Yöntem:N', alt.Tooltip(f'{metric}:Q', format='.4f')])
    st.altair_chart(chart.properties(height=170), width='stretch')
    st.dataframe(frame, hide_index=True, column_config={name: st.column_config.NumberColumn(format='%.4f')
                 for name in frame.columns if name != 'Yöntem'})
