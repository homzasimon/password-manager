import time

import pytest


def widgets(parent, kind):
    result = []
    for child in parent.winfo_children():
        if isinstance(child, kind):
            result.append(child)
        result.extend(widgets(child, kind))
    return result


def press(app, caption):
    from tkinter import ttk

    button = next(b for b in widgets(app.page, ttk.Button) if b.cget("text") == caption)
    button.invoke()
    app.root.update()


def test_gui_create_add_generate_search_edit_lock_and_delete(master):
    tk = pytest.importorskip("tkinter")
    from tkinter import ttk

    from app.gui import VaultWindow

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("A graphical display is required")
    app = VaultWindow(root, "personal")
    try:
        for box in widgets(app.page, ttk.Entry)[1:]:
            box.insert(0, master)
        press(app, "Create vault")
        press(app, "Add entry")
        fields = widgets(app.page, ttk.Entry)
        fields[0].insert(0, "https://fixture.test")
        fields[1].insert(0, "test-account")
        press(app, "Generate")
        assert len(fields[2].get()) == 24 and fields[2].cget("show") == "*"
        press(app, "Save entry")
        search = widgets(app.page, ttk.Entry)[0]
        search.insert(0, "TEST-ACC")
        search.event_generate("<KeyRelease>", keysym="c")
        root.update()
        tree = widgets(app.page, ttk.Treeview)[0]
        assert len(tree.get_children()) == 1
        tree.selection_set(tree.get_children()[0])
        press(app, "View / edit")
        password = widgets(app.page, ttk.Entry)[2]
        password.delete(0, "end")
        password.insert(0, "updated-test-value")
        press(app, "Save entry")
        assert app.vault.entries()[0].password == "updated-test-value"
        app.editor(app.vault.entries()[0])
        previous = widgets(app.page, ttk.Entry)[2]
        app.vault.lock()
        end = time.monotonic() + 2
        while app.vault and time.monotonic() < end:
            root.update()
            time.sleep(0.02)
        assert app.vault is None and not previous.winfo_exists()
        fields = widgets(app.page, ttk.Entry)
        assert fields[1].get() == ""
        fields[1].insert(0, master)
        press(app, "Unlock")
        tree = widgets(app.page, ttk.Treeview)[0]
        tree.selection_set(tree.get_children()[0])
        press(app, "Delete")
        press(app, "Delete entry")
        assert app.vault.entries() == []
    finally:
        app.close()
