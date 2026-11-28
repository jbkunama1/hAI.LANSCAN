"""Admin settings store (additive layer, phase 1).

Does not change existing ENV handling or the legacy `settings` table.
Effective value = DB override > ENV default (if defined) > built-in default.
"""
import json
import os
from datetime import datetime, timezone

from flask import jsonify, request

# key -> definition. type: bool|int|float|str|enum
SCHEMA = {
    'portal.mode': dict(type='enum', values=('public', 'password', 'admin_only'), default='public', label='Zugriff auf /portal', restart=False),
    'portal.title': dict(type='str', max=80, default='hAI.LANPortal', label='Portal-Titel', restart=False),
    'portal.subtitle': dict(type='str', max=160, default='Alle Dienste im Heimnetz auf einen Blick', label='Untertitel', restart=False),
    'portal.port': dict(type='int', min=1024, max=65535, default=8090, env='PORTAL_PORT', label='Port der Cards-Seite', restart=True),
    'portal.live_refresh': dict(type='int', min=0, max=3600, default=10, label='Live-Aktualisierung (Sek., 0 = aus)', restart=False),
    'schedule.enabled': dict(type='bool', default=False, label='Zeitplan aktiv', restart=False),
    'schedule.interval_min': dict(type='int', min=1, max=1440, default=15, label='Intervall (Min.)', restart=False),
    'schedule.ports': dict(type='str', max=2048, default='80,443,8080,8443', label='Ports des Portal-Scans', restart=False),
}

# Read-only ENV overview. kind: secret (never shown), infra, runtime, count (only a count is shown).
ENV_VARS = [
    ('ADMIN_PASSWORD', 'secret'), ('SECRET_KEY', 'secret'), ('MCP_TOKEN', 'secret'),
    ('TELEGRAM_BOT_TOKEN', 'secret'), ('TELEGRAM_ADMIN_IDS', 'count'),
    ('ALLOWED_NETWORKS', 'runtime'), ('COOKIE_SECURE', 'runtime'), ('TRUSTED_HOSTS', 'runtime'),
    ('DB_PATH', 'infra'), ('LANSCAN_URL', 'infra'), ('MCP_ALLOWED_HOSTS', 'infra'),
    ('TELEGRAM_REPORT_TIME', 'runtime'), ('TELEGRAM_TIMEZONE', 'runtime'), ('PORTAL_PORT', 'infra'),
]


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def coerce(key, raw):
    d = SCHEMA[key]
    t = d['type']
    if t == 'bool':
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str) and raw.lower() in ('true', 'false', '1', '0'):
            return raw.lower() in ('true', '1')
        raise ValueError(f'{key}: bool erwartet')
    if t == 'int':
        if isinstance(raw, bool):
            raise ValueError(f'{key}: Zahl erwartet')
        try:
            v = int(raw)
        except (TypeError, ValueError):
            raise ValueError(f'{key}: Zahl erwartet') from None
        if not d['min'] <= v <= d['max']:
            raise ValueError(f"{key}: {d['min']} bis {d['max']}")
        return v
    if t == 'enum':
        if raw not in d['values']:
            raise ValueError(f"{key}: {', '.join(d['values'])}")
        return raw
    if not isinstance(raw, str) or len(raw.strip()) > d['max']:
        raise ValueError(f"{key}: Text bis {d['max']} Zeichen")
    return raw.strip()


def _env_default(key):
    d = SCHEMA[key]
    name = d.get('env')
    if name and os.getenv(name) not in (None, ''):
        try:
            return coerce(key, os.environ[name])
        except ValueError:
            return d['default']
    return d['default']


class Store:
    def __init__(self, core):
        self.core = core
        with core.db(True) as c:
            c.executescript(
                'CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated TEXT,updated_by TEXT);'
                'CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY,ts TEXT,actor TEXT,key TEXT,old TEXT,new TEXT);'
            )

    def _overrides(self):
        with self.core.db() as c:
            return {r['key']: json.loads(r['value']) for r in c.execute('SELECT key,value FROM app_settings')}

    def get(self, key):
        if key not in SCHEMA:
            raise KeyError(key)
        o = self._overrides()
        return o[key] if key in o else _env_default(key)

    def describe(self):
        o = self._overrides()
        out = []
        for key, d in SCHEMA.items():
            out.append(dict(
                key=key, label=d['label'], type=d['type'], values=list(d.get('values', ())),
                min=d.get('min'), max=d.get('max'), restart=d['restart'],
                default=_env_default(key), value=o.get(key, _env_default(key)),
                source='db' if key in o else ('env' if d.get('env') and os.getenv(d['env']) else 'default'),
            ))
        return out

    def set_many(self, values, actor):
        clean = {}
        for key, raw in values.items():
            if key not in SCHEMA:
                raise ValueError(f'Unbekannte Einstellung: {key}')
            clean[key] = coerce(key, raw)
        o = self._overrides()
        with self.core.db(True) as c:
            for key, v in clean.items():
                old = o.get(key, _env_default(key))
                if key in o and old == v:
                    continue
                c.execute('INSERT INTO app_settings VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated=excluded.updated,updated_by=excluded.updated_by', (key, json.dumps(v), _now(), actor))
                c.execute('INSERT INTO audit_log(ts,actor,key,old,new) VALUES(?,?,?,?,?)', (_now(), actor, key, json.dumps(old), json.dumps(v)))
        return clean

    def reset(self, keys, actor):
        o = self._overrides()
        with self.core.db(True) as c:
            for key in keys:
                if key not in SCHEMA:
                    raise ValueError(f'Unbekannte Einstellung: {key}')
                if key in o:
                    c.execute('DELETE FROM app_settings WHERE key=?', (key,))
                    c.execute('INSERT INTO audit_log(ts,actor,key,old,new) VALUES(?,?,?,?,?)', (_now(), actor, key, json.dumps(o[key]), json.dumps('<reset>')))

    def audit(self, limit=100):
        limit = max(1, min(int(limit), 500))
        with self.core.db() as c:
            return [dict(r) for r in c.execute('SELECT * FROM audit_log ORDER BY id DESC LIMIT ?', (limit,))]


def env_overview():
    rows = []
    for name, kind in ENV_VARS:
        raw = os.getenv(name)
        row = dict(name=name, kind=kind, set=raw not in (None, ''))
        if kind in ('infra', 'runtime') and row['set']:
            row['value'] = raw
        if kind == 'count' and row['set']:
            row['count'] = len([v for v in raw.split(',') if v.strip()])
        rows.append(row)
    return rows


def install(app, core):
    store = Store(core)
    app.config['ADMIN_STORE'] = store

    # Session-only: not part of the bearer allow-list in server.py, so MCP/Telegram cannot reach these.
    @app.get('/api/admin/settings')
    def admin_settings_get():
        return jsonify(settings=store.describe(), env=env_overview())

    @app.post('/api/admin/settings')
    def admin_settings_set():
        try:
            data = request.get_json()
            applied = store.set_many(data['values'], 'admin')
            return jsonify(ok=True, applied=applied)
        except (ValueError, KeyError, TypeError) as exc:
            return jsonify(error=str(exc)), 400

    @app.post('/api/admin/settings/reset')
    def admin_settings_reset():
        try:
            store.reset(request.get_json()['keys'], 'admin')
            return jsonify(ok=True)
        except (ValueError, KeyError, TypeError) as exc:
            return jsonify(error=str(exc)), 400

    @app.get('/api/admin/audit')
    def admin_audit():
        return jsonify(store.audit(request.args.get('limit', 100)))

    return store
