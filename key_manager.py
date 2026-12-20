"""Private desktop application. No web listener, no shell prompts, no automatic network calls."""
import argparse
from pathlib import Path
from queue import SimpleQueue
import sys
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

import key_vault as vault
import secure_db
import xiaoyou


INK, MUTED, BLUE, GREEN, RED = "#112e50", "#526b86", "#125eb5", "#08745d", "#ab342d"
BG, PAPER, LINE, TINT = "#f0f5fc", "#ffffff", "#dce6f2", "#e7f1ff"
MODELS = {"qwen": ("Qwen", "日常问答与概念解释"), "deepseek": ("DeepSeek", "分析、算法与调试")}
RESULTS = {"ok": "连接成功", "quota": "额度已用完", "busy": "请求过于频繁",
           "timeout": "连接超时", "auth": "认证或权限失败", "unavailable": "暂时无法验证"}


def font(size=14, bold=False):
    return ("Microsoft YaHei UI", -size, "bold" if bold else "normal")


def label(parent, text, size=14, color=INK, bold=False, **options):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=font(size, bold),
                    bd=0, anchor="w", **options)


def button(parent, text, action, *, primary=False):
    bg = BLUE if primary else TINT
    btn = tk.Button(parent, text=text, command=action, relief="flat", bd=0, cursor="hand2",
                    bg=bg, fg=PAPER if primary else BLUE, font=font(14, True),
                    padx=16 if primary else 11, pady=8, takefocus=True,
                    activebackground="#0e4990" if primary else "#d6e7fc",
                    activeforeground=PAPER if primary else BLUE)
    btn.bind("<Return>", lambda event: btn.invoke())
    return btn


def card(parent):
    box = tk.Frame(parent, bg=PAPER, highlightbackground=LINE, highlightthickness=1, padx=19, pady=14)
    box.pack(fill="x", padx=24, pady=(0, 12))
    return box


class KeyManager:
    def __init__(self, root, directory):
        self.root, self.directory = root, Path(directory).resolve()
        self.db = self.directory / "association.sqlite3"
        self.entries, self.states, self.removers, self.tests = {}, {}, {}, {}
        self.removed = set()
        self.versions = dict.fromkeys(MODELS, 0)
        self.replies = SimpleQueue()
        self.locked = False
        root.title("小由密钥管理 · 自由编程协会")
        root.configure(bg=BG)
        root.resizable(True, True)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = lambda *args: messagebox.showerror(
            "操作未完成", "请检查文件权限和本机凭据。工具不会显示密钥或原始错误。", parent=root)
        root.option_add("*Font", font())
        header = tk.Frame(root, bg=PAPER, padx=26, pady=18)
        header.pack(fill="x")
        icon = Path(__file__).resolve().parent / "assets" / "association-logo-144.png"
        if icon.is_file():
            self.logo = tk.PhotoImage(file=str(icon)).subsample(3, 3)
            root.iconphoto(True, self.logo)
            tk.Label(header, image=self.logo, bg=PAPER, bd=0).pack(side="left", padx=(0, 14))
        self.mode = label(header, "", 14, BLUE, True)
        self.mode.pack(side="right")
        label(header, "小由密钥管理", 22, INK, True).pack(anchor="w")
        label(header, "自由编程协会  /  Windows 本机配置", 13, MUTED).pack(anchor="w", pady=(2, 0))
        hint = tk.Frame(root, bg=BG)
        hint.pack(fill="x", padx=26, pady=14)
        label(hint, "留空保留原密钥。输入新值可替换，保存后自动生效。", 14, MUTED).pack(side="left")
        button(hint, "数据位置", self.location).pack(side="right")
        for name, (title, description) in MODELS.items():
            row = card(root)
            row.columnconfigure(0, weight=1)
            top = tk.Frame(row, bg=PAPER)
            top.grid(row=0, column=0, columnspan=3, sticky="ew")
            label(top, title, 18, INK, True).pack(side="left")
            label(top, description, 13, MUTED).pack(side="left", padx=12)
            self.states[name] = label(top, "", 13, GREEN, True)
            self.states[name].pack(side="right")
            value = tk.StringVar()
            entry = tk.Entry(row, textvariable=value, show="●", bg="#f8fbff", fg=INK,
                             highlightthickness=1, highlightbackground="#bbcfe5", highlightcolor=BLUE,
                             bd=0, relief="flat", font=font(15), exportselection=False, width=21)
            entry.grid(row=1, column=0, sticky="ew", ipady=9, pady=(10, 0))
            for event in ("<<Copy>>", "<<Cut>>"):
                entry.bind(event, lambda e: "break")
            self.entries[name] = value
            self.tests[name] = button(row, "检测连接", lambda n=name: self.test(n))
            self.tests[name].grid(row=1, column=1, padx=(10, 0), pady=(10, 0))
            self.removers[name] = button(row, "移除", lambda n=name: self.toggle_removal(n))
            self.removers[name].grid(row=1, column=2, padx=(8, 0), pady=(10, 0))
            value.trace_add("write", lambda *args, n=name: self.edited(n))
            if name == "qwen":
                entry.focus_set()
        tools = tk.Frame(root, bg=BG)
        tools.pack(fill="x", padx=24, pady=(0, 12))
        self.info = label(tools, "", 13, MUTED, wraplength=352, justify="left")
        self.info.pack(side="left")
        self.save_btn = button(tools, "加密保存", self.save, primary=True)
        self.save_btn.pack(side="right")
        button(tools, "重置输入", self.reload).pack(side="right", padx=8)
        safety = card(root)
        button(safety, "恢复密钥", self.recover).pack(side="right")
        button(safety, "导出恢复文件", self.export).pack(side="right", padx=8)
        label(safety, "数据库保护", 15, INK, True).pack(anchor="w")
        label(safety, "换电脑或重装前，请另存恢复文件。", 13, MUTED).pack(anchor="w", pady=(4, 0))
        label(root, "AES-256-GCM  +  Windows DPAPI     ·     仅限当前 Windows 账户",
              13, MUTED).pack(pady=(1, 15))
        self.reload()
        root.bind("<Control-s>", lambda event: self.save_btn.invoke())
        root.update_idletasks()
        width, height = max(676, root.winfo_reqwidth()), root.winfo_reqheight() + 6
        root.minsize(width, height)
        root.geometry(f"{width}x{height}")
        root.after(140, self.receive)

    def notify(self, text, color=MUTED):
        self.info.configure(text=text, fg=color)

    def location(self):
        messagebox.showinfo("当前配置", f"网站数据目录\n{self.directory}\n\n"
            "密钥文件使用当前 Windows 账户保护。保存会覆盖此目录的模型配置，优先于环境变量。"
            "如果网站强制离线，需取消强制设置并重启。数据库恢复文件不包含 API Key。", parent=self.root)

    def reload(self):
        self.locked = False
        try:
            keys, self.revision = vault.load(self.directory)
            self.saved = set(keys or {})
        except vault.Locked:
            self.saved, self.revision, self.locked = set(), None, True
        self.removed.clear()
        for value in self.entries.values():
            value.set("")
        self.mode.configure(text=("无法解锁" if self.locked else
            ("双模型分工" if len(self.saved) == 2 else "单模型" if self.saved else "未保存密钥")))
        self.save_btn.configure(state="disabled" if self.locked else "normal")
        if self.locked:
            self.notify("无法解锁，保留原配置。请检查 Windows 账户。", RED)
        else:
            self.notify("仅在点击检测时向对应服务商查询模型列表。")

    def edited(self, name):
        self.versions[name] += 1
        if self.entries[name].get():
            self.removed.discard(name)
        pending = name in self.removed
        new = bool(self.entries[name].get().strip())
        text = ("无法解锁" if self.locked else "待移除" if pending else "待保存" if new
                else "已加密保存" if name in self.saved else "未配置")
        self.states[name].configure(text=text, fg=RED if pending or self.locked else
                                    BLUE if new else GREEN if name in self.saved else MUTED)
        self.removers[name].configure(text="撤销" if pending else "移除",
            state="normal" if name in self.saved or new else "disabled")
        self.tests[name].configure(state="normal" if new or (name in self.saved and not pending) else "disabled")
        self.notify("修改尚未保存。")

    def toggle_removal(self, name):
        self.entries[name].set("")
        if name in self.removed:
            self.removed.remove(name)
        elif name in self.saved:
            self.removed.add(name)
        self.edited(name)

    def effective(self):
        stored, revision = vault.load(self.directory)
        if revision != self.revision:
            raise vault.Locked("配置已变更，请点击重置输入后重试。")
        keys = stored or {}
        for name, value in self.entries.items():
            if name in self.removed:
                keys.pop(name, None)
            elif value.get().strip():
                keys[name] = value.get().strip()
        vault.validate(keys)
        return keys

    def save(self):
        if self.locked:
            return
        if not self.changed():
            self.notify("没有需要保存的修改。")
            return
        try:
            keys = self.effective()
            if self.removed:
                names = "、".join(MODELS[n][0] for n in self.removed)
                if not messagebox.askyesno("确认移除", f"从本机配置中移除 {names} 的密钥？", parent=self.root):
                    return
            vault.save(self.directory, keys, self.revision)
            self.reload()
            self.notify("已加密保存。下次提问自动读取。", GREEN)
        except (vault.Locked, ValueError) as error:
            self.notify(str(error), RED)

    def test(self, name):
        try:
            key = self.effective().get(name)
            if not key:
                return
        except (vault.Locked, ValueError) as error:
            self.notify(str(error), RED)
            return
        version = self.versions[name]
        self.states[name].configure(text="正在检测…", fg=BLUE)
        self.tests[name].configure(state="disabled")

        def run():
            try:
                result = xiaoyou.check_connection(name, key)
            except Exception:
                result = "unavailable"
            self.replies.put((name, version, result))

        Thread(target=run, daemon=True).start()

    def receive(self):
        while not self.replies.empty():
            name, version, result = self.replies.get()
            if self.versions[name] == version:
                self.tests[name].configure(state="normal")
                self.states[name].configure(text=RESULTS[result], fg=GREEN if result == "ok" else RED)
                self.notify("检测仅检查接口响应，不代表余额充足或生成成功。")
        self.root.after(140, self.receive)

    def export(self):
        dest = filedialog.asksaveasfilename(parent=self.root, title="另存数据库恢复文件，建议选择独立安全位置",
                    defaultextension=".recovery", filetypes=[("数据库恢复文件", "*.recovery")],
                    initialfile="协会官网数据库.recovery")
        if not dest:
            return
        if Path(dest).exists():
            self.notify("请另选新文件名，避免覆盖原有恢复文件。", RED)
            return
        phrase = simpledialog.askstring("设置恢复口令", "至少 12 个字符。请另行保管，遗失无法找回。", show="●", parent=self.root)
        if not phrase:
            return
        if phrase != simpledialog.askstring("确认恢复口令", "请再次输入恢复口令。", show="●", parent=self.root):
            self.notify("两次口令不一致，未导出。", RED)
            return
        try:
            secure_db.export_recovery(self.db, Path(dest), phrase)
            self.notify("已导出数据库密钥。请另行备份数据库文件。", GREEN)
        except (vault.Locked, ValueError) as error:
            self.notify(str(error), RED)
        except Exception:
            self.notify("未导出。请检查数据库、文件名和写入权限。", RED)

    def recover(self):
        src = filedialog.askopenfilename(parent=self.root, title="选择该数据库对应的恢复文件",
                                          filetypes=[("数据库恢复文件", "*.recovery")])
        if not src:
            return
        phrase = simpledialog.askstring("恢复数据库密钥", "验证通过后将为当前账户重新保护数据库密钥。\n请输入恢复口令。",
                                        show="●", parent=self.root)
        if not phrase:
            return
        try:
            secure_db.restore_recovery(self.db, Path(src), phrase)
            self.notify("已恢复并验证数据库密钥。", GREEN)
        except vault.Locked as error:
            self.notify(str(error), RED)
        except Exception:
            self.notify("未恢复。请检查文件和目录权限。", RED)

    def changed(self):
        return self.removed or any(v.get().strip() for v in self.entries.values())

    def close(self):
        if self.changed() and not messagebox.askyesno("放弃修改", "关闭并放弃未保存的修改？", parent=self.root):
            return
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    args = parser.parse_args()
    root = tk.Tk()
    directory = args.data_dir
    if directory is None and getattr(sys, "frozen", False):
        pointer = Path(sys.executable).with_name("website.txt")
        if pointer.is_file():
            directory = Path(pointer.read_text(encoding="utf-8-sig").strip())
        if directory is None or not directory.is_dir():
            selected = filedialog.askdirectory(title="请选择官网数据目录（本机预览为 .preview-data）", parent=root)
            if not selected:
                return
            directory = Path(selected)
    KeyManager(root, directory or vault.SITE_DATA)
    root.mainloop()


if __name__ == "__main__":
    main()
