"""
Unit and Local-Server Integration Tests for Stage 2 Headless Browser Research.
"""

import http.server
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.browser import JarvisBrowser, _unwrap_ddg_url, validate_http_url
from core.tools import JarvisTools


class _LocalTestHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        html = (
            "<!doctype html><html><head><title>JARVIS Local Test Page</title>"
            "<style>body{font-family:sans-serif;}</style></head>"
            "<body><nav>SkipNav</nav><main><h1>Autonomous Research Online</h1>"
            "<p>Playwright local extraction works cleanly.</p>"
            "<a href='https://example.org/docs'>Example Docs</a></main>"
            "<script>console.log('ignored script');</script></body></html>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html)))
        self.end_headers()
        self.wfile.write(html)

    def log_message(self, format, *args):
        return


class TestJarvisBrowser(unittest.TestCase):
    def test_url_validation_and_ddg_unwrap(self):
        self.assertEqual(validate_http_url("example.com"), "https://example.com")
        self.assertEqual(validate_http_url("http://127.0.0.1:8080/test"), "http://127.0.0.1:8080/test")
        self.assertIsNone(validate_http_url("file:///etc/passwd"))
        self.assertIsNone(validate_http_url("javascript:alert(1)"))

        ddg = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fwiki.archlinux.org%2Ftitle%2FHyprland&rut=abc"
        self.assertEqual(_unwrap_ddg_url(ddg), "https://wiki.archlinux.org/title/Hyprland")

    def test_browse_local_server_text_links_and_screenshot(self):
        """Launch real headless Chromium via Playwright against an ephemeral local HTTP server."""
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _LocalTestHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        with tempfile.TemporaryDirectory() as tmpdir:
            try:
                browser = JarvisBrowser(snapshots_dir=Path(tmpdir), timeout_ms=10000)
                url = f"http://127.0.0.1:{port}/"

                out_text = browser.browse_url(url, extract="text", screenshot=True)
                self.assertIn("Title: JARVIS Local Test Page", out_text)
                self.assertIn("Autonomous Research Online", out_text)
                self.assertIn("Playwright local extraction works cleanly.", out_text)
                self.assertNotIn("ignored script", out_text)
                self.assertIn("Screenshot saved:", out_text)
                shots = list(Path(tmpdir).glob("web_*.png"))
                self.assertEqual(len(shots), 1)

                out_links = browser.browse_url(url, extract="links")
                self.assertIn("Example Docs: https://example.org/docs", out_links)

                # Verify JarvisTools dispatch
                tools = JarvisTools()
                tools._browser = browser
                tool_out = tools.execute("browse_url", {"url": url, "extract": "text"})
                self.assertIn("Autonomous Research Online", tool_out)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
