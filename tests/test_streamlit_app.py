import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


class AppSmokeTest(unittest.TestCase):
    def test_capacity_updates_and_policy_switches(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py")).run(timeout=30)
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].value, "1,195")
        self.assertEqual(app.metric[1].value, "45.7%")
        app.slider[0].set_value(100).run(timeout=30)
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].value, "0")
        app.radio[0].set_value("Intent").run(timeout=30)
        app.select_slider[0].set_value(50).run(timeout=30)
        self.assertTrue(any("Intent minus FIFO:" in item.value for item in app.markdown))
        self.assertFalse(app.exception)


if __name__ == "__main__":
    unittest.main()
