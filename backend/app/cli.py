"""Yönetim komutları.

  python -m app.cli create-admin        # ilk yönetici hesabı (parola gizli girilir)
  python -m app.cli reset-password      # parola değiştir
  python -m app.cli gen-vapid           # Web Push VAPID anahtarı üret
  python -m app.cli test-telegram       # Telegram test mesajı
  python -m app.cli migrate             # veritabanı şemasını güncelle
  python -m app.cli has-admin           # yönetici var mı (çıkış kodu 0/1)
  python -m app.cli telegram-setup --env /host/.env   # Telegram sihirbazı (telegram-kur.bat / .sh çağırır)
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import getpass
import os
import sys

from sqlalchemy import func, select


def _read_password() -> str:
    pw = os.environ.get("KEGE_ADMIN_PASSWORD")
    if pw:
        return pw
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    p1 = getpass.getpass("Parola (en az 12 karakter, büyük/küçük harf ve rakam): ")
    p2 = getpass.getpass("Parola (tekrar): ")
    if p1 != p2:
        print("Parolalar eşleşmiyor.")
        sys.exit(1)
    return p1


async def create_admin(username: str, reset: bool = False) -> None:
    from app.auth.security import hash_password, validate_password_strength
    from app.db.migrate import upgrade_head
    from app.db.models import AuthSession, User
    from app.db.session import sessionmaker
    await upgrade_head()
    async with sessionmaker()() as db:
        count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
        existing = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if not reset and count > 0:
            print("Bir yönetici hesabı zaten var. Parolayı değiştirmek için: python -m app.cli reset-password")
            sys.exit(1)
        if reset and existing is None:
            print("Kullanıcı bulunamadı.")
            sys.exit(1)
        pw = _read_password()
        err = validate_password_strength(pw)
        if err:
            print(err)
            sys.exit(1)
        if reset:
            existing.password_hash = hash_password(pw)
            from sqlalchemy import delete
            await db.execute(delete(AuthSession).where(AuthSession.user_id == existing.id))
        else:
            db.add(User(username=username, password_hash=hash_password(pw)))
        await db.commit()
    print("Tamam: yönetici hesabı " + ("güncellendi." if reset else "oluşturuldu."))


async def has_admin() -> None:
    """Çıkış kodu 0: yönetici hesabı var, 1: yok (başlatma betikleri için)."""
    from app.db.migrate import upgrade_head
    from app.db.models import User
    from app.db.session import sessionmaker
    await upgrade_head()
    async with sessionmaker()() as db:
        n = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    sys.exit(0 if n else 1)


def gen_vapid() -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    priv = key.private_numbers().private_value.to_bytes(32, "big")
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
    print("Aşağıdaki satırları .env dosyanıza ekleyin (özel anahtarı kimseyle paylaşmayın):\n")
    print(f"VAPID_PUBLIC_KEY={b64(pub)}")
    print(f"VAPID_PRIVATE_KEY={b64(priv)}")


async def test_telegram() -> None:
    from app.config import get_settings
    from app.notify.telegram import TelegramError, TelegramSender
    cfg = get_settings()
    if not cfg.telegram_configured:
        print("TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID ayarlı değil (.env).")
        sys.exit(1)
    t = TelegramSender(cfg.telegram_bot_token.get_secret_value(), cfg.telegram_chat_id)
    try:
        await t.send("<b>KEGE TERMINAL</b>\n\nTest bildirimi başarılı. Bu mesaj piyasa verisi içermez.")
        print("Telegram test mesajı gönderildi.")
    except TelegramError as e:
        print(f"Başarısız: {e}")
        sys.exit(1)
    finally:
        await t.close()


def main() -> None:
    p = argparse.ArgumentParser(prog="kege")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("create-admin")
    a.add_argument("--username", default="admin")
    r = sub.add_parser("reset-password")
    r.add_argument("--username", default="admin")
    sub.add_parser("gen-vapid")
    sub.add_parser("test-telegram")
    sub.add_parser("migrate")
    sub.add_parser("has-admin")
    ts = sub.add_parser("telegram-setup")
    ts.add_argument("--env", default=".env")
    args = p.parse_args()
    if args.cmd == "create-admin":
        asyncio.run(create_admin(args.username))
    elif args.cmd == "reset-password":
        asyncio.run(create_admin(args.username, reset=True))
    elif args.cmd == "gen-vapid":
        gen_vapid()
    elif args.cmd == "test-telegram":
        asyncio.run(test_telegram())
    elif args.cmd == "telegram-setup":
        from app.notify.telegram_setup import main as tg_main
        tg_main(args.env)
    elif args.cmd == "has-admin":
        asyncio.run(has_admin())
    elif args.cmd == "migrate":
        from app.db.migrate import upgrade_head
        asyncio.run(upgrade_head())
        print("Veritabanı güncel.")


if __name__ == "__main__":
    main()
