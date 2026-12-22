"""Telegram kurulum sihirbazı (gerçek Telegram'a istek gitmez: respx ile taklit edilir)."""
import httpx
import pytest
import respx

from app.notify.telegram_setup import SetupError, find_chat_id, run, update_env_text, valid_token

TOKEN = "123456789:AAEabcdefghijklmnopqrstuvwxyz012345"
BASE = f"https://api.telegram.org/bot{TOKEN}"


def test_token_format():
    assert valid_token(TOKEN) and valid_token("  " + TOKEN + " ")
    assert not valid_token("123:abc") and not valid_token("https://t.me/x") and not valid_token("")


def test_find_chat_id_prefers_latest_private():
    ups = [
        {"update_id": 1, "message": {"chat": {"id": 11, "type": "private", "first_name": "Eski"}}},
        {"update_id": 2, "message": {"chat": {"id": -100, "type": "group", "title": "Grup"}}},
        {"update_id": 3, "message": {"chat": {"id": 22, "type": "private", "first_name": "Ege"}}},
    ]
    assert find_chat_id(ups) == ("22", "Ege")
    assert find_chat_id([]) is None
    assert find_chat_id([{"update_id": 5, "message": {"chat": {"id": -5, "type": "group", "title": "G"}}}]) == ("-5", "G")


def test_update_env_keeps_other_lines():
    src = "APP_ENV=production\nTELEGRAM_BOT_TOKEN=\n# yorum\n"
    out = update_env_text(src, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "9"})
    assert "APP_ENV=production" in out and "# yorum" in out
    assert out.count("TELEGRAM_BOT_TOKEN=") == 1 and "TELEGRAM_BOT_TOKEN=t" in out and "TELEGRAM_CHAT_ID=9" in out
    assert update_env_text("", {"A": "1"}).endswith("A=1\n")


@respx.mock
def test_wizard_end_to_end(tmp_path):
    env = tmp_path / ".env"
    env.write_text("APP_ENV=production\n")
    respx.post(f"{BASE}/getMe").mock(return_value=httpx.Response(200, json={"ok": True, "result": {"username": "kege_bot"}}))
    gu = respx.post(f"{BASE}/getUpdates").mock(side_effect=[
        httpx.Response(200, json={"ok": True, "result": []}),
        httpx.Response(200, json={"ok": True, "result": [{"update_id": 7, "message": {"chat": {"id": 42, "type": "private", "first_name": "E"}}}]}),
    ])
    send = respx.post(f"{BASE}/sendMessage").mock(return_value=httpx.Response(200, json={"ok": True, "result": {}}))
    printed = []
    chat = run(env, client=httpx.Client(), ask=lambda _: "", ask_secret=lambda _: TOKEN, wait_s=0, out=printed.append)
    assert chat == "42" and gu.call_count == 2 and send.called
    text = env.read_text()
    assert "APP_ENV=production" in text and f"TELEGRAM_BOT_TOKEN={TOKEN}" in text and "TELEGRAM_CHAT_ID=42" in text
    assert not any(TOKEN in p for p in printed)  # anahtar ekrana yazılmaz


@respx.mock
def test_wizard_bad_token_does_not_write(tmp_path):
    env = tmp_path / ".env"
    respx.post(f"{BASE}/getMe").mock(return_value=httpx.Response(401, json={"ok": False, "description": "Unauthorized"}))
    with pytest.raises(SetupError, match="geçersiz"):
        run(env, client=httpx.Client(), ask=lambda _: "", ask_secret=lambda _: TOKEN, wait_s=0, out=lambda *_: None)
    assert not env.exists()
    with pytest.raises(SetupError):
        run(env, client=httpx.Client(), ask=lambda _: "", ask_secret=lambda _: "yanlis", wait_s=0, out=lambda *_: None)
