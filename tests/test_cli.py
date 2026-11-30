import io
from contextlib import redirect_stdout

import pytest

from app import cli
from app.utils import VaultError, vault_path


def answers(monkeypatch, master, *, secrets=(), inputs=()):
    hidden = iter(secrets)
    typed = iter(inputs)
    monkeypatch.setattr(
        cli,
        "secret",
        lambda prompt: (
            master
            if prompt
            in {
                "Master password: ",
                "Vault master password: ",
                "Backup master password: ",
            }
            else next(hidden)
        ),
    )
    monkeypatch.setattr("builtins.input", lambda _: next(typed))


def test_cli_lifecycle(master, monkeypatch, tmp_path, capsys):
    answers(monkeypatch, master, secrets=[master, master])
    assert cli.main(["init"]) == 0
    answers(
        monkeypatch,
        master,
        secrets=["saved-test-password"],
        inputs=["https://example.test", "login", "note"],
    )
    assert cli.main(["add"]) == 0
    entry_id = capsys.readouterr().out.split()[-1]
    assert cli.main(["search", "EXAMPLE"]) == 0
    assert entry_id in capsys.readouterr().out
    assert cli.main(["show", entry_id[:8]]) == 0
    assert "saved-test-password" not in capsys.readouterr().out
    assert cli.main(["show", entry_id, "--reveal"]) == 0
    assert "saved-test-password" in capsys.readouterr().out
    answers(monkeypatch, master, secrets=["new-value"], inputs=["", "-", "-"])
    assert cli.main(["edit", entry_id]) == 0
    backup = str(tmp_path / "out.pmvault")
    assert cli.main(["backup", backup]) == 0
    assert cli.main(["--vault", "second", "restore", backup]) == 0
    answers(monkeypatch, master, inputs=["n", "y"])
    assert cli.main(["delete", entry_id]) == 0
    assert cli.main(["delete", entry_id]) == 0
    assert cli.main(["list"]) == 0
    assert "vault is empty" in capsys.readouterr().out
    assert cli.main(["--vault", "second", "show", entry_id, "--reveal"]) == 0
    assert "new-value" in capsys.readouterr().out


def test_shell_lock_help_invalid_command_and_unlock(vault, master, monkeypatch, capsys):
    answers(
        monkeypatch,
        master,
        inputs=["lock", "list", "help", "nonsense", "unlock", "list", "exit"],
    )
    assert cli.main(["shell"]) == 0
    output = capsys.readouterr()
    assert "Vault locked" in output.err
    assert "vault is empty" in output.out
    assert "unlock" in output.out


def test_cli_rejects_bad_config_and_does_not_log_secrets(
    monkeypatch, capsys, caplog, master
):
    answers(monkeypatch, master, secrets=[master, master, master, master])
    monkeypatch.setenv("PM_TIMEOUT", "never")
    assert cli.main(["init"]) == 1
    assert not vault_path("personal").exists()
    monkeypatch.setenv("PM_TIMEOUT", "30")
    with caplog.at_level("INFO"):
        assert cli.main(["init"]) == 0
    captured = capsys.readouterr()
    assert master not in captured.out + captured.err + caplog.text


def test_terminal_escape_is_visible_and_password_input_requires_private_terminal(
    monkeypatch,
):
    import getpass
    import warnings

    def insecure(_prompt):
        warnings.warn("No terminal", getpass.GetPassWarning)

    monkeypatch.setattr(getpass, "getpass", insecure)
    with pytest.raises(VaultError, match="terminal"):
        cli.secret("Password: ")
    assert "\x1b" not in cli.visible("a\x1b[2J\nb")


def test_generator_needs_no_vault():
    output = io.StringIO()
    with redirect_stdout(output):
        assert cli.main(["generate", "--length", "22", "--no-symbols"]) == 0
    assert len(output.getvalue().strip()) == 22
    assert not vault_path("personal").exists()
