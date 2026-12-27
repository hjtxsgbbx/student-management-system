"""Isolated Playwright comparison. Uses no Folio code or account."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
import json
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import sync_playwright


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        data = b"direct" if self.path.startswith("/item") else b"<html lang=en>Test</html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def run_pair(browser, base, mode, index):
    context = browser.new_context()
    page = context.new_page()
    page.goto(base)
    pattern = "**/item?*"
    received = []
    sent = []

    def match(route):
        tag = route.request.url.split("?")[-1]
        sent.append(tag)
        route.fulfill(status=200, content_type="text/plain", body=tag)

    try:
        if mode=="fixed":
            page.route(pattern,match)
        for attempt in range(1,5):
            if mode=="replace":
                page.route(pattern,match,times=1)
            value = page.evaluate("""async n=>{
                const r=await fetch('/item?'+n,{cache:'no-store'})
                return await r.text()
            }""",str(attempt))
            received.append(value)
    finally:
        context.close()
    return dict(round=index, mode=mode, sent=sent, received=received)


def main(destination):
    destination.mkdir(exist_ok=False,parents=True)
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        worker = Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            base = "http://127.0.0.1:" + str(server.server_port)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chromium")
                result = dict(start=datetime.now(timezone.utc).isoformat(),playwright=version("playwright"),
                              browser=browser.version, channel="chromium", trials=[])
                for i in range(1,13):
                    for mode in (("replace","fixed") if i%2 else ("fixed","replace")):
                        result["trials"].append(run_pair(browser,base,mode,i))
                browser.close()
        finally:
            server.shutdown()
            worker.join()
    (destination/"results.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    for mode in ("replace","fixed"):
        trials = [r for r in result["trials"] if r["mode"]==mode]
        print(mode, "direct responses",sum(r["received"].count("direct") for r in trials),"/",4*len(trials))


if __name__=="__main__":
    main(Path(sys.argv[1]))
