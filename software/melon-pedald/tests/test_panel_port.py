"""The ESP32 screen (software/melon-panel) gets the same messages as melon-display, on its own port."""
import json
import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from melon_pedald.display import Display    # noqa: E402


def listener():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(2)
    return s


class PanelPort(unittest.TestCase):
    def test_both_screens_get_the_message(self):
        with listener() as a, listener() as b:
            d = Display(port=a.getsockname()[1], panel_port=b.getsockname()[1])
            d.bypass(True)
            first, second = json.loads(a.recv(65535)), json.loads(b.recv(65535))
            self.assertEqual(first, second)
            self.assertTrue(first["bypass"])
            d.sock.close()

    def test_one_screen_missing(self):
        with listener() as a:
            gone = listener()
            port = gone.getsockname()[1]
            gone.close()
            d = Display(port=port, panel_port=a.getsockname()[1])
            for _ in range(3):
                d.bypass(False)
                self.assertFalse(json.loads(a.recv(65535))["bypass"])
            d.sock.close()


if __name__ == "__main__":
    unittest.main()
