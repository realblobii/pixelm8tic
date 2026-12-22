"""Exercise worker wake, idle shutdown and request recovery without systemd."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import helper

class WakeTest(unittest.TestCase):
    def test_idle_and_reactivation(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            jobs = root/'jobs'
            jobs.mkdir()
            with patch.multiple(helper, JOBS=jobs, RESULTS=root/'results'):
                wake = jobs/'wake'
                wake.write_text('1')
                helper.serve(on_demand=True,idle=0)
                self.assertFalse(wake.exists())
                job = Path((jobs/'ready').read_text())
                self.assertEqual(job,helper.pending_job())
                Image.new('RGB',(16,16),'blue').save(job/'test_base.png')
                (job/'request').write_text('8 0 0 0 32 5 5 5 0 1 20 1 0')
                wake.write_text('1')
                helper.serve(on_demand=True,idle=0)
                with Image.open((job/'done').read_text()) as result:
                    self.assertEqual(result.getpixel((2,2)),(0,0,255,255))
                self.assertNotEqual(job,helper.pending_job())
                self.assertFalse(wake.exists())

if __name__ == '__main__':
    unittest.main()
