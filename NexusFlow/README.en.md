# NexusFlow

Experimental Windows GUI for authorized Nexus Mods downloads. The interface is in Simplified Chinese. [中文说明](README.md)

Run `python NexusFlow.pyw` with Python 3.11+ and Tk, or build a Windows executable with `build.cmd`. The application uses only the standard library at runtime.

1. Obtain a valid temporary HTTPS file link from your own official download. Paste it into **文件直链**. Only signed links on `files.nexus-cdn.com` are accepted. Mod pages and nxm links are unsupported.
2. Use **浏览** to select a new destination with the correct extension. Keep **备用节点** empty for system DNS, or provide comma-separated public IPs resolved for the same official hostname.
3. Start with 8 connections (**并发连接**). Set the aggregate limit (**总限速 KB/s**) according to your account and site rules. Click **开始 / 续传**. Reduce concurrency if performance stalls. Respect rate limits and stop if the service asks you to wait.
4. Click **暂停** and wait before closing. To resume, supply a fresh link to the same file and the same final destination. Keep both the partial file and progress JSON. Incomplete 4 MiB blocks are downloaded again.

The client validates TLS against the original hostname, checks range responses and verifies ZIP entry CRCs. Other formats receive transport checks only. A sample hash cannot establish whole-file integrity. Verify publisher checksums where available. Direct sockets can still be routed through system VPNs.

Never publish temporary links, cookies, clipboard contents or personal information. This project is independent of Nexus Mods.

Run offline tests with `python -m unittest discover -s tests -v`. See [implementation notes and prototype measurements](HOW-IT-WORKS.md) for the limitations of the performance comparison.
