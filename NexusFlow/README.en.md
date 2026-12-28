# NexusFlow

Experimental Windows GUI for authorized Nexus Mods downloads. The interface is in Simplified Chinese. [中文说明](README.md)

Run `python NexusFlow.pyw` with Python 3.11+ and Tk, or build a Windows executable with `build.cmd`. The application uses only the standard library at runtime.

1. Obtain a valid temporary HTTPS file link from your own official download. Paste it into **文件直链**. Only signed links on `files.nexus-cdn.com` are accepted. Mod pages and nxm links are unsupported.
2. Select an existing folder with **浏览**. File names are detected automatically. Existing names receive numeric suffixes. Keep **备用 IP** empty to use system DNS.
3. Press Enter or click **加入队列**. Paste each additional link separately. The queue runs sequentially, using the settings in effect when each link was added. Start with 8 connections and follow service limits.
4. Use **暂停队列** to pause and **继续队列** to resume. Errors pause the queue. Re-add an expired link with a fresh signature for the same path and directory. Only preferences are saved, so after closing the app, re-add outstanding links. Keep partial files and progress JSON. Incomplete 4 MiB blocks will be downloaded again.

The client validates TLS against the original hostname, checks range responses and verifies ZIP entry CRCs. Other formats receive transport checks only. A sample hash cannot establish whole-file integrity. Verify publisher checksums where available. Direct sockets can still be routed through system VPNs.

Never publish temporary links, cookies, clipboard contents or personal information. This project is independent of Nexus Mods.

Run offline tests with `python -m unittest discover -s tests -v`. See [implementation notes and prototype measurements](HOW-IT-WORKS.md) for the limitations of the performance comparison.
