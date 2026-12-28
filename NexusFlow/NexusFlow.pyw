import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from transfer import download, DownloadError

root = tk.Tk()
root.title("NexusFlow  ·  0.1.0")
root.resizable(False, False)
box = ttk.Frame(root, padding=22)
box.grid()
ttk.Label(box, text="NexusFlow", font=("Segoe UI", 18, "bold")).grid(row=0, column=0, sticky="w")
ttk.Label(box, text="Nexus Mods   /   HTTPS 直连下载").grid(row=0, column=1, sticky="e")
entries = []
for idx, text in enumerate(("文件直链", "保存到", "备用节点", "并发连接", "总限速 KB/s"), 1):
    ttk.Label(box, text=text).grid(row=idx, column=0, sticky="w", pady=7)
    e = ttk.Entry(box, width=48, show="*" if idx == 1 else "")
    e.grid(row=idx, column=1, sticky="ew", padx=6)
    entries.append(e)
link, dest, extra, workers, speed = entries
workers.insert(0, "8")
speed.insert(0, "1450")


def browse():
    name = filedialog.asksaveasfilename(title="选择保存文件名（续传时选原文件名）",
                                       initialfile="mod.zip", confirmoverwrite=False)
    if name:
        dest.delete(0, "end")
        dest.insert(0, name)


choose = ttk.Button(box, text="浏览…", command=browse)
choose.grid(row=2, column=2)
ttk.Label(box, text="备用节点可留空。仅填写官方域名解析出的公网 IP，多个用逗号分隔。").grid(
    row=6, columnspan=3, sticky="w", pady=6)
ttk.Label(box, text="并发 1–136，建议从 8 开始。续传请选原目标文件名，勿选 .part 文件。").grid(
    row=7, columnspan=3, sticky="w")
bar = ttk.Progressbar(box, length=545)
bar.grid(row=8, columnspan=3, sticky="ew", pady=14)
label = ttk.Label(box, text="请粘贴 files.nexus-cdn.com 的临时直链")
label.grid(row=9, columnspan=3, sticky="w")
status = ["", 0, 0]
stop = threading.Event()
task = None
samples = []


def report(text, n, total):
    global status
    status = (text, n, total)


def run(args):
    try:
        ok = download(*args, stop, report, rate=args_rate)
        report("下载完成" if ok else "已暂停，重新开始将从完整分块续传", *status[1:])
    except DownloadError as exc:
        report(str(exc), *status[1:])
    except Exception:
        report("任务失败，请检查网络、路径、磁盘空间和断点文件", *status[1:])


def click():
    global task, args_rate
    if task:
        stop.set()
        action.config(state="disabled", text="正在停止…")
        return
    try:
        args_rate = int(speed.get()) * 1000
        args = (link.get(), dest.get(), int(workers.get()), extra.get())
        if not dest.get().strip() or Path(dest.get()).is_dir() or dest.get().endswith(".part"):
            raise ValueError
    except ValueError:
        messagebox.showwarning("检查输入", "请选择有效的目标文件名，并填写整数连接数和限速。")
        return
    stop.clear()
    samples.clear()
    report("正在启动…", 0, 0)
    for w in entries + [choose]:
        w.config(state="disabled")
    action.config(text="暂停")
    task = threading.Thread(target=run, args=(args,), daemon=False)
    task.start()


def tick():
    global task
    root.after(300, tick)
    if not task:
        return
    text, n, total = status
    bar["value"] = n * 100 / total if total else 0
    if not task.is_alive():
        task.join()
        task = None
        for w in entries + [choose]:
            w.config(state="normal")
        action.config(text="开始 / 续传", state="normal")
        label.config(text=status[0])
        return
    if total and text.startswith("下载中"):
        now = time.monotonic()
        samples.append((now, n))
        if len(samples) > 40:
            samples.pop(0)
        v = (n - samples[0][1]) / max(.001, now - samples[0][0])
        text += f"   {100*n/total:.2f}%   {n/1048576:.1f} MiB   {v/1e6:.2f} MB/s"
        if v > 0:
            text += f"   剩余约 {int((total-n)/v/60)+1} 分钟"
    label.config(text=text)


def close():
    if task:
        messagebox.showinfo("任务运行中", "请先暂停并等待保存，或等待校验结束。")
    else:
        root.destroy()


action = ttk.Button(box, text="开始 / 续传", command=click)
action.grid(row=10, columnspan=3, sticky="ew", pady=(16, 0))
root.protocol("WM_DELETE_WINDOW", close)
tick()
if "--self-test" in sys.argv:
    root.update()
    root.destroy()
else:
    root.mainloop()
