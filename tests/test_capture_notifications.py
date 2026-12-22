from pathlib import Path, PureWindowsPath
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fileorbit import capture_notifications as notify


def utf16_units(value):
    return len(value.encode("utf-16-le")) // 2


class CaptureNotificationsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.file = self.folder / "FilesOrbit Recording اردو 2026-12-18 18-57-26.avi"
        self.file.write_bytes(b"RIFF small synthetic fixture")
        self.tray = SimpleNamespace(HAS_NOTIFICATION=True, visible=True, notify=Mock())
        self.app = SimpleNamespace(tray=self.tray)
        windows = patch.object(notify.platform, "WINDOWS", True)
        windows.start()
        self.addCleanup(windows.stop)

    def test_success_requests_one_native_notification_with_exact_absolute_path(self):
        self.assertTrue(notify.notify_recording_saved(self.app, self.file))
        self.tray.notify.assert_called_once_with(str(self.file), title="FilesOrbit · Recording saved")

    def test_does_not_request_notifications_for_missing_empty_partial_or_directory_paths(self):
        empty = self.folder / "empty.avi"
        empty.touch()
        partial = self.folder / ".fileorbit-recording.tmp"
        partial.write_bytes(b"in progress")
        directory = self.folder / "directory.avi"
        directory.mkdir()
        for candidate in (empty, partial, directory, self.folder / "missing.avi", Path("relative.avi")):
            with self.subTest(candidate=candidate):
                self.assertFalse(notify.notify_recording_saved(self.app, candidate))
        self.tray.notify.assert_not_called()

    def test_does_not_request_when_no_windows_tray_or_a_hidden_tray(self):
        with patch.object(notify.platform, "WINDOWS", False):
            self.assertFalse(notify.notify_recording_saved(self.app, self.file))
        self.assertFalse(notify.notify_recording_saved(SimpleNamespace(tray=None), self.file))
        self.tray.visible = False
        self.assertFalse(notify.notify_recording_saved(self.app, self.file))
        self.tray.visible = True
        self.tray.HAS_NOTIFICATION = False
        self.assertFalse(notify.notify_recording_saved(self.app, self.file))
        self.tray.notify.assert_not_called()

    def test_backend_error_does_not_turn_successfully_saved_recording_into_error(self):
        self.tray.notify.side_effect = OSError("Shell not available")
        self.assertFalse(notify.notify_recording_saved(self.app, self.file))
        self.assertTrue(self.file.exists())

    def test_tray_message_preserves_unicode_and_includes_filename_on_very_long_paths(self):
        normal = PureWindowsPath("C:/Users/Haris/Videos/Recording 😀.avi")
        self.assertEqual(notify.recording_path_message(normal), str(normal))
        exact = "x" * 253 + "😀"
        self.assertEqual(notify.recording_path_message(exact), exact)
        long = PureWindowsPath("D:/Videos") / ("مجلد😀" * 55) / normal.name
        result = notify.recording_path_message(long)
        self.assertTrue(result.startswith("…"))
        self.assertTrue(result.endswith(normal.name))
        self.assertLessEqual(utf16_units(result), 255)
        self.assertTrue(str(long).endswith(result[1:]))


class RecordingNotificationIntegrationTests(unittest.TestCase):
    def setUp(self):
        from fileorbit import screen_record
        self.module = screen_record

    def _recorder(self, app, quiet=False):
        record = self.module.Recorder.__new__(self.module.Recorder)
        record.app = app
        record.pipe = record.process = record.temp = record.dialog = None
        record.indicator = Mock()
        record.indicator.winfo_exists.return_value = True
        record.quiet = quiet
        return record

    def test_only_published_result_notifies_after_controls_are_gone_and_receipt_exposes_full_path(self):
        path = Path("C:/Users/Haris/Videos/test.avi")
        d = Mock()
        app = SimpleNamespace(panel=Mock(return_value=d), info=Mock())
        recorder = self._recorder(app)
        controls = recorder.indicator

        def check_controls(_app, _destination):
            controls.destroy.assert_called_once()
            self.assertIsNone(recorder.indicator)
            self.assertTrue(recorder.closed)

        with (patch.object(self.module, "notify_recording_saved", side_effect=check_controls) as notifier,
              patch.object(self.module.theme, "scale_px", return_value=lambda n: n),
              patch.object(self.module.ttk, "Frame"),
              patch.object(self.module.ttk, "Label"),
              patch.object(self.module.ttk, "Entry") as entry,
              patch.object(self.module.ttk, "Button") as button):
            recorder.finish(("saved", str(path), 30, ""))
        notifier.assert_called_once_with(app, path)
        entry.return_value.insert.assert_called_once_with(0, str(path))
        entry.return_value.state.assert_called_once_with(("readonly",))
        copy_callback, = [c.kwargs["command"] for c in button.call_args_list if c.kwargs["text"] == "Copy path"]
        copy_callback()
        d.clipboard_append.assert_called_once_with(str(path))

    def test_failed_cancelled_and_quiet_shutdown_never_notify(self):
        path = Path("C:/Users/Haris/Videos/test.avi")
        for result, quiet, expect_error in [(("cancelled",), False, False),
                                            (("error", "No frames"), False, True),
                                            (("saved", str(path), 10, ""), True, False)]:
            with self.subTest(result=result, quiet=quiet):
                app = SimpleNamespace(panel=Mock(), info=Mock())
                recorder = self._recorder(app, quiet)
                with patch.object(self.module, "notify_recording_saved") as notifier:
                    recorder.finish(result)
                notifier.assert_not_called()
                app.panel.assert_not_called()
                if expect_error:
                    app.info.assert_called_once_with("Screen recording", "No frames")
                else:
                    app.info.assert_not_called()
