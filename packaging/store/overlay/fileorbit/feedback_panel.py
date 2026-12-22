"""User-initiated links and a non-blocking, foreground-only review reminder."""
import os
import time
import tkinter as tk
from tkinter import ttk
import webbrowser

from . import dialog_chrome as chrome, platform
from .feedback import STORE_PAGE, STORE_REVIEW, Reminder, donation_url


def open_link(url):
    try:
        if platform.WINDOWS:
            os.startfile(url)
            return True
        return webbrowser.open(url, new=2)
    except (OSError, ValueError, webbrowser.Error):
        return False


class Feedback:
    def __init__(self, app, product):
        self.app = app
        if getattr(platform, 'PACKAGED', False):
            try:
                installed_at = int(os.environ.get('FILESORBIT_PACKAGE_INSTALLED_UTC',''))
            except ValueError:
                installed_at = None
        else:
            try:
                installed_at = int((platform.BASE / 'feedback-installed').stat().st_mtime)
            except OSError:
                installed_at = None
        self.reminder = Reminder(platform.BASE / 'feedback.json', installed_at=installed_at)
        self.donate = donation_url(product.get('donation_url'))
        self.prompt = None
        self.cooldown = 0.
        self.suppressed = False

    def before_use(self, continue_to):
        """Show once at the start of an explicit interaction, never at sign-in."""
        if self.app.closing:
            return False
        self.reminder.opened()
        if self.prompt:
            return True  # Keep the original pending interaction.
        if (self.suppressed or time.monotonic() < self.cooldown or self.app.context or
                self.app.active or self.app.queue or self.app.browsing):
            return False
        if self.reminder.due():
            self.show_prompt(continue_to)
            return True
        if self.donate and self.reminder.donation_due():
            self.show_prompt(continue_to, is_donation=True)
            return True
        return False

    def _frame(self, d):
        pad = chrome.scale_px(d)
        frame = ttk.Frame(d, padding=(pad(18), pad(12), pad(18), pad(10)))
        frame.pack(fill='both', expand=True)
        return frame, pad

    def show_prompt(self, continue_to, *, is_donation=False):
        title = 'Support FilesOrbit' if is_donation else 'Rate FilesOrbit'
        heading = 'Support FilesOrbit' if is_donation else 'How is FilesOrbit working for you?'
        detail = ('If you would like to support development, visit our donation page. '
                  'FilesOrbit stays free either way.' if is_donation else
                  'If you have a minute, share an honest review on the Microsoft Store.')
        d = self.prompt = self.app.panel(title, 490, 250, point=platform.cursor())
        body, pad = self._frame(d)
        ttk.Label(body, text=heading,
                  style='OrbitHeading.TLabel', wraplength=pad(445)).pack(anchor='w')
        ttk.Label(body, text=detail, style='OrbitMuted.TLabel',
                  wraplength=pad(410)).pack(anchor='w', pady=(pad(9), pad(18)))
        actions = ttk.Frame(body)
        actions.pack(fill='x')
        status = ttk.Label(body, text='', wraplength=pad(410), style='OrbitMuted.TLabel')
        status.pack(anchor='w', pady=(pad(8), 0))

        def close(action):
            if self.prompt is not d:
                return
            if action == 'rated' and not self.open_review():
                status.configure(text='Could not open the Store. You can try again later.')
                return
            if action == 'donate' and not open_link(self.donate):
                status.configure(text='Could not open the donation page.')
                return
            success = self.reminder.finish_donation() if is_donation else self.reminder.choose(action)
            if not success:
                self.suppressed = True
            self.cooldown = time.monotonic() + 600  # No stacked prompts when both are overdue.
            self.prompt = None
            d.destroy()
            if not self.app.closing:
                continue_to()

        dismiss = 'skip' if is_donation else 'later'
        d.protocol('WM_DELETE_WINDOW', lambda: close(dismiss))
        d.bind('<Escape>', lambda event: close(dismiss))
        if is_donation:
            ttk.Button(actions, text='Donate Now', style='OrbitPrimary.TButton',
                       command=lambda: close('donate')).pack(side='left')
            ttk.Button(actions, text='Not now', command=lambda: close('skip')).pack(side='left', padx=pad(7))
        else:
            ttk.Button(actions, text='Rate FilesOrbit', style='OrbitPrimary.TButton',
                       command=lambda: close('rated')).pack(side='left')
            ttk.Button(actions, text='Later', command=lambda: close('later')).pack(side='left', padx=pad(7))
            ttk.Button(actions, text='Don’t ask again',
                       command=lambda: close('dismiss')).pack(side='left')

    @staticmethod
    def open_review():
        return ((platform.WINDOWS and open_link(STORE_REVIEW)) or
                open_link(STORE_PAGE))

