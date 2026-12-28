"""NexusFlow desktop queue. Signed links live in memory only."""
import json
import os
from pathlib import Path
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from transfer import download, validate, DownloadError

root = tk.Tk()
root.title("NexusFlow  ·  0.2.0")
root.resizable(False, False)
box = ttk.Frame(root, padding=20)
box.grid()
prefs = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "NexusFlow" / "settings.json"
try:
    config = json.loads(prefs.read_text("utf8"))
    if not isinstance(config, dict):
        config = {}
except (OSError, ValueError):
    config = {}
home = Path.home() / "Downloads"
folder = tk.StringVar(value=config.get("folder", str(home if home.is_dir() else Path.home())))
workers = tk.StringVar(value=config.get("workers", 8))
speed = tk.StringVar(value=config.get("speed", 1450))
extra = tk.StringVar(value=config.get("nodes", ""))
ttk.Label(box, text="NexusFlow", font=("Segoe UI", 19, "bold")).grid(row=0, column=0, sticky="w")
ttk.Label(box, text="Nexus Mods    /    直连下载队列").grid(row=0, column=1, sticky="e")
ttk.Label(box, text="文件直链").grid(row=1, column=0, sticky="w", pady=10)
link = ttk.Entry(box, width=48, show="*")
link.grid(row=1, column=1, sticky="ew", padx=6)
ttk.Label(box, text="保存目录").grid(row=2, column=0, sticky="w")
ttk.Entry(box, textvariable=folder).grid(row=2, column=1, sticky="ew", padx=6)


def browse():
    name = filedialog.askdirectory(title="选择模组保存目录", mustexist=True)
    if name:
        folder.set(name)


ttk.Button(box, text="浏览…", command=browse).grid(row=2, column=2)
settings = ttk.Frame(box)
settings.grid(row=3, columnspan=3, sticky="ew", pady=10)
for title, var, width in [("连接数", workers, 5), ("限速 KB/s", speed, 6), ("备用 IP（可选）", extra, 22)]:
    ttk.Label(settings, text=title).pack(side="left")
    ttk.Entry(settings, width=width, textvariable=var).pack(side="left", padx=(5, 12))
ttk.Label(box, text="粘贴一条 files.nexus-cdn.com 直链后按回车。自动命名，按加入顺序逐个下载。").grid(
    row=4, columnspan=3, sticky="w", pady=(0, 8))
table = ttk.Treeview(box, columns=("name", "progress", "state"), show="headings", height=7)
for col, caption, width in (("name", "文件名", 310), ("progress", "进度", 90), ("state", "状态", 140)):
    table.heading(col, text=caption)
    table.column(col, width=width, anchor="w")
table.grid(row=5, columnspan=3, sticky="ew")
scroll = ttk.Scrollbar(box, orient="vertical", command=table.yview)
scroll.grid(row=5, column=2, sticky="nse")
table.configure(yscrollcommand=scroll.set)
bar = ttk.Progressbar(box)
bar.grid(row=6, columnspan=3, sticky="ew", pady=12)
notice = tk.StringVar(value="建议从 8 路开始。设置会在添加任务时保存，下载直链不会写入配置。")
ttk.Label(box, textvariable=notice, wraplength=550).grid(row=7, columnspan=3, sticky="w")
controls = ttk.Frame(box)
controls.grid(row=8, columnspan=3, sticky="ew", pady=(14, 0))
jobs = {}
active = None
paused = False
serial = 0


def add(event=None):
    global serial
    try:
        url = link.get().strip()
        path, _ = validate(url)
        dest = Path(folder.get().strip()).expanduser()
        n, limit = int(workers.get()), int(speed.get())
        if not folder.get().strip() or not dest.is_dir() or not 1 <= n <= 136 or not 100 <= limit <= 1500:
            raise ValueError
    except DownloadError as exc:
        messagebox.showwarning("链接无效", str(exc))
        return
    except (ValueError, OSError):
        messagebox.showwarning("检查设置", "请选择已有目录，连接数 1–136，限速 100–1500 KB/s。")
        return
    options = dict(folder=str(dest.absolute()), workers=n, speed=limit, nodes=extra.get().strip())
    for key, job in jobs.items():
        if job["path"] == path and job["folder"] == options["folder"] and job["state"] != "完成":
            if key == active:
                messagebox.showinfo("正在下载", "请先暂停队列并等当前任务停止，再更新链接。")
                return
            break
    else:
        serial += 1
        key = table.insert("", "end", values=(f"任务 {serial} · 等待识别", "—", "等待中"))
    jobs[key] = dict(options, path=path, url=url, state="等待中", name=table.set(key, "name"))
    table.set(key, "state", "等待中")
    table.see(key)
    link.delete(0, "end")
    try:
        prefs.parent.mkdir(exist_ok=True, parents=True)
        prefs.write_text(json.dumps(options, ensure_ascii=False), "utf8")
    except OSError:
        notice.set("无法保存偏好设置，本次任务仍可使用。")
    if paused:
        notice.set("已加入队列，点击「继续队列」开始。")
    link.focus_set()


def run(job):
    def report(text, n, total):
        job["progress"] = text, n, total

    try:
        ok = download(job["url"], job["folder"], job["workers"], job["nodes"],
                      job["stop"], report, rate=job["speed"] * 1000,
                      on_path=lambda p: job.update(name=p.name))
        job["result"] = "完成" if ok else "已暂停"
    except DownloadError as exc:
        job.update(result="待重试", error=str(exc))
    except Exception:
        job.update(result="待重试", error="请检查网络、文件路径、磁盘空间或断点文件。")


def toggle():
    global paused
    paused = not paused
    if paused and active:
        jobs[active]["stop"].set()
        pause.config(text="正在停止…", state="disabled")
    else:
        pause.config(text="继续队列" if paused else "暂停队列")
        notice.set("队列已暂停" if paused else "队列已就绪")


def remove():
    for key in table.selection():
        if key != active:
            del jobs[key]
            table.delete(key)


def tick():
    global active, paused
    root.after(250, tick)
    if not active:
        if paused:
            return
        active = next((k for k, j in jobs.items() if j["state"] in ("等待中", "已暂停", "待重试")), None)
        if not active:
            return
        job = jobs[active]
        job.update(stop=threading.Event(), progress=("准备中", 0, 0), samples=[], state="运行中")
        job["thread"] = threading.Thread(target=run, args=(job,))
        job["thread"].start()
        table.see(active)
    job = jobs[active]
    alive = job["thread"].is_alive()
    text, n, size = job["progress"]
    bar["value"] = 100 * n / size if size else 0
    table.set(active, "name", job["name"])
    table.set(active, "progress", f"{100*n/size:.2f}%" if size else "—")
    table.set(active, "state", text)
    if not alive:
        job["thread"].join()
        state = job["state"] = job["result"]
        table.set(active, "state", state)
        if state == "完成":
            job.pop("url")
            notice.set("已保存 · " + job["name"])
        else:
            paused = True
            notice.set(job.get("error", "已暂停，续传时会重新下载未完成的分块。"))
        active = None
        pause.config(text="继续队列" if paused else "暂停队列", state="normal")
        return
    if size and text.startswith("下载中"):
        samples = job["samples"]
        now = time.monotonic()
        samples.append((now, n))
        del samples[:-48]
        v = (n - samples[0][1]) / max(.001, now - samples[0][0])
        text = f"{n/1048576:,.1f} / {size/1048576:,.1f} MiB     {v/1e6:.2f} MB/s"
        if v:
            text += f"     预计还需 {int((size-n)/v/60)+1} 分钟"
    notice.set(text)


def close():
    if active:
        messagebox.showinfo("任务运行中", "请先暂停队列并等待保存，或等待校验结束。")
    elif not any(j["state"] != "完成" for j in jobs.values()) or messagebox.askyesno(
            "退出", "完整分块会保留，未完成任务的直链需要重新粘贴。确定退出？"):
        root.destroy()


def open_folder():
    keys = table.selection()
    dest = jobs[keys[0]]["folder"] if keys else folder.get()
    if os.name == "nt" and Path(dest).is_dir():
        os.startfile(str(Path(dest).absolute()))


ttk.Button(box, text="加入队列", command=add).grid(row=1, column=2)
pause = ttk.Button(controls, text="暂停队列", command=toggle)
pause.pack(side="left")
ttk.Button(controls, text="移除选中记录", command=remove).pack(side="left", padx=8)
ttk.Button(controls, text="打开目录", command=open_folder).pack(side="right")
link.bind("<Return>", add)
link.focus_set()
root.protocol("WM_DELETE_WINDOW", close)
if "--self-test" in sys.argv:
    root.update()
    root.destroy()
else:
    tick()
    root.mainloop()
