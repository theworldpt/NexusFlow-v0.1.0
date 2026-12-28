import os,sys,runpy,tempfile,unittest,time,json
from pathlib import Path
from unittest.mock import patch
from test_transfer import Fake
import transfer as t
import tkinter as tk


class QueueTests(unittest.TestCase):
    def test_two_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.enterContext(patch.dict(os.environ, LOCALAPPDATA=tmp))
            self.enterContext(patch.object(t,"nodes",lambda _: ["node"]))
            self.enterContext(patch.object(t,"Connection",Fake))
            self.enterContext(patch.object(sys, "argv", ["NexusFlow.pyw"]))
            with patch.object(tk.Tk,"mainloop",lambda self:None):
                ui=runpy.run_path(str(Path(__file__).resolve().parents[1]/"NexusFlow.pyw"))
            root=ui["root"]
            root.withdraw()
            try:
                ui["folder"].set(tmp)
                for name in ["first.7z","second.rar"]:
                    ui["link"].insert(0,"https://files.nexus-cdn.com/"+name+"?test=private")
                    ui["add"]()
                deadline=time.monotonic()+10
                while time.monotonic()<deadline:
                    root.update()
                    if all(j["state"]=="完成" for j in ui["jobs"].values()):
                        break
                    time.sleep(.03)
                self.assertEqual(len(ui["jobs"]),2)
                self.assertTrue(all(j["state"]=="完成" for j in ui["jobs"].values()))
                self.assertEqual((Path(tmp)/"first.7z").read_bytes(),Fake.data)
                self.assertEqual((Path(tmp)/"second.rar").read_bytes(),Fake.data)
                self.assertNotIn("private",ui["prefs"].read_text("utf8"))
            finally:
                root.destroy()
