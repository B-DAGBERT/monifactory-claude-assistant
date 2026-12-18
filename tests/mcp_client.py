"""Client de qualification JSON-RPC indépendant du SDK. Rien sur le réseau."""

import json
import os
import queue
import subprocess
import threading
from contextlib import contextmanager

from monifactory_assistant.commands.mcp import ENTRY, environment, interpreter


class Client:
    def __init__(self, game, python=None):
        self.counter = 0
        self.proc = subprocess.Popen(
            [str(python or interpreter(environment())), "-I", "-B", str(ENTRY)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, "MINECRAFT_DIR": str(game)},
        )
        self.lines = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def send(self, method, params, notify=False):
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            self.counter += 1
            msg["id"] = self.counter
        self.proc.stdin.write(json.dumps(msg).encode() + b"\n")
        self.proc.stdin.flush()
        return msg.get("id")

    def read(self, timeout=22):
        raw = self.lines.get(timeout=timeout)
        if raw is None:
            raise EOFError("Serveur arrêté.")
        msg = json.loads(raw)
        assert msg["jsonrpc"] == "2.0"
        return msg

    def request(self, method, params):
        i = self.send(method, params)
        while True:
            msg = self.read()
            if "id" not in msg:
                continue
            if msg["id"] != i:
                raise ValueError("ID inattendu")
            return msg["result"]

    def initialize(self):
        result = self.request(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "clientInfo": {"name": "monifactory-check", "version": "1"},
                "capabilities": {},
            },
        )
        self.send("notifications/initialized", {}, True)
        return result

    def call(self, name, **kwargs):
        return self.request("tools/call", {"name": name, "arguments": kwargs})

    def close(self):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.reader.join(timeout=2)
        self.proc.stdout.close()
        self.proc.stderr.close()


@contextmanager
def connection(game, python=None):
    client = Client(game, python)
    try:
        client.initialize()
        yield client
    finally:
        client.close()
