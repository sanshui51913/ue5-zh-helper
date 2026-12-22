"""Offline regression checks. Run with python -B test_widget_zh.py."""
import struct
import unittest
import re
import widget_zh as ui


class WidgetTranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ui.load_terms()

    def test_options(self):
        for src,dst in ui.json.loads((ui.HERE/'game_animation_zh.json').read_text(encoding='utf-8-sig'))['options'].items():
            suffix = re.search(r" \(\d+\)$",src)
            self.assertEqual(ui.translate(src),dst+(suffix[0] if suffix else ""))

    def test_composition(self):
        for src,dst in [('High (2)','高 (2)'),('CameraSpeed','相机速度'),('Movement Speed','移动速度'),
                        ('Select Gesture: ','选择手势： '),('Apply Changes','应用更改')]:
            self.assertEqual(ui.translate(src),dst)

    def test_fallback(self):
        for src in ('', '120', '1.5', 'WSAD', 'https://example.org/Start', '/Game/Widgets/Run',
                    '已有中文', 'Unknown Widget Name', '{Template}_{Suffix}', 'Game.Toggle', '<b>Enable</>'):
            self.assertEqual(ui.translate(src),src)

    def test_records(self):
        def string(b):
            return struct.pack('<i',len(b)+1)+b+b'\0'
        data=string(b'UI ['+b'C'*32+b']')+string(b'D'*32)+string(b'Low')
        self.assertEqual(list(ui.records(data)),[(('UI','D'*32),'Low')])
        self.assertFalse(list(ui.records(data[:-1])))
        self.assertFalse(list(ui.records(data[1:])))

    def test_existing_delegate(self):
        class Protected:
            def get_editor_property(self,name):
                self.name=name
                return self
            def is_bound(self):
                return True
        b=Protected()
        self.assertFalse(ui._attach(None,b))
        self.assertEqual(b.name,'on_generate_widget_event')


if __name__=='__main__':
    unittest.main()
