"""Three KISS ports. Only the middle station has a path to both endpoints."""
import collections
import socketserver
import threading

NEIGHBORS = ({1}, {0, 2}, {1})


class Channel:
    def __init__(self):
        self.lock = threading.Lock()
        self.peers = {}
        self.count = collections.Counter()
        self.cut = False

    def endpoint(self, slot, cleanup):
        server = Server(("127.0.0.1", 0), Frames)
        server.channel = self
        server.slot = slot
        cleanup.enter_context(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cleanup.callback(server.shutdown)
        return server.server_address[1]

    def send(self, sender, packet):
        with self.lock:
            for target in NEIGHBORS[sender]:
                if self.cut and {sender, target} == {1, 2}:
                    continue
                if stream := self.peers.get(target):
                    try:
                        stream.sendall(packet)
                    except OSError:
                        continue
                    self.count[sender, target] += 1


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True


class Frames(socketserver.BaseRequestHandler):
    def handle(self):
        channel = self.server.channel
        slot = self.server.slot
        with channel.lock:
            channel.peers[slot] = self.request
        pending = b""
        try:
            while data := self.request.recv(8192):
                packets = (pending + data).split(b"\xc0")
                pending = packets.pop()
                if len(pending) > 16384:
                    raise ValueError("oversize KISS frame")
                for packet in packets:
                    # Port zero data only. KISS parameters stay at their TNC.
                    if packet[:1] == b"\x00" and len(packet) > 1:
                        channel.send(slot, b"\xc0" + packet + b"\xc0")
        except ConnectionError:
            pass
        finally:
            with channel.lock:
                if channel.peers.get(slot) is self.request:
                    del channel.peers[slot]
