"""Tk desktop interface for the same vaults used by the CLI and browser."""

import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, ttk

from .generator import generate, strength
from .manager import Vault
from .models import Entry
from .utils import Locked, VaultError, vault_names, vault_path


class VaultWindow:
    def __init__(self, root: tk.Tk, name: str):
        self.root = root
        self.name = name
        self.vault: Vault | None = None
        self.page = ttk.Frame(root)
        root.title("Password Manager")
        root.geometry("780x610")
        root.minsize(580, 510)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font="TkDefaultFont")
        style.configure("TFrame", background="#f6f7f5")
        style.configure("TLabel", background="#f6f7f5", foreground="#172b28")
        style.configure("Title.TLabel", font=("TkDefaultFont", 20, "bold"))
        style.configure("Status.TLabel", foreground="#365d58", padding=(24, 8))
        style.configure("TButton", padding=(12, 6))
        style.configure("Accent.TButton", foreground="white", background="#126458")
        style.map("Accent.TButton", background=[("active", "#0c5046")])
        style.configure("Treeview", rowheight=30)
        self.status = tk.StringVar()
        ttk.Label(
            root, textvariable=self.status, style="Status.TLabel", wraplength=660
        ).pack(side="bottom", fill="x")
        root.bind_all("<KeyPress>", self.activity, add="+")
        root.bind_all("<ButtonPress>", self.activity, add="+")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.auth("unlock" if vault_names() else "create")
        self.timer = root.after(200, self.check_lock)

    def reset(self, title: str) -> ttk.Frame:
        self.page.destroy()
        self.page = ttk.Frame(self.root, padding=24)
        self.page.pack(fill="both", expand=True)
        self.page.columnconfigure(0, weight=1)
        ttk.Label(self.page, text=title, style="Title.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 18)
        )
        self.status.set("")
        return self.page

    def activity(self, _event) -> None:
        if self.vault:
            try:
                self.vault.session.key()
            except Locked:
                self.lock("Locked after inactivity.")

    def check_lock(self) -> None:
        if self.vault and self.vault.session.locked:
            self.lock("Locked after inactivity.")
        self.timer = self.root.after(200, self.check_lock)

    def run(self, action) -> None:
        try:
            if self.vault:
                self.vault.session.key()
            action()
        except Locked as exc:
            self.lock(str(exc))
        except (VaultError, OSError, ValueError, tk.TclError) as exc:
            self.status.set(str(exc))

    def button(self, row, label: str, action, *, accent: bool = False) -> ttk.Button:
        button = ttk.Button(
            row,
            text=label,
            command=lambda: self.run(action),
            style="Accent.TButton" if accent else "TButton",
        )
        button.pack(side="left", padx=(0, 6))
        return button

    @staticmethod
    def field(
        frame, index: int, label: str, value: str = "", *, hidden: bool = False
    ) -> ttk.Entry:
        ttk.Label(frame, text=label).grid(row=index, column=0, sticky="w", pady=(6, 3))
        box = ttk.Entry(frame, show="*" if hidden else "", exportselection=False)
        box.grid(row=index + 1, column=0, sticky="ew")
        box.insert(0, value)
        return box

    def auth(self, mode: str) -> None:
        title = {
            "unlock": "Unlock your vault",
            "create": "Create a vault",
            "restore": "Restore a backup",
        }[mode]
        frame = self.reset(title)
        ttk.Label(frame, text="Vault name").grid(row=1, column=0, sticky="w")
        names = ttk.Combobox(frame, values=vault_names(), exportselection=False)
        names.set(self.name)
        names.grid(row=2, column=0, sticky="ew", pady=(4, 8))
        master = self.field(
            frame,
            3,
            "Master password" + (" (15+ characters)" if mode == "create" else ""),
            hidden=True,
        )
        confirmation = (
            self.field(frame, 5, "Confirm master password", hidden=True)
            if mode == "create"
            else None
        )
        row = ttk.Frame(frame)
        row.grid(row=7, column=0, sticky="w", pady=20)

        def submit() -> None:
            name, password = names.get().strip(), master.get()
            path = vault_path(name)
            if mode == "create":
                if password != confirmation.get():
                    raise VaultError("The master passwords did not match.")
                vault = Vault.create(path, password)
            elif mode == "restore":
                selected = filedialog.askopenfilename(
                    parent=self.root, title="Select encrypted backup"
                )
                if not selected:
                    return
                vault = Vault.restore(path, Path(selected), password)
            else:
                vault = Vault.open(path, password)
            self.name, self.vault = name, vault
            self.dashboard()

        self.button(
            row,
            {"create": "Create vault", "unlock": "Unlock", "restore": "Choose backup…"}[
                mode
            ],
            submit,
            accent=True,
        )
        for other, label in (
            ("unlock", "Open existing vault"),
            ("create", "New vault"),
            ("restore", "Restore backup"),
        ):
            if other != mode:
                self.button(row, label, lambda target=other: self.auth(target))
        master.bind("<Return>", lambda _: self.run(submit))
        if confirmation:
            confirmation.bind("<Return>", lambda _: self.run(submit))
        master.focus_set()

    def lock(self, message: str = "Vault locked.") -> None:
        if self.vault:
            self.vault.lock()
        self.vault = None
        self.auth("unlock")
        self.status.set(message)

    def close(self) -> None:
        self.root.after_cancel(self.timer)
        if self.vault:
            self.vault.lock()
        self.root.destroy()

    def dashboard(self) -> None:
        frame = self.reset(self.name)
        ttk.Label(frame, text="Search website or username").grid(
            row=1, column=0, sticky="w"
        )
        search = ttk.Entry(frame, exportselection=False)
        search.grid(row=2, column=0, sticky="ew", pady=(4, 12))
        table_frame = ttk.Frame(frame)
        table_frame.grid(row=3, column=0, sticky="nsew")
        frame.rowconfigure(3, weight=1)
        table = ttk.Treeview(
            table_frame,
            show="headings",
            columns=("website", "username"),
            selectmode="browse",
        )
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        for col in ("website", "username"):
            table.heading(col, text=col.capitalize(), anchor="w")
            table.column(col, width=170)

        def refresh() -> None:
            for item in table.get_children():
                table.delete(item)
            for entry in self.vault.entries(search.get()):
                table.insert(
                    "", "end", iid=entry.id, values=(entry.website, entry.username)
                )
            self.status.set(f"{len(table.get_children())} entries")

        def selected() -> Entry:
            if not table.selection():
                raise VaultError("Select an entry first.")
            return self.vault.find(table.selection()[0])

        def backup() -> None:
            path = filedialog.asksaveasfilename(
                parent=self.root,
                title="New encrypted backup",
                defaultextension=".pmvault",
                initialfile=self.name + ".pmvault",
            )
            if path and self.vault:
                self.vault.backup(Path(path))
                self.status.set("Encrypted backup written.")

        row = ttk.Frame(frame)
        row.grid(row=4, column=0, sticky="w", pady=(14, 0))
        self.button(row, "Add entry", lambda: self.editor(), accent=True)
        self.button(row, "View / edit", lambda: self.editor(selected()))
        self.button(row, "Delete", lambda: self.confirm_delete(selected()))
        self.button(row, "Back up", backup)
        self.button(row, "Lock", self.lock)
        search.bind("<KeyRelease>", lambda _: self.run(refresh))
        table.bind("<Double-1>", lambda _: self.run(lambda: self.editor(selected())))
        refresh()
        search.focus_set()

    def confirm_delete(self, entry: Entry) -> None:
        frame = self.reset("Delete entry?")
        ttk.Label(
            frame, text=entry.website + "  ·  " + entry.username, wraplength=500
        ).grid(row=1, column=0, sticky="w")
        row = ttk.Frame(frame)
        row.grid(row=2, column=0, sticky="w", pady=16)

        def remove() -> None:
            self.vault.change(entry, None)
            self.dashboard()
            self.status.set("Entry deleted.")

        self.button(row, "Cancel", self.dashboard)
        self.button(row, "Delete entry", remove)

    def editor(self, entry: Entry | None = None) -> None:
        frame = self.reset("Edit entry" if entry else "Add entry")
        website = self.field(frame, 1, "Website", entry.website if entry else "")
        username = self.field(frame, 3, "Username", entry.username if entry else "")
        password = self.field(
            frame, 5, "Password", entry.password if entry else "", hidden=True
        )
        row = ttk.Frame(frame)
        row.grid(row=7, column=0, sticky="w", pady=8)
        reveal = tk.BooleanVar()
        ttk.Checkbutton(
            row,
            text="Show password",
            variable=reveal,
            command=lambda: password.configure(show="" if reveal.get() else "*"),
        ).pack(side="left")
        length = tk.StringVar(value="24")
        ttk.Label(row, text="Length").pack(side="left", padx=(12, 4))
        ttk.Spinbox(row, from_=1, to=256, width=4, textvariable=length).pack(
            side="left"
        )
        groups = {}
        for key, label in (
            ("lower", "a–z"),
            ("upper", "A–Z"),
            ("digits", "0–9"),
            ("symbols", "!@#"),
        ):
            groups[key] = tk.BooleanVar(value=True)
            ttk.Checkbutton(row, text=label, variable=groups[key]).pack(side="left")

        def randomize() -> None:
            try:
                size = int(length.get())
            except ValueError:
                raise VaultError("Password length must be a whole number.") from None
            value = generate(
                size, **{key: option.get() for key, option in groups.items()}
            )
            password.delete(0, "end")
            password.insert(0, value)
            self.status.set(
                "Generated password · estimated strength: " + strength(value)
            )

        self.button(row, "Generate", randomize)
        ttk.Label(frame, text="Notes").grid(row=8, column=0, sticky="w")
        notes = tk.Text(
            frame,
            height=3,
            wrap="word",
            exportselection=False,
            font="TkDefaultFont",
            relief="solid",
            borderwidth=1,
        )
        notes.grid(row=9, column=0, sticky="nsew", pady=4)
        frame.rowconfigure(9, weight=1)
        if entry:
            notes.insert("1.0", entry.notes)
        actions = ttk.Frame(frame)
        actions.grid(row=10, column=0, sticky="w", pady=(10, 0))

        def save() -> None:
            fields = {
                "website": website.get().strip(),
                "username": username.get(),
                "password": password.get(),
                "notes": notes.get("1.0", "end-1c"),
            }
            updated = replace(entry, **fields) if entry else Entry.new(**fields)
            self.vault.change(entry, updated)
            self.dashboard()
            self.status.set("Entry saved.")

        self.button(actions, "Save entry", save, accent=True)
        self.button(actions, "Cancel", self.dashboard)
        self.button(actions, "Lock", self.lock)
        website.focus_set()


def launch(name: str) -> None:
    try:
        root = tk.Tk()
    except tk.TclError:
        raise VaultError(
            "The desktop app requires an active graphical display."
        ) from None
    VaultWindow(root, name)
    root.mainloop()
