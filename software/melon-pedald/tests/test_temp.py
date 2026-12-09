import os
import tempfile
import unittest

from melon_pedald.temp import cpu_temp


class CpuTempTest(unittest.TestCase):
    def test_reads_millidegrees(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("61234\n")
        try:
            self.assertEqual(cpu_temp(f.name), 61.2)
        finally:
            os.unlink(f.name)

    def test_no_sensor(self):
        self.assertIsNone(cpu_temp("/no/such/file"))


if __name__ == "__main__":
    unittest.main()
