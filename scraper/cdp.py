"""Ejecuta JavaScript en la pestaña del Congreso de un Chrome real abierto con --remote-debugging-port.

Sirve para correr los trabajos de scraper/js/ en el mini PC (Chrome con ventana en su escritorio),
igual que se hacen con javascript_tool en el navegador integrado. Solo biblioteca estándar.

Uso:  python3 cdp.py [--port 9222] [--salida archivo.json] < codigo.js
      echo '({...window.__prog})' | python3 cdp.py
El valor devuelto (awaitPromise, returnByValue) se imprime como JSON, o se guarda en --salida.
"""
import argparse, base64, json, os, socket, struct, sys, urllib.request


def pestana(port):
    lista = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
    for t in lista:
        if t.get("type") == "page" and "congreso.gob.gt" in t.get("url", ""):
            return t["webSocketDebuggerUrl"]
    raise SystemExit("No hay pestaña del Congreso abierta")


class WS:
    def __init__(self, url):
        resto = url.split("://", 1)[1]
        hostport, ruta = resto.split("/", 1)
        host, port = hostport.split(":")
        self.s = socket.create_connection((host, int(port)))
        clave = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{ruta} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n"
                        f"Connection: Upgrade\r\nSec-WebSocket-Key: {clave}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        cab = b""
        while b"\r\n\r\n" not in cab:
            cab += self.s.recv(1)
        if b" 101 " not in cab.split(b"\r\n")[0]:
            raise SystemExit("Handshake fallido: " + cab.decode(errors="replace"))

    def _leer(self, n):
        b = b""
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c:
                raise SystemExit("Conexión cerrada")
            b += c
        return b

    def enviar(self, texto):
        datos = texto.encode()
        mascara = os.urandom(4)
        n = len(datos)
        if n < 126:
            cab = struct.pack("!BB", 0x81, 0x80 | n)
        elif n < 65536:
            cab = struct.pack("!BBH", 0x81, 0x80 | 126, n)
        else:
            cab = struct.pack("!BBQ", 0x81, 0x80 | 127, n)
        self.s.sendall(cab + mascara + bytes(b ^ mascara[i % 4] for i, b in enumerate(datos)))

    def recibir(self):
        mensaje = b""
        while True:
            b1, b2 = self._leer(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._leer(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._leer(8))[0]
            datos = self._leer(n)
            op = b1 & 0x0F
            if op == 9:       # ping
                continue
            mensaje += datos
            if b1 & 0x80:
                return mensaje.decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--salida")
    a = ap.parse_args()
    codigo = sys.stdin.read()
    ws = WS(pestana(a.port))
    ws.enviar(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
        "expression": codigo, "awaitPromise": True, "returnByValue": True, "replMode": True}}))
    while True:
        r = json.loads(ws.recibir())
        if r.get("id") == 1:
            break
    res = r.get("result", {})
    if "exceptionDetails" in res:
        raise SystemExit("Error JS: " + json.dumps(res["exceptionDetails"], ensure_ascii=False)[:2000])
    valor = res.get("result", {}).get("value")
    texto = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False)
    if a.salida:
        open(a.salida, "w", encoding="utf-8").write(texto)
        print(f"guardado {a.salida} ({len(texto)} caracteres)")
    else:
        sys.stdout.write(texto + "\n")


if __name__ == "__main__":
    main()
