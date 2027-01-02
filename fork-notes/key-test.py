"""A small window of its own, not a browser, that counts the keys it gets.

For `press ctrl+1` (a game's control group): in a browser Ctrl+digit changes the tab, so that
line cannot be tried on a page. Start this window, leave it in front, then:

    freefall play --profile fork-notes/key-test.toml --seconds 15 --live

The counts are in the window and in its title, `Key Test C.. P.. O..`:
C  a "1" that came while Ctrl was held (what `press ctrl+1` should give, once per action)
P  a "1" without Ctrl
O  any other key but Ctrl itself

Needs only Python with tkinter (python.org builds have it). Close the window to end.
"""

import sys
import tkinter as tk

CONTROL = 0x0004  # Tk's state bit for Ctrl, on every platform
counts = {"C": 0, "P": 0, "O": 0}


def show() -> None:
    line = f"C{counts['C']} P{counts['P']} O{counts['O']}"
    root.title(f"Key Test {line}")
    tally.config(text=line)


def key(event: tk.Event) -> None:
    if event.keysym in ("Control_L", "Control_R"):
        return
    one = event.keysym == "1" or (sys.platform == "win32" and event.keycode == 49)
    if one and event.state & CONTROL:
        counts["C"] += 1
    elif one:
        counts["P"] += 1
    else:
        counts["O"] += 1
    show()


root = tk.Tk()
root.geometry("900x560+200+150")
root.configure(bg="#1f4a2c")
tk.Label(root, text="PRESS GROUP", font=("Arial", 64, "bold"), fg="#ffffff", bg="#1f4a2c").pack(pady=(90, 10))
tk.Label(
    root, text="Choose the action group on every turn.", font=("Arial", 22), fg="#ffffff", bg="#1f4a2c"
).pack()
tally = tk.Label(root, font=("Arial", 40, "bold"), fg="#ffe14d", bg="#1f4a2c")
tally.pack(pady=50)
root.bind("<KeyPress>", key)
show()
root.lift()
root.attributes("-topmost", True)
root.after(300, root.focus_force)
root.mainloop()
