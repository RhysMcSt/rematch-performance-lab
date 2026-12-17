"""
Double-click launcher for Sovereign Match Analyser (Windows).

The .pyw ending makes Windows run this without a black command window. If
something goes wrong (for example the libraries were never installed) there is
no window to show the error, so it is written to analyser_error.log and shown in
a message box instead.
"""

import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

# Without a console, sys.stdout / sys.stderr are None and some libraries choke.
for name in ("stdout", "stderr"):
    if getattr(sys, name) is None:
        setattr(sys, name, open(os.devnull, "w"))

try:
    import app
    app.main()
except Exception:
    details = traceback.format_exc()
    try:
        with open(os.path.join(HERE, "analyser_error.log"), "w", encoding="utf-8") as f:
            f.write(details)
    except OSError:
        pass
    import tkinter
    from tkinter import messagebox

    root = tkinter.Tk()
    root.withdraw()
    hint = ""
    if "No module named" in details:
        hint = ("\n\nA library is missing. Open a command window in this folder and run:\n"
                "py -m pip install -r requirements.txt\n")
    messagebox.showerror("Sovereign Match Analyser could not start",
                         "Sorry, something went wrong." + hint +
                         "\nDetails (also saved in analyser_error.log):\n\n" + details[-1200:])
