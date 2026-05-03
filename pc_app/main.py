import tkinter as tk
from tkinter import ttk
import serial
import threading
import time
import math
from datetime import datetime
from collections import deque

# =========================
# CONFIG
# =========================
PORT        = "COM3"
BAUD        = 9600
TEMP_MIN    = 0
TEMP_MAX    = 80
HISTORY_LEN = 60

FAN_PWM_MAX = 255

arduino      = None
connected    = False
temp_history = deque(maxlen=HISTORY_LEN)
fan_running  = False

# Mode: "AUTO", "MAN_ON", "MAN_OFF"
current_mode = "AUTO"

# =========================
# THEME
# =========================
BG          = "#16192a"
PANEL       = "#1e2235"
CARD        = "#242840"
BORDER      = "#2d3354"
BLUE        = "#4f8ef7"
BLUE_SOFT   = "#1e2f5a"
GREEN       = "#2ecc71"
GREEN_SOFT  = "#143326"
ORANGE      = "#f0923b"
ORANGE_SOFT = "#3d2010"
RED         = "#e84343"
RED_SOFT    = "#3d1010"
WHITE       = "#f0f4ff"
LIGHT       = "#c8d0e8"
DIM         = "#6b7599"
FAINT       = "#1e2340"

# Manual button active colours
MAN_ON_ACTIVE   = "#1a4a2e"   # deep green tint
MAN_OFF_ACTIVE  = "#3d1010"   # deep red tint
AUTO_ACTIVE     = "#1a2550"   # deep blue tint

FT     = "Segoe UI"
FT_NUM = "Segoe UI"

def fc(size, weight="normal"):
    return (FT, size, weight)

# =========================
# COLOR HELPERS
# =========================
def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

def blend(c1, c2, t):
    r1,g1,b1 = hex_to_rgb(c1)
    r2,g2,b2 = hex_to_rgb(c2)
    return "#{:02x}{:02x}{:02x}".format(
        int(r1+(r2-r1)*t), int(g1+(g2-g1)*t), int(b1+(b2-b1)*t))

def temp_color(val):
    try:    v = float(val)
    except: return BLUE
    if v < 30:   return BLUE
    elif v < 50: return blend(BLUE, ORANGE, (v-30)/20)
    else:        return blend(ORANGE, RED, min((v-50)/20, 1.0))

# =========================
# PARSE SERIAL FORMAT
# "Temp: 32.5C | Fan: ON  | Speed: 120 | Mode: MANUAL"
# =========================
def parse_serial_line(raw):
    try:
        parts = [p.strip() for p in raw.split("|")]
        temp  = parts[0].split(":")[1].strip().replace("C","")
        fan   = parts[1].split(":")[1].strip()
        speed = parts[2].split(":")[1].strip()
        fan_bit = "1" if fan.upper() == "ON" else "0"
        return temp, int(speed), fan_bit
    except:
        return None

# =========================
# SEND COMMAND TO ARDUINO
# =========================
def send_command(cmd):
    if connected and arduino:
        try:
            arduino.write(cmd.encode())
        except:
            log("Failed to send command", "err")

# =========================
# MANUAL CONTROL ACTIONS
# =========================
def set_manual_on():
    global current_mode
    current_mode = "MAN_ON"
    send_command("1")
    refresh_mode_buttons()
    log("Manual override → Fan ON", "warn")

def set_manual_off():
    global current_mode
    current_mode = "MAN_OFF"
    send_command("0")
    refresh_mode_buttons()
    log("Manual override → Fan OFF", "warn")

def set_auto():
    global current_mode
    current_mode = "AUTO"
    send_command("A")
    refresh_mode_buttons()
    log("Returned to AUTO mode", "ok")

def refresh_mode_buttons():
    """Update button appearance to reflect current mode."""
    # Reset all to inactive style
    btn_man_on.config(
        bg  = MAN_ON_ACTIVE  if current_mode == "MAN_ON"  else CARD,
        fg  = GREEN          if current_mode == "MAN_ON"  else DIM,
        relief="flat"
    )
    btn_man_off.config(
        bg  = MAN_OFF_ACTIVE if current_mode == "MAN_OFF" else CARD,
        fg  = RED            if current_mode == "MAN_OFF" else DIM,
        relief="flat"
    )
    btn_auto.config(
        bg  = AUTO_ACTIVE    if current_mode == "AUTO"    else CARD,
        fg  = BLUE           if current_mode == "AUTO"    else DIM,
        relief="flat"
    )
    # Update mode indicator label
    mode_map = {
        "AUTO":    ("AUTO",    BLUE),
        "MAN_ON":  ("MANUAL ▲", ORANGE),
        "MAN_OFF": ("MANUAL ▲", ORANGE),
    }
    txt, col = mode_map[current_mode]
    mode_lbl.config(text=txt, fg=col)

# =========================
# GAUGE
# =========================
def draw_gauge(canvas, value, color):
    canvas.delete("all")
    w  = canvas.winfo_width()  or 220
    h  = canvas.winfo_height() or 220
    cx, cy  = w//2, h//2 + 8
    r       = min(w,h)//2 - 18
    stroke  = 20
    start_a = 210
    sweep_a = 300

    canvas.create_arc(cx-r, cy-r, cx+r, cy+r,
                      start=start_a-sweep_a, extent=sweep_a,
                      style="arc", outline=FAINT, width=stroke)
    for i in range(0, 101, 10):
        ang = math.radians(start_a - i/100 * sweep_a)
        tl  = 7 if i % 50 == 0 else 4
        x1  = cx + (r+2)*math.cos(ang);  y1 = cy - (r+2)*math.sin(ang)
        x2  = cx + (r+2+tl)*math.cos(ang); y2 = cy - (r+2+tl)*math.sin(ang)
        canvas.create_line(x1,y1,x2,y2, fill=BORDER, width=1)

    try:    pct = max(0, min(float(value), TEMP_MAX)) / TEMP_MAX
    except: pct = 0
    if pct > 0:
        canvas.create_arc(cx-r, cy-r, cx+r, cy+r,
                          start=start_a - pct*sweep_a, extent=pct*sweep_a,
                          style="arc", outline=color, width=stroke)
    ri = r - stroke - 2
    canvas.create_oval(cx-ri, cy-ri, cx+ri, cy+ri, fill=CARD, outline="")

    try:    disp = f"{float(value):.1f}"
    except: disp = "--"
    canvas.create_text(cx, cy-8, text=disp, font=(FT_NUM,26,"bold"), fill=color)
    canvas.create_text(cx, cy+16, text="°C",  font=(FT,10), fill=DIM)
    canvas.create_text(cx-r-6, cy+20, text=str(TEMP_MIN), font=(FT,7), fill=DIM)
    canvas.create_text(cx+r+6, cy+20, text=str(TEMP_MAX), font=(FT,7), fill=DIM)

# =========================
# SPARKLINE
# =========================
def draw_sparkline(canvas):
    canvas.delete("all")
    w = canvas.winfo_width()  or 300
    h = canvas.winfo_height() or 70

    if len(temp_history) < 2:
        canvas.create_text(w//2, h//2, text="Waiting for data...",
                           font=(FT,9), fill=DIM)
        return

    vals = list(temp_history)
    mn   = max(0, min(vals)-5)
    mx   = max(vals)+5
    span = mx-mn if mx!=mn else 1

    def px(i): return int(i/(HISTORY_LEN-1)*w)
    def py(v): return int(h - (v-mn)/span*(h-10) - 5)

    pts = [(px(i), py(v)) for i,v in enumerate(vals)]
    poly = [0, h] + [c for p in pts for c in p] + [w, h]
    canvas.create_polygon(poly, fill=BLUE_SOFT, outline="")

    for i in range(len(pts)-1):
        canvas.create_line(pts[i][0], pts[i][1],
                           pts[i+1][0], pts[i+1][1],
                           fill=temp_color(vals[i]), width=2)
    lx, ly = pts[-1]
    canvas.create_oval(lx-4, ly-4, lx+4, ly+4,
                       fill=temp_color(vals[-1]), outline=CARD, width=2)

# =========================
# LOG
# =========================
log_count = 0

def log(message, level="info"):
    global log_count
    cfg = {
        "ok":   (GREEN,  GREEN_SOFT,  "●"),
        "warn": (ORANGE, ORANGE_SOFT, "▲"),
        "err":  (RED,    RED_SOFT,    "✕"),
        "info": (DIM,    FAINT,       "○"),
    }.get(level, (DIM, FAINT, "○"))
    fg, _, icon = cfg
    row_bg = CARD if log_count % 2 == 0 else PANEL

    row = tk.Frame(log_inner, bg=row_bg)
    row.pack(fill="x")
    tk.Label(row, text=icon, font=fc(9,"bold"),
             bg=row_bg, fg=fg, width=2).pack(side="left", padx=(8,0), pady=5)
    tk.Label(row, text=datetime.now().strftime("%H:%M:%S"),
             font=(FT,8), bg=row_bg, fg=DIM,
             width=8, anchor="w").pack(side="left", padx=(4,0))
    tk.Label(row, text=message, font=(FT,9),
             bg=row_bg, fg=fg, anchor="w").pack(side="left", padx=8)

    log_count += 1
    log_canvas_w.update_idletasks()
    log_canvas_w.configure(scrollregion=log_canvas_w.bbox("all"))
    log_canvas_w.yview_moveto(1.0)

def on_log_configure(event=None):
    log_canvas_w.configure(scrollregion=log_canvas_w.bbox("all"))
    log_canvas_w.itemconfig(log_win_id, width=log_canvas_w.winfo_width())

# =========================
# BLINK
# =========================
blink_state = False
def tick_blink():
    global blink_state
    blink_state = not blink_state
    if fan_running:
        status_dot.config(bg=GREEN if blink_state else GREEN_SOFT)
    root.after(700, tick_blink)

# =========================
# CONNECT
# =========================
def connect_arduino():
    global arduino, connected
    try:
        arduino = serial.Serial(PORT, BAUD, timeout=1)
        connected = True
        conn_badge.config(text="  CONNECTED  ", bg=GREEN_SOFT, fg=GREEN)
        log(f"Connected → {PORT} @ {BAUD} baud", "ok")
    except:
        arduino = None
        connected = False
        conn_badge.config(text="  NO DEVICE  ", bg=RED_SOFT, fg=RED)
        log("No serial device — idle mode", "warn")

# =========================
# READ THREAD
# =========================
def read_serial():
    while True:
        if connected and arduino and arduino.in_waiting:
            try:
                raw = arduino.readline().decode().strip()
                if "|" not in raw:
                    continue
                result = parse_serial_line(raw)
                if result:
                    temp, speed, state = result
                    root.after(0, update_ui, temp, speed, state)
            except:
                pass
        time.sleep(0.2)

# =========================
# UPDATE UI
# =========================
def update_ui(temp, speed_pwm, state):
    global fan_running
    col = temp_color(temp)

    draw_gauge(gauge_canvas, temp, col)

    try: temp_history.append(float(temp))
    except: pass
    draw_sparkline(spark_canvas)

    speed_pct = int(speed_pwm / FAN_PWM_MAX * 100)
    bar_col   = GREEN if speed_pct < 55 else ORANGE if speed_pct < 80 else RED
    style.configure("Speed.Horizontal.TProgressbar",
                    background=bar_col, lightcolor=bar_col, darkcolor=bar_col)
    speed_bar["value"] = speed_pct
    speed_pct_lbl.config(text=f"{speed_pct}%  (PWM {speed_pwm})", fg=bar_col)

    fan_running = (state == "1")
    if fan_running:
        fan_lbl.config(text="Running", fg=GREEN)
        status_dot.config(bg=GREEN)
    else:
        fan_lbl.config(text="Stopped", fg=RED)
        status_dot.config(bg=RED)

    try:    tv = float(temp)
    except: tv = 0
    lvl = "err" if tv >= 50 else "warn" if tv >= 35 else "ok"
    mode_tag = f"[{current_mode}]"
    log(f"{mode_tag}  Temp {tv:.1f}°C   PWM {speed_pwm}/255   Fan {'ON' if fan_running else 'OFF'}", lvl)

# =========================
# ROOT WINDOW
# =========================
root = tk.Tk()
root.title("Temperature Monitor")
root.geometry("980x660")
root.minsize(820, 580)
root.configure(bg=BG)

style = ttk.Style()
style.theme_use("clam")
style.configure("Speed.Horizontal.TProgressbar",
                troughcolor=FAINT, background=BLUE,
                bordercolor=FAINT, lightcolor=BLUE,
                darkcolor=BLUE, thickness=14)

# =========================
# HEADER
# =========================
header = tk.Frame(root, bg=PANEL, height=54)
header.pack(fill="x")
header.pack_propagate(False)

hdr_left = tk.Frame(header, bg=PANEL)
hdr_left.pack(side="left", padx=20, pady=12)
tk.Label(hdr_left, text="Temperature Monitor",
         font=(FT,14,"bold"), bg=PANEL, fg=WHITE).pack(side="left")
tk.Label(hdr_left, text="  Smart Fan Control System",
         font=(FT,9), bg=PANEL, fg=DIM).pack(side="left", pady=2)

hdr_right = tk.Frame(header, bg=PANEL)
hdr_right.pack(side="right", padx=20)
tk.Label(hdr_right, text=datetime.now().strftime("%d %b %Y"),
         font=(FT,9), bg=PANEL, fg=DIM).pack(side="right", padx=12)
conn_badge = tk.Label(hdr_right, text="  CONNECTING...  ",
                      font=(FT,8,"bold"), bg=FAINT, fg=DIM, padx=6, pady=3)
conn_badge.pack(side="right")

tk.Frame(root, bg=BORDER, height=1).pack(fill="x")

# =========================
# BODY
# =========================
body = tk.Frame(root, bg=BG)
body.pack(fill="both", expand=True, padx=16, pady=14)

col_left  = tk.Frame(body, bg=BG, width=240)
col_left.pack(side="left", fill="y")
col_left.pack_propagate(False)

col_mid   = tk.Frame(body, bg=BG)
col_mid.pack(side="left", fill="both", expand=True, padx=14)

col_right = tk.Frame(body, bg=PANEL, width=296)
col_right.pack(side="right", fill="both")
col_right.pack_propagate(False)

# =========================
# LEFT – GAUGE
# =========================
gauge_card = tk.Frame(col_left, bg=CARD)
gauge_card.pack(fill="x", pady=(0,10))
tk.Label(gauge_card, text="TEMPERATURE",
         font=(FT,8,"bold"), bg=CARD, fg=DIM).pack(pady=(12,0), padx=14, anchor="w")
gauge_canvas = tk.Canvas(gauge_card, width=230, height=210,
                          bg=CARD, highlightthickness=0)
gauge_canvas.pack(pady=(4,10), padx=6)
draw_gauge(gauge_canvas, "--", BLUE)

# LEFT – FAN STATUS
fan_card = tk.Frame(col_left, bg=CARD)
fan_card.pack(fill="x", pady=(0,10))
tk.Label(fan_card, text="FAN STATUS",
         font=(FT,8,"bold"), bg=CARD, fg=DIM).pack(pady=(12,0), padx=14, anchor="w")
fan_row = tk.Frame(fan_card, bg=CARD)
fan_row.pack(fill="x", padx=14, pady=(6,14))
status_dot = tk.Label(fan_row, text="  ", bg=DIM, width=2)
status_dot.pack(side="left")
fan_lbl = tk.Label(fan_row, text="Waiting...",
                   font=(FT,14,"bold"), bg=CARD, fg=DIM)
fan_lbl.pack(side="left", padx=10)

# LEFT – SYSTEM INFO
info_card = tk.Frame(col_left, bg=CARD)
info_card.pack(fill="x")
tk.Label(info_card, text="SYSTEM INFO",
         font=(FT,8,"bold"), bg=CARD, fg=DIM).pack(pady=(12,4), padx=14, anchor="w")

def info_row(parent, key, val):
    r = tk.Frame(parent, bg=CARD)
    r.pack(fill="x", padx=14, pady=3)
    tk.Label(r, text=key, font=(FT,9), bg=CARD, fg=DIM,
             width=11, anchor="w").pack(side="left")
    tk.Label(r, text=val, font=(FT,9,"bold"), bg=CARD, fg=LIGHT).pack(side="left")

info_row(info_card, "Port",       PORT)
info_row(info_card, "Baud Rate",  str(BAUD))
info_row(info_card, "Poll Rate",  "500 ms")
info_row(info_card, "Decision",   "every 5 s")
info_row(info_card, "Fan Thresh", "30 °C")
info_row(info_card, "PWM Range",  "80 – 255")
tk.Frame(info_card, bg=BG, height=10).pack()

# =========================
# CENTER – MANUAL CONTROL PANEL  ← NEW
# =========================
ctrl_card = tk.Frame(col_mid, bg=CARD)
ctrl_card.pack(fill="x", pady=(0,10))

ctrl_hdr = tk.Frame(ctrl_card, bg=CARD)
ctrl_hdr.pack(fill="x", padx=16, pady=(12,0))
tk.Label(ctrl_hdr, text="FAN CONTROL",
         font=(FT,8,"bold"), bg=CARD, fg=DIM).pack(side="left")

# Mode badge — shows current mode
mode_lbl = tk.Label(ctrl_hdr, text="AUTO", font=(FT,8,"bold"),
                    bg=CARD, fg=BLUE)
mode_lbl.pack(side="right")

btn_row = tk.Frame(ctrl_card, bg=CARD)
btn_row.pack(fill="x", padx=16, pady=(8,14))

BTN_PAD   = dict(padx=6, pady=8, ipadx=10, ipady=6)
BTN_FONT  = (FT, 10, "bold")

# ── Fan ON button
btn_man_on = tk.Button(
    btn_row,
    text       = "⏻  FAN ON",
    font       = BTN_FONT,
    bg         = CARD,
    fg         = DIM,
    activebackground = MAN_ON_ACTIVE,
    activeforeground = GREEN,
    relief     = "flat",
    cursor     = "hand2",
    command    = set_manual_on,
    bd         = 0,
    highlightthickness = 1,
    highlightbackground = BORDER,
    highlightcolor      = GREEN,
)
btn_man_on.pack(side="left", fill="x", expand=True, **BTN_PAD)

# ── Fan OFF button
btn_man_off = tk.Button(
    btn_row,
    text       = "⏼  FAN OFF",
    font       = BTN_FONT,
    bg         = CARD,
    fg         = DIM,
    activebackground = MAN_OFF_ACTIVE,
    activeforeground = RED,
    relief     = "flat",
    cursor     = "hand2",
    command    = set_manual_off,
    bd         = 0,
    highlightthickness = 1,
    highlightbackground = BORDER,
    highlightcolor      = RED,
)
btn_man_off.pack(side="left", fill="x", expand=True, **BTN_PAD)

# ── AUTO button
btn_auto = tk.Button(
    btn_row,
    text       = "⟳  AUTO",
    font       = BTN_FONT,
    bg         = AUTO_ACTIVE,        # starts active since AUTO is default
    fg         = BLUE,
    activebackground = AUTO_ACTIVE,
    activeforeground = BLUE,
    relief     = "flat",
    cursor     = "hand2",
    command    = set_auto,
    bd         = 0,
    highlightthickness = 1,
    highlightbackground = BORDER,
    highlightcolor      = BLUE,
)
btn_auto.pack(side="left", fill="x", expand=True, **BTN_PAD)

# Hint text
tk.Label(ctrl_card,
         text="Manual override disables temperature-based control. Press AUTO to resume.",
         font=(FT,7), bg=CARD, fg=DIM).pack(padx=16, pady=(0,8), anchor="w")

# =========================
# CENTER – SPEED
# =========================
spd_card = tk.Frame(col_mid, bg=CARD)
spd_card.pack(fill="x", pady=(0,10))
tk.Label(spd_card, text="FAN SPEED",
         font=(FT,8,"bold"), bg=CARD, fg=DIM).pack(pady=(12,0), padx=16, anchor="w")

spd_inner = tk.Frame(spd_card, bg=CARD)
spd_inner.pack(fill="x", padx=16, pady=(4,14))

spd_row = tk.Frame(spd_inner, bg=CARD)
spd_row.pack(fill="x", pady=(0,6))
tk.Label(spd_row, text="Output Level", font=(FT,10),
         bg=CARD, fg=LIGHT).pack(side="left")
speed_pct_lbl = tk.Label(spd_row, text="0%  (PWM 0)",
                          font=(FT,12,"bold"), bg=CARD, fg=BLUE)
speed_pct_lbl.pack(side="right")

speed_bar = ttk.Progressbar(spd_inner, orient="horizontal",
                             mode="determinate",
                             style="Speed.Horizontal.TProgressbar")
speed_bar.pack(fill="x", pady=(0,4))

tick_row = tk.Frame(spd_inner, bg=CARD)
tick_row.pack(fill="x")
for t in ["0%", "25%", "50%", "75%", "100%"]:
    tk.Label(tick_row, text=t, font=(FT,7), bg=CARD, fg=DIM).pack(side="left", expand=True)

# =========================
# CENTER – SPARKLINE
# =========================
spark_card = tk.Frame(col_mid, bg=CARD)
spark_card.pack(fill="x", pady=(0,10))

spark_hdr = tk.Frame(spark_card, bg=CARD)
spark_hdr.pack(fill="x", padx=16, pady=(12,0))
tk.Label(spark_hdr, text="TEMPERATURE TREND",
         font=(FT,8,"bold"), bg=CARD, fg=DIM).pack(side="left")
tk.Label(spark_hdr, text="Last 60 readings",
         font=(FT,8), bg=CARD, fg=DIM).pack(side="right")

spark_canvas = tk.Canvas(spark_card, height=80, bg=CARD, highlightthickness=0)
spark_canvas.pack(fill="x", padx=8, pady=(6,12))
draw_sparkline(spark_canvas)

# =========================
# CENTER – STATS
# =========================
stats_row = tk.Frame(col_mid, bg=BG)
stats_row.pack(fill="x")

def stat_card(parent, label, value, color):
    f = tk.Frame(parent, bg=CARD, padx=16, pady=12)
    f.pack(side="left", fill="both", expand=True, padx=(0,8))
    tk.Label(f, text=label.upper(), font=(FT,8,"bold"), bg=CARD, fg=DIM).pack(anchor="w")
    tk.Label(f, text=value, font=(FT,15,"bold"), bg=CARD, fg=color).pack(anchor="w", pady=(3,0))

stat_card(stats_row, "Fan On At",   "≥ 30 °C",   GREEN)
stat_card(stats_row, "Fan Off At",  "< 30 °C",   BLUE)
stat_card(stats_row, "Max PWM",     "255",        RED)

# =========================
# RIGHT – LOG PANEL
# =========================
log_hdr = tk.Frame(col_right, bg=PANEL)
log_hdr.pack(fill="x", padx=14, pady=(12,0))
tk.Label(log_hdr, text="Event Log",
         font=(FT,11,"bold"), bg=PANEL, fg=WHITE).pack(side="left")
tk.Label(log_hdr, text="● LIVE",
         font=(FT,8,"bold"), bg=PANEL, fg=RED).pack(side="right")

tk.Frame(col_right, bg=BORDER, height=1).pack(fill="x", pady=(6,0))

log_canvas_w = tk.Canvas(col_right, bg=PANEL, highlightthickness=0)
log_sb = tk.Scrollbar(col_right, orient="vertical",
                       command=log_canvas_w.yview,
                       bg=PANEL, troughcolor=PANEL,
                       activebackground=BORDER,
                       highlightthickness=0, bd=0, width=6)
log_canvas_w.configure(yscrollcommand=log_sb.set)
log_sb.pack(side="right", fill="y", pady=4, padx=(0,4))
log_canvas_w.pack(side="left", fill="both", expand=True)

log_inner  = tk.Frame(log_canvas_w, bg=PANEL)
log_win_id = log_canvas_w.create_window((0,0), window=log_inner, anchor="nw")
log_inner.bind("<Configure>",  on_log_configure)
log_canvas_w.bind("<Configure>", on_log_configure)

# =========================
# STATUS BAR
# =========================
tk.Frame(root, bg=BORDER, height=1).pack(fill="x")
sbar = tk.Frame(root, bg=PANEL, height=26)
sbar.pack(fill="x")
sbar.pack_propagate(False)
tk.Label(sbar, text=f"Started  {datetime.now().strftime('%H:%M:%S')}",
         font=(FT,8), bg=PANEL, fg=DIM).pack(side="left", padx=16)
tk.Label(sbar, text="Smart Temperature Monitoring System  v2.1",
         font=(FT,8), bg=PANEL, fg=DIM).pack(side="right", padx=16)

# =========================
# START
# =========================
root.after(100, connect_arduino)
root.after(200, tick_blink)
root.after(250, refresh_mode_buttons)   # paint initial button states
threading.Thread(target=read_serial, daemon=True).start()
root.after(300, lambda: log("System started successfully", "ok"))
root.after(400, lambda: log("Waiting for sensor data...", "info"))

root.mainloop()