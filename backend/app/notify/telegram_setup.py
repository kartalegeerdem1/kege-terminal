"""Telegram kurulum sihirbazı: bot anahtarını gizli girdiyle alır, chat ID'yi bulur, .env dosyasına yazar, test mesajı gönderir.

Anahtar hiçbir zaman ekrana veya loglara yazılmaz; yalnızca kullanıcının kendi bilgisayarındaki .env dosyasına kaydedilir.
"""
from __future__ import annotations

import getpass
import os
import re
import sys
import time
from pathlib import Path

import httpx

TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
API = "https://api.telegram.org"


class SetupError(Exception):
    pass


def valid_token(token: str) -> bool:
    return bool(TOKEN_RE.match(token.strip()))


def find_chat_id(updates: list[dict]) -> tuple[str, str] | None:
    """getUpdates yanıtından en son özel sohbetin (yoksa son grubun) ID'si ve adı."""
    best = None
    for u in updates:
        msg = u.get("message") or u.get("edited_message") or u.get("my_chat_member") or u.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if "id" not in chat:
            continue
        name = chat.get("first_name") or chat.get("title") or chat.get("username") or ""
        cand = (str(chat["id"]), name, chat.get("type") == "private", u.get("update_id", 0))
        if best is None or (cand[2], cand[3]) >= (best[2], best[3]):
            best = cand
    return (best[0], best[1]) if best else None


def update_env_text(text: str, values: dict[str, str]) -> str:
    """Var olan .env içeriğinde anahtarları günceller, olmayanları sona ekler; diğer satırlara dokunmaz."""
    lines = text.splitlines()
    done = set()
    for i, line in enumerate(lines):
        m = re.match(r"^\s*([A-Z0-9_]+)\s*=", line)
        if m and m.group(1) in values:
            lines[i] = f"{m.group(1)}={values[m.group(1)]}"
            done.add(m.group(1))
    rest = [f"{k}={v}" for k, v in values.items() if k not in done]
    if rest:
        if lines and lines[-1].strip():
            lines.append("")
        lines += ["# Telegram (telegram-kur ile eklendi)", *rest]
    return "\n".join(lines) + "\n"


def write_env(path: Path, values: dict[str, str]) -> None:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    path.write_text(update_env_text(text, values), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _call(client: httpx.Client, token: str, method: str, **params) -> dict:
    try:
        r = client.post(f"{API}/bot{token}/{method}", json=params)
    except httpx.HTTPError as e:
        raise SetupError(f"Telegram'a ulaşılamadı ({type(e).__name__}). İnternet bağlantınızı kontrol edin.") from None
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code == 401:
        raise SetupError("Bot anahtarı geçersiz. BotFather'ın verdiği anahtarı eksiksiz kopyalayın.")
    if r.status_code != 200 or not data.get("ok"):
        raise SetupError(f"Telegram hatası {r.status_code}: {str(data.get('description', ''))[:200]}")
    return data["result"]


def run(env_path: Path, client: httpx.Client | None = None, ask=input, ask_secret=getpass.getpass,
        wait_s: float = 3.0, tries: int = 40, out=print) -> str:
    """Sihirbaz. Başarıda chat ID'yi döndürür."""
    client = client or httpx.Client(timeout=15)
    out("\n=== KEGE TERMINAL · Telegram kurulumu ===\n")
    out("1) Telegram'da @BotFather'a /newbot yazın, bota bir ad ve 'bot' ile biten bir kullanıcı adı verin.")
    out("2) BotFather'ın verdiği anahtarı (123456789:AA... biçiminde) kopyalayın.\n")
    for _ in range(3):
        token = ask_secret("Bot anahtarını yapıştırın (ekranda görünmez) ve Enter'a basın: ").strip()
        if valid_token(token):
            break
        out("Bu bir bot anahtarına benzemiyor (ör. 123456789:AAE...). Tekrar deneyin.")
    else:
        raise SetupError("Geçerli bir bot anahtarı girilmedi.")
    me = _call(client, token, "getMe")
    bot = me.get("username", "")
    out(f"\nBot bulundu: @{bot}")
    out(f"3) Telegram'da https://t.me/{bot} adresini açın, BAŞLAT'a basın (ya da /start yazın).")
    ask("   Bunu yaptıktan sonra burada Enter'a basın...")
    found = None
    for i in range(tries):
        found = find_chat_id(_call(client, token, "getUpdates", timeout=0, allowed_updates=["message", "my_chat_member"]))
        if found:
            break
        if i == 0:
            out("   Mesaj bekleniyor... (bota /start yazdığınızdan emin olun)")
        time.sleep(wait_s)
    if not found:
        raise SetupError("Bota gelen mesaj bulunamadı. Bota /start yazıp sihirbazı yeniden çalıştırın.")
    chat_id, name = found
    out(f"Sohbet bulundu: {name or chat_id}")
    _call(client, token, "sendMessage", chat_id=chat_id, parse_mode="HTML",
          text="<b>KEGE TERMINAL</b>\n\nTelegram bağlantısı kuruldu. Teyitli sinyaller buraya gelecek.\n"
               "Bu mesaj piyasa verisi içermez. Gerçek emir gönderilmez.")
    write_env(env_path, {"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": chat_id})
    out("Test mesajı gönderildi ve ayarlar .env dosyasına kaydedildi (anahtar yalnızca bu bilgisayarda).")
    return chat_id


def main(env: str) -> None:
    try:
        run(Path(env))
    except SetupError as e:
        print(f"\nKurulum tamamlanamadı: {e}")
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print("\nİptal edildi.")
        sys.exit(1)
