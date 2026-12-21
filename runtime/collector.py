"""Yerel USB toplayıcısının süreç yönetimi."""

import ctypes
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from threading import Lock

from offline.freeze_configuration import DEFAULT_FROZEN
from runtime.live_worker import LIVE_STATE, save_state
from storage.database import DEFAULT_DATABASE, ROOT, connect

STATE = LIVE_STATE.with_name('collector.json')
_LOCK = Lock()
_child = None


def _windows_process(pid, terminate=False, expected=None):
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    access = 0x00100000 | 0x1000 | int(terminate)
    handle = wintypes.HANDLE(kernel.OpenProcess(access, False, pid))
    if not handle:
        if ctypes.get_last_error() == 87:
            return None
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # Windows aynı PID'yi başka bir sürece verebilir.
        times = [ctypes.c_ulonglong() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            raise ctypes.WinError(ctypes.get_last_error())
        created = times[0].value
        if kernel.WaitForSingleObject(handle, 0) == 0:
            return None
        if terminate and created == expected:
            if not kernel.TerminateProcess(handle, 1):
                raise ctypes.WinError(ctypes.get_last_error())
        return created
    finally:
        kernel.CloseHandle(handle)


def _identity(pid):
    if type(pid) is not int or pid < 1:
        return None
    if os.name == 'nt':
        return _windows_process(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    # Linux'ta başlangıç zamanı, komut adından sonraki 20. alandır.
    stat = Path(f'/proc/{pid}/stat')
    try:
        return stat.read_text().rsplit(')', 1)[1].split()[19]
    except FileNotFoundError:
        return pid


def _running(record, probe):
    if not record:
        return False
    if _child and _child.pid == record['pid'] and _child.poll() is not None:
        return False
    try:
        token = probe(record['pid'])
    except PermissionError:
        # Windows may reuse a finished collector's PID for an unrelated process.
        # A finished experiment cannot own an active collector.
        with connect(DEFAULT_DATABASE) as db:
            row = db.execute('SELECT ended_at FROM experiments WHERE id=?',
                             (record['experiment_id'],)).fetchone()
        if row is None or row['ended_at'] is not None:
            return False
        raise
    return bool(token and token == record['token'])


def _record():
    try:
        return json.loads(STATE.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None


def _log(experiment_id):
    return ROOT / 'logs' / f'collector-{experiment_id}.log'


def start(experiment_id, port=None, setup=None, *, launcher=subprocess.Popen, probe=_identity):
    global _child
    if type(experiment_id) is not int or experiment_id < 1:
        raise ValueError('Deney kimliği pozitif tam sayı olmalı.')
    config = json.loads((ROOT / 'config/runtime.json').read_text(encoding='utf-8'))
    if port is None:
        port = config['serial_port']
    if not isinstance(port, str) or not re.fullmatch(r'COM[0-9]+', port):
        raise ValueError('Geçerli bir seri port girin (örneğin COM6).')
    horizon = (setup or {}).get('default_horizon_minutes', config['default_horizon_minutes'])
    command = [sys.executable, '-X', 'utf8', '-m', 'runtime.live_worker',
               '--port', port, '--experiment-id', str(experiment_id)]
    if (DEFAULT_FROZEN / 'manifest.json').is_file():
        command.append('--frozen')
    elif type(horizon) is int and horizon in (5, 10, 15):
        command.extend(['--horizon', str(horizon)])
    else:
        raise ValueError('Tahmin süresi 5, 10 veya 15 dakika olmalı.')

    with _LOCK:
        if _running(_record(), probe):
            raise RuntimeError('Bir toplayıcı zaten çalışıyor.')
        STATE.parent.mkdir(parents=True, exist_ok=True)
        path = _log(experiment_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        started = time.time()
        with path.open('wb') as log:
            _child = launcher(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                              shell=False, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            record = dict(pid=_child.pid, port=port, experiment_id=experiment_id,
                          started=started, token=probe(_child.pid))
            save_state(STATE, record)
        except Exception:
            _child.terminate()
            raise
        return record


def _error(experiment_id):
    try:
        with _log(experiment_id).open('rb') as log:
            log.seek(max(0, log.seek(0, 2) - 4096))
            tail = log.read().decode('utf-8', errors='replace')
    except OSError:
        return ''
    if 'SerialException' in tail or 'PermissionError' in tail:
        return 'Seri port açılamadı. Port meşgul olabilir veya erişim izni yok.'
    if 'FileNotFoundError' in tail:
        return 'Model veya parametre dosyası bulunamadı. Yerel yapılandırmayı kontrol edin.'
    if 'Traceback' in tail or 'Error:' in tail:
        return f'Toplayıcı durdu. Ayrıntılar için collector-{experiment_id}.log dosyasını inceleyin.'
    return ''


def status(*, probe=_identity):
    record = _record()
    running = _running(record, probe)
    result = dict(record or {}, running=running, fresh=False, age_seconds=None, error='')
    if not record:
        return result
    if not running:
        result['error'] = _error(record['experiment_id'])
    try:
        modified = LIVE_STATE.stat().st_mtime
        state = json.loads(LIVE_STATE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return result
    if modified >= record['started'] and state.get('experiment_id') == record['experiment_id']:
        age = max(0, time.time() - modified)
        result.update(age_seconds=age, fresh=age <= 60)
        if running and state.get('status') == 'disconnected':
            result['error'] = 'Bağlantı kesildi. Port meşgul olabilir. USB kablosunu ve portu kontrol edin.'
    return result


def stop(experiment_id, *, probe=_identity, wait=time.sleep):
    with _LOCK:
        record = _record()
        if not record or record['experiment_id'] != experiment_id:
            return False
        for _ in range(40):
            if not _running(record, probe):
                return True
            wait(0.25)
        if _running(record, probe):
            pid = record['pid']
            if _child and _child.pid == pid:
                _child.terminate()
                _child.wait(timeout=5)
            elif os.name == 'nt':
                _windows_process(pid, terminate=True, expected=record['token'])
            else:
                os.kill(pid, signal.SIGTERM)
        return True
