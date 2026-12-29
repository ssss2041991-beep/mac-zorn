#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ============================================================
#  ماك زرن - مغير عنوان MAC لـ Zorin OS 18 / لينكس وويندوز
#  واجهة رسومية مطابقة لتطبيق الويندوز
#  يقبل أي عنوان MAC بدون تصفية
# ============================================================
import io
import os
import random
import re
import socket
import subprocess
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

try:
    import tkinter as tk
    from tkinter import ttk, messagebox
except ImportError:
    print("=" * 50)
    print("خطأ: الواجهة الرسومية (tkinter) غير مثبتة.")
    print("قم بتثبيتها بهذا الأمر ثم أعد المحاولة:")
    print("    sudo apt install python3-tk")
    print("=" * 50)
    input("اضغط Enter للخروج...")
    sys.exit(1)

import time
import csv as _csv

if os.name == "nt":
    import winreg
    def _ar(s):
        return s

# ---------- إصلاح اللغة العربية في لينكس ----------
if os.name != "nt":
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        def _ar(s):
            if not isinstance(s, str) or not any("\u0600" <= c <= "\u06FF" for c in s):
                return s
            return "\n".join(get_display(arabic_reshaper.reshape(line)) for line in s.split("\n"))
    except ImportError:
        def _ar(s): return s

    _orig_widget_init = tk.Widget.__init__
    def _patched_widget_init(self, master, widgetName, cnf={}, kw={}, extra=()):
        if "text" in kw:
            kw["text"] = _ar(kw["text"])
        if isinstance(cnf, dict) and "text" in cnf:
            cnf["text"] = _ar(cnf["text"])
        _orig_widget_init(self, master, widgetName, cnf, kw, extra)
    tk.Widget.__init__ = _patched_widget_init

    _orig_configure = tk.Misc.configure
    def _patched_configure(self, cnf=None, **kw):
        if "text" in kw:
            kw["text"] = _ar(kw["text"])
        if isinstance(cnf, dict) and "text" in cnf:
            cnf["text"] = _ar(cnf["text"])
        return _orig_configure(self, cnf, **kw)
    tk.Misc.configure = _patched_configure
    tk.Misc.config = _patched_configure

    _orig_wm_title = tk.Wm.wm_title
    def _patched_title(self, string=None):
        if string is not None:
            string = _ar(string)
        return _orig_wm_title(self, string)
    tk.Wm.wm_title = _patched_title
    tk.Wm.title = _patched_title

    _orig_heading = ttk.Treeview.heading
    def _patched_heading(self, column, option=None, **kw):
        if "text" in kw:
            kw["text"] = _ar(kw["text"])
        return _orig_heading(self, column, option, **kw)
    ttk.Treeview.heading = _patched_heading

    _orig_insert = tk.Text.insert
    def _patched_text_insert(self, index, chars, *args):
        return _orig_insert(self, index, _ar(chars), *args)
    tk.Text.insert = _patched_text_insert

    for _fn in ("showinfo", "showwarning", "showerror", "askyesno"):
        _orig_mb = getattr(messagebox, _fn)
        def _make_mb(f):
            def _wrapped(title=None, message=None, **options):
                return f(_ar(title), _ar(message), **options)
            return _wrapped
        setattr(messagebox, _fn, _make_mb(_orig_mb))


# ---------- أدوات النظام ----------
def is_root():
    """فحص صلاحية root - يعمل على لينكس وويندوز"""
    if os.name == "nt":
        try:
            import ctypes
            return ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            return False
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False


def run_cmd(cmd, timeout=30):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except Exception as e:
        return -1, "", str(e)


REG_NET_BASE = r"SYSTEM\CurrentControlSet\Control\Class\{4D36E972-E325-11CE-BFC1-08002bE10318}"
REG_NAME_BASE = r"SYSTEM\CurrentControlSet\Control\Network\{4D36E972-E325-11CE-BFC1-08002bE10318}"


def _win_friendly_name(guid):
    """الاسم الودي للكرت (مثل Wi-Fi) من Control\\Network"""
    try:
        ck = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            REG_NAME_BASE + "\\" + guid + "\\Connection")
        name = winreg.QueryValueEx(ck, "Name")[0]
        winreg.CloseKey(ck)
        return name
    except OSError:
        return ""


def _win_mac_by_guid(guid):
    """قراءة MAC الحالي لكرت ويندوز عبر getmac"""
    code, out, _ = run_cmd(["getmac", "/fo", "csv", "/nh"])
    if code == 0:
        for row in list(_csv.reader(io.StringIO(out))):
            if len(row) >= 2 and guid in row[1]:
                m = row[0].strip().upper()
                if m and m != "N/A":
                    return m.replace("-", ":")
    return ""


def get_adapters():
    """جلب كروت الشبكة - يعمل على لينكس وويندوز"""
    adapters = []
    if os.name == "nt":
        mac_by_guid = {}
        code, out, _ = run_cmd(["getmac", "/fo", "csv", "/nh"])
        if code == 0:
            for row in list(_csv.reader(io.StringIO(out))):
                if len(row) >= 2 and "Tcpip_{" in row[1]:
                    guid = "{" + row[1].split("{", 1)[1].rstrip("}") + "}"
                    m = row[0].strip().upper()
                    if m and m != "N/A":
                        mac_by_guid[guid] = m.replace("-", ":")
        try:
            bk = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REG_NET_BASE)
        except OSError:
            return adapters
        with bk:
            for i in range(100):
                sub = f"{i:04d}"
                try:
                    k = winreg.OpenKey(bk, sub)
                except OSError:
                    continue
                with k:
                    try:
                        guid = winreg.QueryValueEx(k, "NetCfgInstanceId")[0]
                    except OSError:
                        continue
                    if guid not in mac_by_guid:
                        continue
                    name = _win_friendly_name(guid) or guid[:8]
                    adapters.append({
                        "name": name, "mac": mac_by_guid[guid], "kind": "ويندوز",
                        "guid": guid, "regkey": REG_NET_BASE + "\\" + sub,
                    })
        return adapters

    try:
        for iface in sorted(os.listdir("/sys/class/net")):
            mac_path = f"/sys/class/net/{iface}/address"
            if not os.path.exists(mac_path):
                continue
            with open(mac_path) as f:
                mac = f.read().strip().upper()
            wireless = os.path.exists(f"/sys/class/net/{iface}/wireless")
            kind = "واي فاي" if wireless else "سلكي"
            adapters.append({"name": iface, "mac": mac, "kind": kind})
    except Exception:
        pass
    return adapters


def read_current_mac(info):
    """قراءة MAC الحالي - يقبل قاموس الكرت"""
    if isinstance(info, str):
        info = {"name": info}
    if os.name == "nt":
        return _win_mac_by_guid(info.get("guid", ""))
    path = f"/sys/class/net/{info['name']}/address"
    if os.path.exists(path):
        with open(path) as f:
            return f.read().strip().upper()
    return ""


# ---------- عمليات التغيير حسب النظام ----------
def win_set_mac(info, clean):
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, info["regkey"], 0,
                           winreg.KEY_SET_VALUE)
        winreg.SetValueEx(k, "NetworkAddress", 0, winreg.REG_SZ, clean)
        winreg.CloseKey(k)
        return True, ""
    except OSError as e:
        return False, str(e)


def win_delete_mac(info):
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, info["regkey"], 0,
                           winreg.KEY_SET_VALUE)
        try:
            winreg.DeleteValue(k, "NetworkAddress")
        except FileNotFoundError:
            pass
        winreg.CloseKey(k)
        return True, ""
    except OSError as e:
        return False, str(e)


def win_restart_adapter(name):
    run_cmd(["netsh", "interface", "set", "interface", f"name={name}", "admin=DISABLED"])
    time.sleep(1.2)
    run_cmd(["netsh", "interface", "set", "interface", f"name={name}", "admin=ENABLED"])


def linux_set_mac(info, formatted):
    iface = info["name"]
    for cmd in (["ip", "link", "set", "dev", iface, "down"],
                ["ip", "link", "set", "dev", iface, "address", formatted]):
        code, out, err = run_cmd(cmd)
        if code != 0:
            return False, err
    return True, ""


def linux_up(iface):
    run_cmd(["ip", "link", "set", "dev", iface, "up"])


# ---------- أدوات MAC ----------
def clean_mac_any(s):
    """يقبل أي عنوان من 12 رقم سداسي - بدون أي تصفية"""
    clean = re.sub(r"[^0-9A-Fa-f]", "", s).upper()
    return clean if len(clean) == 12 else None


def format_mac(clean):
    return ":".join(clean[i:i + 2] for i in range(0, 12, 2))


def random_mac():
    first = random.choice([0x00, 0x02, 0x06, 0x0A, 0x0E])
    octets = [first] + [random.randint(0, 255) for _ in range(5)]
    return format_mac("".join(f"{b:02X}" for b in octets))


# ---------- أدوات فحص الشبكة ----------
def get_local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def ping_host(ip):
    if os.name == "nt":
        cmd = ["ping", "-n", "1", "-w", "1000", ip]
    else:
        cmd = ["ping", "-c", "1", "-W", "1", ip]
    code, out, err = run_cmd(cmd, timeout=5)
    return ip if code == 0 else None


def parse_neigh_table():
    """قراءة جدول ARP - ip neigh على لينكس / arp -a على ويندوز"""
    devices = {}
    if os.name == "nt":
        code, out, _ = run_cmd(["arp", "-a"])
        if code == 0:
            for line in out.splitlines():
                parts = line.split()
                if (len(parts) >= 2
                        and re.match(r"^\d+\.\d+\.\d+\.\d+$", parts[0])
                        and parts[1].count("-") == 5):
                    devices[parts[0]] = parts[1].replace("-", ":").upper()
        return devices
    code, out, err = run_cmd(["ip", "neigh", "show"])
    if code == 0:
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[1] == "dev":
                ip = parts[0]
                mac = None
                for i, p in enumerate(parts):
                    if p == "lladdr" and i + 1 < len(parts):
                        mac = parts[i + 1].upper()
                        break
                if mac:
                    devices[ip] = mac
    return devices


class NetworkScanner(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("فحص الأجهزة المتصلة بالشبكة")
        self.geometry("680x500")
        self.resizable(False, False)

        top = tk.Frame(self)
        top.pack(fill=tk.X, padx=10, pady=8)
        local_ip = get_local_ip()
        subnet = ".".join(local_ip.split(".")[:3]) + ".0/24"
        tk.Label(top, text=f"الشبكة المحلية: {subnet}   (جهازك: {local_ip})",
                 font=("Arial", 10), fg="gray").pack(side=tk.RIGHT, padx=6)
        self.scan_btn = tk.Button(top, text="بدء الفحص", font=("Arial", 11, "bold"),
                                  width=12, bg="#0066CC", fg="white",
                                  command=self.start_scan)
        self.scan_btn.pack(side=tk.LEFT)

        self.status = tk.Label(self, text="اضغط (بدء الفحص) للبحث عن الأجهزة.",
                               font=("Arial", 10), anchor="e")
        self.status.pack(fill=tk.X, padx=12)

        cols = ("ip", "mac", "host")
        treeframe = tk.Frame(self)
        treeframe.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)
        self.tree = ttk.Treeview(treeframe, columns=cols, show="headings", height=14)
        self.tree.heading("ip", text="عنوان الآي بي")
        self.tree.heading("mac", text="عنوان ماك")
        self.tree.heading("host", text="اسم الجهاز")
        self.tree.column("ip", width=150, anchor="center")
        self.tree.column("mac", width=190, anchor="center")
        self.tree.column("host", width=280, anchor="center")
        vsb = ttk.Scrollbar(treeframe, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.LEFT, fill=tk.Y)

        tk.Label(self, text="ملاحظة: تظهر الأجهزة التي تستجيب للـ ping أو موجودة في جدول ARP.",
                 font=("Arial", 9), fg="gray", anchor="e").pack(fill=tk.X, padx=12, pady=(0, 8))

    def start_scan(self):
        self.scan_btn.config(state=tk.DISABLED)
        self.status.config(text="جاري الفحص... قد يستغرق حوالي 30 ثانية.")
        for i in self.tree.get_children():
            self.tree.delete(i)
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self):
        try:
            local_ip = get_local_ip()
            prefix = ".".join(local_ip.split(".")[:3])
            ips = [f"{prefix}.{i}" for i in range(1, 255)]

            alive = set()
            with ThreadPoolExecutor(max_workers=60) as ex:
                for res in ex.map(ping_host, ips):
                    if res:
                        alive.add(res)

            neigh = parse_neigh_table()
            found = {}
            for ip, mac in neigh.items():
                if ip.startswith(prefix + "."):
                    found[ip] = mac
            for ip in alive:
                if ip not in found:
                    found[ip] = ""

            def hostname(ip):
                try:
                    return socket.gethostbyaddr(ip)[0]
                except Exception:
                    return ""
            names = {}
            with ThreadPoolExecutor(max_workers=30) as ex:
                for ip, name in zip(found.keys(), ex.map(hostname, found.keys())):
                    names[ip] = name

            rows = sorted(found.items(), key=lambda kv: tuple(int(x) for x in kv[0].split(".")))
            self.root_after_rows(rows, names)
        except Exception as e:
            self.after(0, lambda: self.status.config(text=f"خطأ في الفحص: {e}"))
        finally:
            self.after(0, lambda: self.scan_btn.config(state=tk.NORMAL))

    def root_after_rows(self, rows, names):
        def update():
            for ip, mac in rows:
                name = names.get(ip, "")
                if not name:
                    name = "—" 
                self.tree.insert("", tk.END, values=(ip, mac or "—", name))
            self.status.config(text=f"تم العثور على {len(rows)} جهاز متصل.")
        self.after(0, update)


class MacChangerApp:
    def __init__(self, root):
        self.root = root
        root.title("ماك زرن")
        root.geometry("640x760")
        root.resizable(False, False)

        self.adapters = []
        self.selected = None
        self.mac_list = []
        self.next_index = 0
        self.applied_index = -1
        self.original_macs = {}
        self.busy = False

        if not is_root():
            msg = ("يجب تشغيل ماك زرن كمسؤول (Run as Administrator)."
                   if os.name == "nt" else
                   "يجب تشغيل ماك زرن بصلاحية root:\n\nsudo python3 mac_zorn.py")
            messagebox.showwarning("صلاحيات مطلوبة", msg)

        self._build_ui()
        self.root.bind("<Control-Down>", lambda e: self.on_next())
        self.root.bind("<Control-Up>", lambda e: self.on_prev())
        self.root.bind("<Control-r>", lambda e: self.fill_random())
        self.root.bind("<Control-R>", lambda e: self.fill_random())
        self.root.bind("<Control-Return>", lambda e: self.change_mac())
        self.refresh_adapters()

    def _build_ui(self):
        pad = {"padx": 10}

        row1 = tk.Frame(self.root)
        row1.pack(fill=tk.X, pady=(10, 2), **pad)
        tk.Label(row1, text="كرت الشبكة:", font=("Arial", 11)).pack(side=tk.RIGHT, padx=4)
        self.combo = ttk.Combobox(row1, state="readonly", font=("Consolas", 10))
        self.combo.pack(side=tk.RIGHT, fill=tk.X, expand=True)
        self.combo.bind("<<ComboboxSelected>>", self.on_adapter_selected)

        row2 = tk.Frame(self.root)
        row2.pack(fill=tk.X, pady=2, **pad)
        tk.Label(row2, text="عنوان ماك:", font=("Arial", 11)).pack(side=tk.RIGHT, padx=4)
        self.mac_var = tk.StringVar()
        self.mac_entry = tk.Entry(row2, textvariable=self.mac_var,
                                  font=("Consolas", 13), relief="sunken", bd=2)
        self.mac_entry.pack(side=tk.RIGHT, fill=tk.X, expand=True)

        row3 = tk.Frame(self.root)
        row3.pack(fill=tk.X, pady=6, **pad)
        self.btn_change = tk.Button(row3, text="تغيير ماك", font=("Arial", 11, "bold"),
                                    width=12, bg="#0066CC", fg="white",
                                    command=self.change_mac)
        self.btn_change.pack(side=tk.RIGHT, padx=3)
        self.btn_random = tk.Button(row3, text="عشوائي", font=("Arial", 11),
                                    width=9, command=self.fill_random)
        self.btn_random.pack(side=tk.RIGHT, padx=3)
        self.btn_restore = tk.Button(row3, text="استعادة الأصلي", font=("Arial", 11),
                                     width=13, command=self.restore_mac)
        self.btn_restore.pack(side=tk.RIGHT, padx=3)
        tk.Button(row3, text="تحديث", font=("Arial", 11), width=8,
                  command=self.refresh_adapters).pack(side=tk.LEFT, padx=3)
        tk.Button(row3, text="فحص الأجهزة المتصلة", font=("Arial", 10, "bold"),
                  width=18, bg="#008055", fg="white",
                  command=self.open_scanner).pack(side=tk.LEFT, padx=3)

        tk.Label(self.root, text="الصق عناوين ماك هنا (كل عنوان في سطر):",
                 font=("Arial", 10), anchor="e").pack(fill=tk.X, pady=(6, 1), **pad)
        listwrap = tk.Frame(self.root)
        listwrap.pack(fill=tk.X, **pad)
        self.list_text = tk.Text(listwrap, height=5, font=("Consolas", 10),
                                 relief="sunken", bd=2)
        self.list_text.pack(fill=tk.X)

        row5 = tk.Frame(self.root)
        row5.pack(fill=tk.X, pady=4, **pad)
        tk.Button(row5, text="عرض القائمة", font=("Arial", 10, "bold"),
                  width=12, command=self.load_list).pack(side=tk.RIGHT, padx=3)
        tk.Label(row5, text="انقر على أي عنوان بالماوس لتطبيقه:",
                 font=("Arial", 10)).pack(side=tk.RIGHT, padx=8)

        lbwrap = tk.Frame(self.root)
        lbwrap.pack(fill=tk.BOTH, expand=True, **pad)
        sb = ttk.Scrollbar(lbwrap, orient="vertical")
        self.listbox = tk.Listbox(lbwrap, height=8, font=("Consolas", 11),
                                  yscrollcommand=sb.set, relief="sunken", bd=2)
        sb.config(command=self.listbox.yview)
        self.listbox.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.LEFT, fill=tk.Y)
        self.listbox.bind("<<ListboxSelect>>", self.on_list_click)

        row7 = tk.Frame(self.root)
        row7.pack(fill=tk.X, pady=4, **pad)
        tk.Button(row7, text="السابق", font=("Arial", 10), width=9,
                  command=self.on_prev).pack(side=tk.RIGHT, padx=3)
        tk.Button(row7, text="التالي", font=("Arial", 10), width=9,
                  command=self.on_next).pack(side=tk.RIGHT, padx=3)
        self.count_label = tk.Label(row7, text="", font=("Arial", 11, "bold"),
                                    fg="#0066CC")
        self.count_label.pack(side=tk.RIGHT, padx=12)

        self.auto_restart = tk.BooleanVar(value=True)
        ttk.Checkbutton(self.root, text="إعادة تشغيل الكرت تلقائياً بعد تغيير ماك",
                        variable=self.auto_restart).pack(anchor="e", padx=12, pady=2)

        tk.Label(self.root, text="السجل:", font=("Arial", 10), anchor="e").pack(
            fill=tk.X, pady=(4, 1), **pad)
        logwrap = tk.Frame(self.root)
        logwrap.pack(fill=tk.X, padx=10, pady=(0, 10))
        self.log_text = tk.Text(logwrap, height=7, state=tk.DISABLED,
                                font=("Courier New", 9), relief="sunken", bd=2)
        self.log_text.pack(fill=tk.X)

    def log(self, msg):
        def _append():
            self.log_text.config(state=tk.NORMAL)
            self.log_text.insert(tk.END, msg + "\n")
            self.log_text.see(tk.END)
            self.log_text.config(state=tk.DISABLED)
        try:
            self.root.after(0, _append)
        except RuntimeError:
            pass

    def open_scanner(self):
        NetworkScanner(self.root)

    def refresh_adapters(self):
        self.adapters = get_adapters()
        display = []
        for a in self.adapters:
            if a["name"] not in self.original_macs:
                self.original_macs[a["name"]] = a["mac"]
            display.append(f'{a["name"]} [{a["mac"]}] ({a["kind"]})')
        self.combo["values"] = display
        if display:
            self.combo.current(0)
            self.on_adapter_selected()
        self.log(f"تم العثور على {len(display)} كرت شبكة.")

    def on_adapter_selected(self, event=None):
        idx = self.combo.current()
        if idx < 0 or idx >= len(self.adapters):
            return
        self.selected = self.adapters[idx]
        current = read_current_mac(self.selected)
        self.selected["mac"] = current
        self.mac_var.set(current)

    def selected_adapter(self):
        if self.selected is None:
            messagebox.showerror("خطأ", "اختر كرت شبكة أولاً.")
            return None
        return self.selected

    def change_mac(self):
        if self.busy:
            return
        info = self.selected_adapter()
        if not info:
            return
        raw = self.mac_var.get()
        clean = clean_mac_any(raw)
        if not clean:
            messagebox.showerror("خطأ", "أدخل عنواناً صحيحاً من 12 رقم سداسي.")
            return
        self.set_busy(True)
        threading.Thread(target=self._do_change, args=(info, clean), daemon=True).start()

    def _do_change(self, info, clean):
        try:
            formatted = format_mac(clean)
            name = info["name"]
            self.log(f"جاري تغيير {name} إلى {formatted}")
            if self.original_macs.get(name) is None:
                self.original_macs[name] = read_current_mac(info)

            if os.name == "nt":
                ok, err = win_set_mac(info, clean)
                if not ok:
                    self.log(f"فشل كتابة الرجستري: {err} (شغّل كمسؤول)")
                    return
                if self.auto_restart.get():
                    win_restart_adapter(name)
                else:
                    self.log("تم الحفظ. سيبدأ العمل بعد إعادة تشغيل الكرت.")
            else:
                ok, err = linux_set_mac(info, formatted)
                if not ok:
                    self.log(f"فشل الأمر ip: {err}")
                    return
                if self.auto_restart.get():
                    linux_up(name)
                else:
                    self.log("تم الحفظ. سيبدأ العمل بعد تشغيل الكرت يدوياً.")

            actual = read_current_mac(info)
            if actual.replace(":", "").upper() == clean:
                self.log(f"نجح: تم تطبيق {formatted} فعلياً على الكرت.")
            else:
                self.log(f"الكرت يعرض الآن: {actual}")

            self.root.after(0, self.update_display, info, actual)
        finally:
            self.set_busy(False)

    def update_display(self, info, new_mac):
        info["mac"] = new_mac
        self.mac_var.set(new_mac)
        idx = self.combo.current()
        if 0 <= idx < len(self.adapters):
            disp = f'{info["name"]} [{new_mac}] ({info["kind"]})'
            values = list(self.combo["values"])
            values[idx] = disp
            self.combo["values"] = values

    def restore_mac(self):
        if self.busy:
            return
        info = self.selected_adapter()
        if not info:
            return
        orig = self.original_macs.get(info["name"])
        if not orig:
            messagebox.showinfo("تنبيه", "لا يوجد عنوان أصلي محفوظ لهذا الكرت.")
            return
        if not messagebox.askyesno("تأكيد", f"استعادة العنوان الأصلي {orig}؟"):
            return
        self.set_busy(True)
        threading.Thread(target=self._do_restore, args=(info, orig), daemon=True).start()

    def _do_restore(self, info, orig):
        try:
            iface = info["name"]
            self.log(f"جاري استعادة {iface} إلى {orig}")
            if os.name == "nt":
                ok, err = win_delete_mac(info)
                if not ok:
                    self.log(f"فشل حذف قيمة الرجستري: {err}")
                    return
                if self.auto_restart.get():
                    win_restart_adapter(iface)
            else:
                for cmd in (["ip", "link", "set", "dev", iface, "down"],
                            ["ip", "link", "set", "dev", iface, "address", orig],
                            ["ip", "link", "set", "dev", iface, "up"]):
                    code, out, err = run_cmd(cmd)
                    if code != 0:
                        self.log(f"فشل: {err}")
                        return
            actual = read_current_mac(info)
            self.log("تمت الاستعادة.")
            self.root.after(0, self.update_display, info, actual)
        finally:
            self.set_busy(False)

    def fill_random(self):
        self.mac_var.set(random_mac())

    def load_list(self):
        txt = self.list_text.get("1.0", tk.END)
        tokens = re.split(r"[\s,;]+", txt)
        seen = set()
        self.mac_list = []
        for tok in tokens:
            clean = clean_mac_any(tok)
            if clean and clean not in seen:
                seen.add(clean)
                self.mac_list.append(clean)
        self.applied_index = -1
        self.listbox.delete(0, tk.END)
        for m in self.mac_list:
            self.listbox.insert(tk.END, format_mac(m))
        self.count_label.config(text=f"العدد: {len(self.mac_list)}")
        self.log(f"تم تحميل {len(self.mac_list)} عنوان (بدون أي تصفية).")

    def on_list_click(self, event=None):
        if self.busy:
            return
        sel = self.listbox.curselection()
        if not sel or sel[0] >= len(self.mac_list):
            return
        self.apply_from_list(sel[0])

    def apply_from_list(self, idx):
        self.applied_index = idx
        clean = self.mac_list[idx]
        self.mac_var.set(format_mac(clean))
        self.count_label.config(text=f"العداد: {idx + 1} / {len(self.mac_list)}")
        self.change_mac()

    def on_next(self):
        if not self.mac_list:
            messagebox.showwarning("تنبيه", "القائمة فارغة. الصق العناوين واضغط عرض القائمة.")
            return
        idx = self.next_index % len(self.mac_list)
        self.next_index = (idx + 1) % len(self.mac_list)
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(idx)
        self.apply_from_list(idx)

    def on_prev(self):
        if not self.mac_list:
            return
        idx = (self.next_index - 1 + len(self.mac_list)) % len(self.mac_list)
        self.next_index = idx
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(idx)
        self.apply_from_list(idx)

    def set_busy(self, busy):
        self.busy = busy
        state = tk.DISABLED if busy else tk.NORMAL
        self.btn_change.config(state=state)
        self.btn_random.config(state=state)
        self.btn_restore.config(state=state)


def enable_copy_paste(app):
    for w, ro in [
        (app.mac_entry, False),
        (app.list_text, False),
        (app.log_text, True),
    ]:
        m = tk.Menu(w, tearoff=0)
        if not ro:
            m.add_command(
                label=_ar("قص"),
                command=lambda x=w: x.event_generate("<<Cut>>"),
            )
        m.add_command(
            label=_ar("نسخ"),
            command=lambda x=w: x.event_generate("<<Copy>>"),
        )
        if not ro:
            m.add_command(
                label=_ar("لصق"),
                command=lambda x=w: x.event_generate("<<Paste>>"),
            )
        m.add_separator()
        if isinstance(w, tk.Entry):
            m.add_command(
                label=_ar("تحديد الكل"),
                command=lambda x=w: x.select_range(0, tk.END),
            )
        else:
            m.add_command(
                label=_ar("تحديد الكل"),
                command=lambda x=w: x.tag_add("sel", "1.0", "end-1c"),
            )
        w.bind("<Button-3>", lambda e, menu=m: menu.tk_popup(e.x_root, e.y_root))


if __name__ == "__main__":
    try:
        root = tk.Tk()
        app = MacChangerApp(root)
        enable_copy_paste(app)
        root.mainloop()
    except Exception:
        print("حدث خطأ غير متوقع:")
        traceback.print_exc()
        input("اضغط Enter للخروج...")

