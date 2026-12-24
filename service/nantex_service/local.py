"""Serves the handler over plain HTTP for local use; Lambda never runs this."""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from nantex_service.handler import handler


class _Handler(BaseHTTPRequestHandler):
    def _serve(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        response = handler({
            "requestContext": {"http": {"method": self.command, "sourceIp": self.client_address[0]}},
            "headers": dict(self.headers),
            "body": base64.b64encode(body).decode(),
            "isBase64Encoded": True,
        })
        data = response["body"].encode()
        if response.get("isBase64Encoded"):
            data = base64.b64decode(data)
        self.send_response(response["statusCode"])
        for name, value in response["headers"].items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = _serve

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), _Handler).serve_forever()
