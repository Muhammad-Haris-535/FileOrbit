"""Local reminder state. No analytics, account, or network calls."""
import json
import os
import re
import time
from urllib.parse import urlsplit
import uuid

DAY = 24 * 60 * 60
RATE_AFTER = 3 * DAY
DONATE_AFTER = 10 * DAY
SNOOZE_FOR = 7 * DAY
STORE_PAGE = 'https://apps.microsoft.com/detail/9pfsbd6csswj?ocid=webpdpshare'
STORE_REVIEW = 'ms-windows-store://review/?ProductId=9PFSBD6CSSWJ'
PRIVACY_URL = 'https://filesorbit.vercel.app/privacy/'


def donation_url(value):
    """Accept a plain HTTPS URL baked into this build, never a local settings override."""
    if (not isinstance(value, str) or len(value) > 2048 or
            any(ord(ch) < 33 or ord(ch) > 126 for ch in value) or '\\' in value):
        return ''
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ''
        if (parsed.scheme != 'https' or parsed.username is not None or
                parsed.password is not None or parsed.port is not None or parsed.fragment or
                not re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+', host) or
                not host.rsplit('.', 1)[-1].isalpha() or
                any(not label or label[0] == '-' or label[-1] == '-' for label in host.split('.'))):
            return ''
    except ValueError:
        return ''
    return value


class Reminder:
    def __init__(self, path, clock=time.time, installed_at=None):
        self.path = path
        self.clock = clock
        self.data = {}
        self.installed_at = installed_at
        try:
            saved = json.loads(path.read_text(encoding='utf-8'))
            if self._valid(saved):
                self.data = saved
        except (OSError, ValueError):
            pass

    @staticmethod
    def _valid(saved):
        return (isinstance(saved, dict) and saved.get('schema') == 1 and
                type(saved.get('first_open')) is int and saved['first_open'] > 0 and
                ('install_reference' not in saved or
                 type(saved['install_reference']) is int and saved['install_reference'] > 0) and
                type(saved.get('remind_at')) is int and saved['remind_at'] >= 0 and
                type(saved.get('finished')) is bool and
                type(saved.get('donation_finished')) is bool)

    def _save(self, data):
        tmp = self.path.with_name('feedback-' + uuid.uuid4().hex + '.tmp')
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data), encoding='utf-8')
            os.replace(tmp, self.path)
        except OSError:
            return False
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        self.data = data
        return True

    def opened(self):
        """Call only on explicit app use, never the background startup path."""
        now = int(self.clock())
        if not self.data or now < self.data['first_open']:
            available = self.data.get('install_reference', self.installed_at)
            install_reference = available if type(available) is int and 0 < available <= now else now
            self._save(dict(schema=1, first_open=now, remind_at=0,
                            install_reference=install_reference, finished=self.data.get('finished', False),
                            donation_finished=self.data.get('donation_finished', False)))
        return self.due()

    def due(self):
        if not self.data or self.data['finished']:
            return False
        return int(self.clock()) >= max(self.data['first_open'] + RATE_AFTER, self.data['remind_at'])

    def donation_due(self):
        if not self.data or self.data['donation_finished']:
            return False
        reference = self.data.get('install_reference',self.installed_at)
        if type(reference) is not int or not 0 < reference <= self.data['first_open']:
            reference = self.data['first_open']
        return int(self.clock()) >= reference + DONATE_AFTER

    def finish_donation(self):
        return bool(self.data) and self._save(dict(self.data, donation_finished=True))

    def choose(self, action):
        if action not in ('later', 'dismiss', 'rated'):
            raise ValueError('Unknown reminder action')
        if not self.data:
            self.opened()
        if not self.data:
            return False
        data = dict(self.data)
        if action == 'later':
            if not data['finished']:
                data['remind_at'] = int(self.clock()) + SNOOZE_FOR
        else:
            data['finished'] = True
        return self._save(data)
