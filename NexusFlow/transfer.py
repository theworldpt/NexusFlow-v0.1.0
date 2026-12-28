"""Direct HTTPS range downloads. No cookies, persisted links or system proxy."""
import hashlib
import http.client
import ipaddress
import json
import os
import queue
import re
import socket
import ssl
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, unquote
from email.message import Message

HOST = "files.nexus-cdn.com"
BLOCK = 4 * 1024 * 1024
SAMPLE = 32768


class DownloadError(Exception):
    """Safe, user-facing error without request data."""


def validate(link):
    u = urlsplit(link.strip())
    if (u.scheme != "https" or u.netloc != HOST or u.fragment
            or not u.path.startswith("/") or len(u.path) < 2 or not u.query
            or not link.strip().isascii() or any(ord(c) <= 32 for c in link.strip())):
        raise DownloadError("请输入 files.nexus-cdn.com 的完整 HTTPS 下载直链")
    return u.path, u.path + "?" + u.query


def nodes(extra):
    addresses = [a[4][0] for a in socket.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)]
    addresses.extend(extra.replace(",", " ").split())
    try:
        parsed = list(dict.fromkeys(ipaddress.ip_address(i) for i in addresses))
    except ValueError:
        raise DownloadError("节点地址格式错误") from None
    valid = [str(i) for i in parsed if i.is_global and not i.is_multicast]
    if not valid or len(valid) > 16:
        raise DownloadError("需要 1 至 16 个公网 CDN 地址")
    return valid


class Connection(http.client.HTTPSConnection):
    def __init__(self, address, context):
        super().__init__(HOST, timeout=15, context=context)
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=HOST)
        except BaseException:
            raw.close()
            raise


def request(c, target, start, end, size=None, tag=None):
    headers = {"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"}
    if tag:
        headers["If-Match"] = tag
    c.request("GET", target, headers=headers)
    r = c.getresponse()
    if r.status != 206:
        raise DownloadError(f"HTTP {r.status}，请检查链接有效期、请求频率及分段支持")
    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", r.getheader("Content-Range", ""))
    if not match:
        raise DownloadError("服务器未返回有效的分段范围")
    a, b, total = map(int, match.groups())
    if (total < 1 or a != start or b != min(end, total - 1)
            or (size is not None and total != size)
            or r.getheader("Content-Encoding", "identity").lower() != "identity"
            or r.getheader("Content-Length", str(b-a+1)) != str(b-a+1)
            or (tag and r.getheader("ETag") != tag)):
        raise DownloadError("文件版本或返回范围不匹配，已停止")
    return r, total



def archive_name(path, disposition, sample):
    """Use a safe basename only. Opaque CDN IDs get a stable local name."""
    name = ""
    if disposition:
        try:
            match = re.search(r"(?:^|;)\s*filename\*\s*=\s*([^;]+)", disposition, re.I)
            if match:
                charset, _, raw = match.group(1).strip(' "').split("'", 2)
                name = unquote(raw, encoding=charset or "utf-8")
            if not name:
                msg = Message()
                msg["Content-Disposition"] = disposition
                name = msg.get_filename() or ""
        except (ValueError, LookupError, UnicodeError):
            name = ""
    ext = next((suffix for magic, suffix in (
        (b"PK\x03\x04", ".zip"), (b"PK\x05\x06", ".zip"),
        (b"7z\xbc\xaf\x27\x1c", ".7z"), (b"Rar!\x1a\x07", ".rar"),
        (b"\x1f\x8b", ".gz")) if sample.startswith(magic)), "")
    if not name:
        candidate = unquote(path.rsplit("/", 1)[-1])
        if "." in candidate:
            name = candidate
    name = re.split(r"[/\\]", name)[-1]
    name = re.sub(r'[\x00-\x1f<>:"|?*\u202a-\u202e\u2066-\u2069]', "_", name).strip(". ")
    if not name:
        name = "Nexus-" + hashlib.sha256(path.encode()).hexdigest()[:12]
    if re.match(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9]) *(?:\.|$)", name, re.I):
        name = "_" + name
    suffix = Path(name).suffix.lower()
    if suffix not in {".zip", ".7z", ".rar", ".gz", ".bz2", ".xz", ".tar", ".zst",
                       ".001", ".omod", ".fomod", ".pak", ".bin"}:
        name += ext or ".bin"
    return Path(name).stem[:120].rstrip(". ") + Path(name).suffix


def destination(folder, name, identity):
    # A refreshed signature or a new display name must not lose a checkpoint.
    for state in folder.glob("*.progress.json"):
        try:
            if state.is_symlink() or state.stat().st_size > 8388608:
                continue
            item = json.loads(state.read_text("utf8"))
            base = state.name.removesuffix(".progress.json")
            if (isinstance(item, dict) and item.get("id") == identity
                    and base and Path(base).suffix.lower() == Path(name).suffix.lower()
                    and not (folder / base).exists()):
                return folder / base
        except (OSError, ValueError):
            continue
    for n in range(10000):
        candidate = folder / (name if not n else f"{Path(name).stem} ({n}){Path(name).suffix}")
        if not any(os.path.lexists(str(candidate) + suffix)
                   for suffix in ("", ".part", ".progress.json", ".lock")):
            return candidate
    raise DownloadError("同名文件过多，请更换目录")


def probe(ip, ctx, target):
    c = Connection(ip, ctx)
    try:
        start = time.monotonic()
        r, size = request(c, target, 0, SAMPLE - 1)
        sample = r.read()
        if len(sample) != min(size, SAMPLE):
            raise OSError("short probe")
        tag = r.getheader("ETag", "")
        tag = tag if tag.startswith('"') and tag.endswith('"') else None
        name = archive_name(target.split("?", 1)[0], r.getheader("Content-Disposition", ""), sample)
        return time.monotonic() - start, ip, size, hashlib.sha256(sample).hexdigest(), tag, name
    except (OSError, http.client.HTTPException):
        return None
    finally:
        c.close()


class Limiter:
    def __init__(self, speed):
        self.rate = speed
        self.next = 0
        self.lock = threading.Lock()

    def wait(self, amount, stop):
        with self.lock:
            now = time.monotonic()
            self.next = max(now, self.next) + amount / self.rate
            delay = self.next - now
        return stop.wait(delay)


def download(link, output, workers, extra, stop, report, rate=1450000, on_path=None):
    path, target = validate(link)
    if not 1 <= workers <= 136 or not 100000 <= rate <= 1500000:
        raise DownloadError("连接数或速度设置超出范围")
    report("正在测试 CDN 节点…", 0, 0)
    ctx = ssl.create_default_context()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = sorted(filter(None, pool.map(
            lambda ip: probe(ip, ctx, target), nodes(extra))))
    if not results:
        raise DownloadError("没有可用的直连节点，请检查网络")
    _, _, size, sample, tag, name = results[0]
    hosts = [row[1] for row in results if row[2:5] == results[0][2:5]]
    identity = hashlib.sha256(json.dumps(
        [path, size, sample, tag, BLOCK]).encode()).hexdigest()
    if stop.is_set():
        return False
    dest = Path(output).absolute()
    if dest.is_dir():
        dest = destination(dest, name, identity)
    if on_path:
        on_path(dest)
    part = dest.with_name(dest.name + ".part")
    state = dest.with_name(dest.name + ".progress.json")
    guard = dest.with_name(dest.name + ".lock")
    if dest.exists():
        raise DownloadError("目标文件已存在，请另选文件名")
    try:
        guard.mkdir()
    except FileExistsError:
        raise DownloadError("任务已锁定，请检查其他窗口或参考 README") from None
    try:
        count = (size + BLOCK - 1) // BLOCK
        done = set()
        if state.exists() or part.exists():
            if part.is_symlink() or state.is_symlink() or not state.is_file() or not part.is_file() or part.stat().st_size != size:
                raise DownloadError("断点文件不完整，请另选文件名")
            data = json.loads(state.read_text("utf8"))
            if data["id"] != identity or any(type(i) is not int or not 0 <= i < count
                                             for i in data["done"]):
                raise DownloadError("断点属于其他文件或内容已改变")
            done.update(data["done"])
        else:
            with part.open("xb") as f:
                f.truncate(size)

        def save():
            temp = guard / "checkpoint"
            temp.write_text(json.dumps({"id": identity, "done": sorted(done)}), "utf8")
            os.replace(temp, state)

        save()
        pending = queue.Queue()
        for i in range(count):
            if i not in done:
                pending.put(i)
        total = sum(min(BLOCK, size - i * BLOCK) for i in done)
        label = f"下载中 · {len(hosts)} 个节点"
        report(label, total, size)
        limiter = Limiter(rate)
        lock = threading.Lock()

        def worker(k):
            nonlocal total
            c = None
            idx = k % len(hosts)
            try:
                with part.open("r+b", buffering=0) as f:
                    while not stop.is_set():
                        try:
                            i = pending.get_nowait()
                        except queue.Empty:
                            return
                        p = BLOCK * i
                        end = min(size, p + BLOCK) - 1
                        f.seek(p)
                        for retry in range(5):
                            if stop.is_set():
                                return
                            if c is None:
                                c = Connection(hosts[idx], ctx)
                            try:
                                r, _ = request(c, target, p, end, size, tag)
                                while p <= end:
                                    buf = r.read1(min(32768, end + 1 - p))
                                    if not buf:
                                        raise EOFError
                                    if limiter.wait(len(buf), stop):
                                        return
                                    if f.write(buf) != len(buf):
                                        raise DownloadError("写入失败，请检查磁盘空间")
                                    p += len(buf)
                                    with lock:
                                        total += len(buf)
                                        report(label, total, size)
                                break
                            except (OSError, EOFError, http.client.HTTPException):
                                c.close()
                                c = None
                                idx = (idx + 1) % len(hosts)
                                if retry == 4:
                                    raise DownloadError("网络或磁盘连续出错，已保留断点") from None
                                stop.wait(2 ** retry)
                        with lock:
                            done.add(i)
                            save()
            except Exception:
                stop.set()
                raise
            finally:
                if c:
                    c.close()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(worker, range(min(workers, pending.qsize()))))
        if len(done) != count:
            return False
        if dest.suffix.lower() == ".zip":
            report("正在校验 ZIP…", size, size)
            try:
                with zipfile.ZipFile(part) as archive:
                    if archive.testzip() is not None:
                        raise DownloadError("ZIP 校验失败，请另选文件名重新下载")
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
                raise DownloadError("ZIP 损坏、已加密或压缩格式不支持，保留临时文件") from None
        if dest.exists():
            raise DownloadError("目标文件已存在，保留临时文件")
        if os.name == "nt":
            part.rename(dest)
        else:
            os.link(part, dest)
            part.unlink()
        state.unlink()
        return True
    finally:
        (guard / "checkpoint").unlink(missing_ok=True)
        guard.rmdir()
