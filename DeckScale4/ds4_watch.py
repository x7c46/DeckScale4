# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2026 Steam Machine Life

"""Catches Steam's interface freezing, while it's frozen.

Steam's interface (Gaming Mode, the Quick Access menu and every Decky plugin's panel) runs as pages of steamwebhelper,
which answer on the debugger port Decky uses (127.0.0.1:8080). The backend runs apart from them, so it still works
when they hang. ping() asks the background page (SharedJSContext, where plugin panels and Steam's own scripts run)
for 1+1. When it stops answering, stack() pauses that page for a moment and reads where its JavaScript is: the script
URLs name the code (a plugin's dist/index.js, Decky, or Steam's own), which a restart would otherwise erase.

Seen 2026-11-13 on the Steam Machine: after Cyberpunk 2077 closed, every Steam page stopped answering within five
seconds and steamwebhelper sat at 50% CPU; a minute later the debugger itself stopped answering, so the moment to read
the stack is right away. No third-party package: a minimal WebSocket client over a plain socket."""

import base64
import json
import os
import socket
import struct
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

import dk_process

DEBUGGER = "http://127.0.0.1:8080/json"
PAGE = "SharedJSContext"


class Cdp:
    """One page's DevTools connection (text frames only, which is all Chrome's protocol sends)."""

    def __init__(self, url, timeout):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "ws" or not parsed.hostname or not parsed.port:
            raise ValueError(f"invalid debugger URL: {url}")
        host_hdr = f"[{parsed.hostname}]:{parsed.port}" if ":" in parsed.hostname else f"{parsed.hostname}:{parsed.port}"
        path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
        deadline = time.monotonic() + timeout
        self.sock = socket.create_connection((parsed.hostname, parsed.port), timeout=timeout)
        try:
            key = base64.b64encode(os.urandom(16)).decode()
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("handshake")
            self.sock.settimeout(left)
            self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {host_hdr}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
            head = b""
            while b"\r\n\r\n" not in head:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("handshake")
                self.sock.settimeout(left)
                chunk = self.sock.recv(4096)
                if not chunk:
                    raise ConnectionError("the debugger closed the connection")
                head += chunk
                if len(head) > 65536:
                    raise ConnectionError("debugger handshake header too large")
            header, _, rest = head.partition(b"\r\n\r\n")
            if b" 101 " not in header.split(b"\r\n", 1)[0]:
                raise ConnectionError("the debugger refused the connection")
            self._buf = bytearray(rest)
            self.next_id = 0
            self.events = []
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _send(self, obj):
        data = json.dumps(obj).encode()
        n = len(data)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n)
                                if n < 1 << 16 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        mask = os.urandom(4)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _exact(self, n, deadline=None):
        if n <= 0:
            return b""
        chunks = []
        if self._buf:
            take = min(len(self._buf), n)
            chunks.append(bytes(self._buf[:take]))
            del self._buf[:take]
            n -= take
        while n > 0:
            if deadline is not None:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("recv")
                self.sock.settimeout(left)
            chunk = self.sock.recv(n)
            if not chunk:
                raise ConnectionError("the debugger closed the connection")
            chunks.append(chunk)
            n -= len(chunk)
        return b"".join(chunks)

    def recv(self, deadline=None):
        msg = b""
        while True:
            b1, b2 = self._exact(2, deadline)
            op = b1 & 0x0F
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2, deadline))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8, deadline))[0]
            if b2 & 0x80:  # a masked frame (servers don't send them, but read it right if one comes)
                mask = self._exact(4, deadline)
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(self._exact(n, deadline)))
            else:
                payload = self._exact(n, deadline)
            if op == 0x8:
                raise ConnectionError("the debugger closed the connection")
            if op in (0x9, 0xA):  # ping / pong control frames may arrive mid-fragment without clearing msg
                continue
            msg += payload
            if b1 & 0x80:
                parsed = json.loads(msg)
                if not isinstance(parsed, dict):
                    raise ValueError("CDP frame is not a JSON object")
                return parsed

    def call(self, method, params=None, deadline=None):
        """A command's reply; events that arrive first are kept in self.events. TimeoutError past deadline."""
        self.next_id += 1
        mine = self.next_id
        self._send({"id": mine, "method": method, "params": params or {}})
        while True:
            if deadline is not None:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError(method)
                self.sock.settimeout(left)
            m = self.recv(deadline)
            if m.get("id") == mine:
                return m
            self.events.append(m)


def _int_or_zero(v):
    return v if type(v) is int else 0


def _page_url(timeout):
    """The background page's debugger address; enforces a strict total deadline against slow HTTP drips."""
    deadline = time.monotonic() + timeout
    with urllib.request.urlopen(DEBUGGER, timeout=timeout) as r:
        raw_sock = getattr(getattr(r, "fp", None), "raw", None)
        sock = getattr(raw_sock, "_sock", None)
        reader = getattr(r, "read1", None) or r.read
        chunks = []
        total = 0
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("debugger page list")
            if sock is not None:
                try:
                    sock.settimeout(left)
                except OSError:
                    pass
            chunk = reader(16384)
            if not chunk:
                break
            total += len(chunk)
            if total > 4 * 1024 * 1024:
                raise ValueError("debugger page list too large")
            chunks.append(chunk)
    if time.monotonic() > deadline:
        raise TimeoutError("debugger page list")
    pages = json.loads(b"".join(chunks).decode("utf-8", "replace"))
    if not isinstance(pages, list):
        raise ValueError("debugger page list is not a JSON array")
    for p in pages:
        if isinstance(p, dict) and str(p.get("title", "")).startswith(PAGE):
            ws_url = p.get("webSocketDebuggerUrl")
            if isinstance(ws_url, str) and ws_url:
                return ws_url
    raise ConnectionError("no SharedJSContext page")


def ping(timeout=10):
    """ "ok" when Steam's background page answers within timeout seconds, "hung" when it doesn't, "debugger hung"
    when even the debugger's page list doesn't come, "off" when nothing listens (Steam starting, or no debugger)."""
    start = time.monotonic()
    deadline = start + timeout
    try:
        url = _page_url(timeout)
    except (socket.timeout, TimeoutError):
        return "debugger hung"
    except urllib.error.URLError as e:
        return "debugger hung" if isinstance(e.reason, (socket.timeout, TimeoutError)) else "off"
    except (OSError, ValueError):
        return "off"
    cdp = None
    try:
        left = deadline - time.monotonic()
        if left <= 0:
            return "hung"
        cdp = Cdp(url, left)
        r = cdp.call("Runtime.evaluate", {"expression": "1+1", "returnByValue": True}, deadline)
        res = r.get("result")
        inner = res.get("result") if isinstance(res, dict) else None
        return "ok" if isinstance(inner, dict) and inner.get("value") == 2 else "hung"
    except (socket.timeout, TimeoutError):
        return "hung"
    except (OSError, ValueError):
        return "off"
    finally:
        if cdp:
            cdp.close()


def stack(timeout=10):
    """Where the background page's JavaScript is right now: one line per call frame (function, script, line), read by
    pausing the page and resuming it at once. A list of lines saying why when it can't be read."""
    deadline = time.monotonic() + timeout
    cdp = None
    try:
        url = _page_url(timeout)
        left = deadline - time.monotonic()
        if left <= 0:
            return ["(the debugger didn't answer in time)"]
        cdp = Cdp(url, left)
        cdp._send({"id": 900001, "method": "Debugger.enable", "params": {}})
        cdp._send({"id": 900002, "method": "Debugger.pause", "params": {}})
        scripts, frames = {}, None
        while frames is None:
            left = deadline - time.monotonic()
            if left <= 0:
                return ["(the page didn't pause in time: Steam's process itself may be stuck, not a script)"]
            cdp.sock.settimeout(left)
            m = cdp.recv(deadline)
            params = m.get("params") if isinstance(m.get("params"), dict) else {}
            if m.get("method") == "Debugger.scriptParsed":
                sid = params.get("scriptId")
                if isinstance(sid, (str, int)):
                    surl = params.get("url")
                    scripts[sid] = surl if isinstance(surl, str) else ""
            elif m.get("method") == "Debugger.paused":
                raw_frames = params.get("callFrames", [])
                frames = raw_frames if isinstance(raw_frames, list) else []
        lines = []
        for f in frames[:30]:
            if not isinstance(f, dict):
                continue
            loc = f.get("location")
            if not isinstance(loc, dict):
                loc = {}
            script_id = loc.get("scriptId")
            script_url = scripts.get(script_id) if isinstance(script_id, (str, int)) else ""
            raw_url = f.get("url")
            url = script_url or (raw_url if isinstance(raw_url, str) else "") or "(no script name)"
            raw_fn = f.get("functionName")
            fn = raw_fn if isinstance(raw_fn, str) and raw_fn else "(anonymous)"
            lines.append(f"{fn}  {url}:{_int_or_zero(loc.get('lineNumber')) + 1}:"
                         f"{_int_or_zero(loc.get('columnNumber')) + 1}")
        cdp._send({"id": 900003, "method": "Debugger.resume", "params": {}})
        cdp._send({"id": 900004, "method": "Debugger.disable", "params": {}})
        return lines or ["(paused, but no call frames: the page was idle when it paused)"]
    except (socket.timeout, TimeoutError):
        return ["(the debugger didn't answer in time)"]
    except (OSError, ValueError) as e:
        return [f"(couldn't read it: {e})"]
    finally:
        if cdp:
            time.sleep(0.2)  # let the resume go out before the socket closes
            cdp.close()


def _run(cmd, limit=6000):
    try:
        out = dk_process.run(cmd, timeout=10, capture_output=True).stdout
    except (OSError, subprocess.SubprocessError) as e:
        return f"({cmd[0]} couldn't run: {e})"
    return out[-limit:]


def _tail(path, lines=40):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(f.tell() - 64 * 1024, 0))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return f"(no {os.path.basename(path)})"
    return "\n".join(text.splitlines()[-lines:])


def system_lines(home):
    """What the system was doing: the busiest processes, the last minute of the system log, Steam's own logs."""
    steam_logs = os.path.join(home, ".local", "share", "Steam", "logs")
    return [
        "== Busiest processes ==",
        "\n".join(line[:220] for line in
                  _run(["ps", "-eo", "pid,etimes,pcpu,rss,stat,args", "--sort=-pcpu"], 200000).splitlines()[:16]),
        "", "== System log, last minute ==",
        _run(["journalctl", "-b", "--no-pager", "-o", "short-iso", "--since", "-60s"], 12000),
        "", "== Steam: console_log.txt (end) ==", _tail(os.path.join(steam_logs, "console_log.txt")),
        "", "== Steam: gameprocess_log.txt (end) ==", _tail(os.path.join(steam_logs, "gameprocess_log.txt")),
        "", "== Steam: webhelper.txt (end) ==", _tail(os.path.join(steam_logs, "webhelper.txt"), 20),
    ]
