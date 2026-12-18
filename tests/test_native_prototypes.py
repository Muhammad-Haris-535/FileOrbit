"""Native dialog and wheel functions must own their ctypes prototypes."""
import ctypes as C
import os
import unittest

from fileorbit.platform import bind_winapi


class NativeBindingTests(unittest.TestCase):
    def test_one_dll_export_can_keep_two_distinct_pointer_types(self):
        class WheelInfo(C.Structure):
            _fields_=[('size',C.c_uint32)]
        class PanelInfo(C.Structure):
            _fields_=[('size',C.c_uint32)]
        # We only test ctypes metadata here; never invoke these functions.
        dll,symbol=(C.WinDLL('kernel32'),'GetProcessId') if os.name=='nt' else (C.CDLL(None),'strlen')
        one=bind_winapi(dll,symbol,C.c_uint32,C.POINTER(WheelInfo))
        two=bind_winapi(dll,symbol,C.c_uint32,C.POINTER(PanelInfo))
        self.assertIsNot(one,two)
        self.assertEqual(one.argtypes,(C.POINTER(WheelInfo),))
        self.assertEqual(two.argtypes,(C.POINTER(PanelInfo),))

    @unittest.skipUnless(os.name=='nt','requires Win32 libraries')
    def test_receipt_cannot_overwrite_the_native_wheel_dib_or_blend_type(self):
        from fileorbit import dialog_chrome,winlayer
        wheel_dib=winlayer.dib.argtypes
        wheel_update=winlayer.update.argtypes
        panel=dialog_chrome.native()
        self.assertIsNot(winlayer.dib,panel.dib)
        self.assertIsNot(winlayer.update,panel.update)
        self.assertIs(winlayer.dib.argtypes[1],C.POINTER(winlayer.BINFO))
        self.assertIs(panel.dib.argtypes[1],C.POINTER(panel.Bitmap))
        self.assertIs(winlayer.update.argtypes[-2],C.POINTER(winlayer.Blend))
        self.assertIs(panel.update.argtypes[-2],C.POINTER(panel.Blend))
        self.assertEqual(winlayer.dib.argtypes,wheel_dib)
        self.assertEqual(winlayer.update.argtypes,wheel_update)
        self.assertIs(dialog_chrome.native(),panel)
