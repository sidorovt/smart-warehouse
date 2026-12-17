import os
import queue
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

ROOT = Path(__file__).resolve().parents[1]
LOCAL = "http://127.0.0.1:19864"
HOME = Path(os.environ["LOCALAPPDATA"]) / "StockSightDemo"
HOME.mkdir(exist_ok=True)
os.chdir(ROOT)
flags = subprocess.CREATE_NO_WINDOW
ssh = None
events = queue.Queue()
stop = threading.Event()
deadline = 0


def run(*args, timeout=180):
    return subprocess.run(
        args, capture_output=True, creationflags=flags, timeout=timeout
    ).returncode


def launch():
    global ssh, deadline
    try:
        import base64
        import gzip
        import json
        import re
        import secrets
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        import httpx

        events.put("Запускаю Docker Desktop…")
        if run("docker", "info", timeout=25):
            run("docker", "desktop", "start", "--timeout", "120")
        events.put("Проверяю контейнеры StockSight…")
        if run(
            "docker",
            "compose",
            "-p",
            "stocksight",
            "--env-file",
            ".env.docker",
            "-f",
            "docker-compose.yml",
            "-f",
            "docker-compose.demo.yml",
            "up",
            "-d",
            "--wait",
            "--wait-timeout",
            "120",
            timeout=300,
        ):
            raise RuntimeError(
                "Проверь Docker Desktop и файл .env.docker. Затем повтори запуск."
            )
        events.put("Подготавливаю 30 демонстрационных товаров…")
        client = httpx.Client(base_url=LOCAL, trust_env=False, timeout=90)
        if not client.get("/api/v1/health").raise_for_status().json()["dataset_loaded"]:
            client.post("/api/v1/imports/demo").raise_for_status()
        events.put(("local",))

        cache = {}

        def load(path):
            r = client.get(path).raise_for_status()

            cache[path] = (r.content, r.headers["content-type"])

            return r

        html = load("/").text

        for a in re.findall(r'"(/assets/[\w.-]+)"', html):
            load(a)

        load("/api/v1/health")

        data = load("/api/v1/skus").json()

        if data["import"]["source"] != "synthetic_demo" or len(data["items"]) != 30:
            raise RuntimeError("Обнаружены другие данные. Публикация отменена.")

        for x in data["items"]:
            load("/api/v1/skus/" + x["sku_id"] + "/forecast")

        js = next(v[0].decode() for k, v in cache.items() if k.endswith(".js"))

        css = next(v[0].decode() for k, v in cache.items() if k.endswith(".css"))

        assert "</script" not in js.lower()

        payload = {
            k: json.loads(cache[k][0])
            for k in ["/api/v1/health", "/api/v1/skus", "/api/v1/skus/SKU-005/forecast"]
        }

        shim = (
            "const seed="
            + json.dumps(payload, ensure_ascii=True).replace("<", r"\u003c")
            + ";const orig=window.fetch.bind(window);window.fetch=(url,opt)=>Object.hasOwn(seed,url)?Promise.resolve(Response.json(seed[url])):orig(url,opt);"
        )

        html = (
            html.split("<script")[0]
            + "<style>"
            + css
            + '</style></head><body><div id="root"><p style="padding:30px">StockSight · Загружаем обзор склада…</p></div><script>'
            + shim
            + '</script><script type="module">'
            + js
            + "</script></body></html>"
        )

        cache["/"] = (html.encode(), "text/html; charset=utf-8")

        password = secrets.token_hex(6)

        auth = "Basic " + base64.b64encode(("demo:" + password).encode()).decode()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, status, body=b"", typ="text/plain; charset=utf-8"):
                self.send_response(status)

                if len(body) > 512 and "gzip" in self.headers.get(
                    "Accept-Encoding", ""
                ):
                    body = gzip.compress(body)

                    self.send_header("Content-Encoding", "gzip")

                self.send_header("Content-Length", str(len(body)))

                self.send_header("Cache-Control", "private, no-store")

                self.send_header("Content-Type", typ)

                self.send_header("X-Frame-Options", "DENY")

                if status == 401:
                    self.send_header("WWW-Authenticate", 'Basic realm="StockSight"')

                self.end_headers()

                self.wfile.write(body)

            def do_GET(self):
                if not secrets.compare_digest(
                    self.headers.get("Authorization", "").encode(), auth.encode()
                ):
                    return self.reply(401)

                if self.command == "GET" and self.path in cache:
                    return self.reply(200, *cache[self.path])

                if self.command == "POST" and self.path in (
                    "/api/v1/orders/export?format=csv",
                    "/api/v1/orders/export?format=xlsx",
                ):
                    try:
                        n = int(self.headers["Content-Length"])

                        if not 0 < n < 4096:
                            raise ValueError()

                        v = json.loads(self.rfile.read(n))

                        if v["import_id"] != data["import"]["import_id"]:
                            raise ValueError()

                        r = client.post(
                            self.path,
                            json={"sku_ids": v["sku_ids"], "import_id": v["import_id"]},
                        )

                        return self.reply(
                            r.status_code, r.content, r.headers["content-type"]
                        )

                    except Exception:
                        return self.reply(400)

                self.reply(
                    403,
                    '{"detail":"Импорт доступен только на ноутбуке"}'.encode(),
                    "application/json",
                )

            do_POST = do_GET

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        events.put("Подключаю Pinggy и проверяю ссылку…")
        key = HOME / "demo_key"
        if not key.exists() and run(
            "ssh-keygen",
            "-q",
            "-t",
            "ed25519",
            "-N",
            "",
            "-C",
            "stocksight-demo",
            "-f",
            str(key),
        ):
            raise RuntimeError("Не удалось создать ключ демонстрации.")
        if stop.is_set():
            return
        ssh = subprocess.Popen(
            [
                "ssh.exe",
                "-F",
                "none",
                "-p",
                "443",
                "-i",
                "demo_key",
                "-o",
                "IdentityAgent=none",
                "-o",
                "IdentitiesOnly=yes",
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=12",
                "-o",
                "UserKnownHostsFile=known_hosts",
                "-o",
                "StrictHostKeyChecking=accept-new",
                "-o",
                "ServerAliveInterval=15",
                "-o",
                "ServerAliveCountMax=2",
                "-o",
                "ExitOnForwardFailure=yes",
                "-T",
                "-R",
                f"0:127.0.0.1:{server.server_port}",
                "demo@free.pinggy.io",
            ],
            cwd=HOME,
            creationflags=flags,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        if stop.is_set():
            ssh.terminate()
            return
        urls = queue.Queue()

        def read():
            for line in ssh.stdout:
                for url in re.findall(
                    r"https://[a-zA-Z0-9-]+\.(?:free\.pinggy\.(?:net|link|online|live|io)|run\.pinggy-free\.link)\b",
                    line,
                ):
                    urls.put(url)
            urls.put(None)

        threading.Thread(target=read, daemon=True).start()
        deadline = time.monotonic() + 55 * 60
        while True:
            try:
                url = urls.get(timeout=20)
            except queue.Empty:
                url = None
            if not url:
                raise RuntimeError(
                    "Нет связи с Pinggy. Проверь интернет или открой сайт на ноутбуке."
                )
            try:
                with httpx.Client(timeout=10, trust_env=False) as test:
                    r = test.get(
                        url,
                        headers={"Authorization": auth, "X-Pinggy-No-Screen": "true"},
                    )
                    if (
                        r.status_code == 200
                        and "const seed=" in r.text
                        and test.get(
                            url, headers={"X-Pinggy-No-Screen": "true"}
                        ).status_code
                        == 401
                    ):
                        break
            except httpx.HTTPError:
                continue
        events.put((url, password))
        while not stop.wait(1):
            if ssh.poll() is not None:
                raise RuntimeError("Соединение прервано. Открой ярлык заново.")
            if time.monotonic() >= deadline:
                raise RuntimeError("Время истекло. Открой ярлык заново.")
    except Exception as exc:
        events.put(("error", str(exc)[:155]))
    finally:
        if ssh and ssh.poll() is None:
            ssh.terminate()


def finish():
    stop.set()
    if ssh and ssh.poll() is None:
        ssh.terminate()
    root.destroy()


guard = socket.socket()
try:
    guard.bind(("127.0.0.1", 19867))
except OSError:
    if "--check" in sys.argv:
        sys.exit("Порт 19867 занят. Проверка не выполнена.")
    messagebox.showinfo(
        "StockSight",
        "Окно показа уже открыто или порт 19867 занят. Проверь панель задач.",
    )
    sys.exit(0)
root = tk.Tk()
if "--check" in sys.argv:
    root.withdraw()
root.title("StockSight | Показ проекта")
root.configure(bg="white")
body = tk.Frame(root, bg="white", padx=28, pady=24)
body.pack(fill="both", expand=True)


def label(text, size=11, color="#24384c"):
    w = tk.Label(
        body,
        text=text,
        fg=color,
        bg="white",
        font=("Segoe UI", size),
        anchor="w",
        justify="left",
        wraplength=550,
    )
    w.pack(fill="x", pady=5)
    return w


label("StockSight   /   Демонстрация", 18)
status = label("Подготовка…", 11, "#087462")
urlvar = tk.StringVar()
entry = ttk.Entry(
    body, textvariable=urlvar, state="readonly", width=58, font=("Segoe UI", 11)
)
entry.pack(fill="x", pady=8, ipady=6)
credentials = label("Ссылка и пароль появятся после проверки.", 12)


def copy():
    root.clipboard_clear()
    root.clipboard_append(urlvar.get())
    copybtn.configure(text="Ссылка скопирована")


buttons = tk.Frame(body, bg="white")
buttons.pack(fill="x", pady=10)
copybtn = ttk.Button(buttons, text="Копировать ссылку", command=copy, state="disabled")
copybtn.pack(side="left")
local = ttk.Button(
    buttons,
    text="Открыть на ноутбуке",
    command=lambda: webbrowser.open(LOCAL),
    state="disabled",
)
local.pack(side="left", padx=8)
ttk.Button(buttons, text="Завершить показ", command=finish).pack(side="right")
label(
    "Оставь окно открытым и не закрывай крышку ноутбука. Кнопка «Завершить показ» закроет эту ссылку. Локальный сайт продолжит работать.",
    10,
    "#506478",
)


def tick():
    while not events.empty():
        msg = events.get()
        if isinstance(msg, str):
            status.configure(text=msg)
        elif msg[0] == "local":
            local.configure(state="normal")
        elif msg[0] == "error":
            urlvar.set("")
            copybtn.configure(state="disabled")
            credentials.configure(
                text="Для новой попытки закрой окно и снова открой ярлык."
            )
            status.configure(text=msg[1], fg="#b33838")
            if "--check" in sys.argv:
                print("ERROR", msg[1], flush=True)
                finish()
                sys.exit(1)
        else:
            urlvar.set(msg[0])
            credentials.configure(text="Логин   demo       Пароль   " + msg[1])
            copybtn.configure(state="normal")
            if "--check" in sys.argv:
                print("OK: external page and authentication verified", flush=True)
                finish()
                return
    if urlvar.get():
        left = max(0, int(deadline - time.monotonic()))
        status.configure(text=f"Ссылка готова. Осталось {left // 60:02}:{left % 60:02}")
    root.after(300, tick)


root.protocol("WM_DELETE_WINDOW", finish)
threading.Thread(target=launch, daemon=True).start()
tick()
root.mainloop()
