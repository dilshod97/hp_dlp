#!/usr/bin/env python3
"""HP DLP — litsenziya chiqarish asbobi (FAQAT VENDOR UCHUN).

Bu asbob maxfiy kalit bilan litsenziya faylini imzolaydi. MAXFIY KALIT
internetga ulanmagan, faqat sizда turadigan mashinada saqlansin. Hech qachon
repo'ga, serverga yoki mijozga BERILMAYDI. Mijozga faqat imzolangan `license.key`
beriladi; backend'ga esa OCHIQ kalit (base64) joylashtiriladi.

Foydalanish:

  # 1) Bir marta: kalit juftlik yaratish
  python tools/license_mint.py genkey --out-dir ./_vendor_keys
      -> ./_vendor_keys/private.key  (MAXFIY — saqlang, hech kimga bermang)
      -> ./_vendor_keys/public.b64   (backend'ga: HP_LICENSE_PUBKEY yoki EMBEDDED_PUBKEY_B64)

  # 2) Mijozning serverida hardware fingerprint olish (ixtiyoriy, qattiq bog'lash uchun)
  #    (backend serverда):  python -c "from app.licensing import hardware_fingerprint as h; print(h())"

  # 3) Litsenziya chiqarish
  python tools/license_mint.py issue \
      --key ./_vendor_keys/private.key \
      --org "Hisob palatasi" --license-id ACH-2026-0007 \
      --max-agents 200 --expires 2027-01-01 --grace-days 14 \
      --features dlp,ocr,web,telegram,enforcement \
      --bind-hw "sha256:ab12..."   \
      --out ./license.key
"""
import argparse
import base64
import json
import os
import sys
from datetime import datetime

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

SIGNED_FIELDS = (
    "license_id", "org_name", "max_agents", "features",
    "issued_at", "expires_at", "grace_days", "hw_fingerprint",
)


def _canonical(payload: dict) -> bytes:
    body = {k: payload.get(k) for k in SIGNED_FIELDS if k in payload}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def cmd_genkey(args):
    os.makedirs(args.out_dir, exist_ok=True)
    priv = Ed25519PrivateKey.generate()
    raw_priv = priv.private_bytes_raw()
    raw_pub = priv.public_key().public_bytes_raw()

    priv_path = os.path.join(args.out_dir, "private.key")
    pub_path = os.path.join(args.out_dir, "public.b64")
    # Maxfiy kalit — faqat egasi o'qiy olsin
    fd = os.open(priv_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(base64.b64encode(raw_priv).decode())
    with open(pub_path, "w") as f:
        f.write(base64.b64encode(raw_pub).decode())

    print(f"✓ Maxfiy kalit: {priv_path}  (MAXFIY — xavfsiz saqlang, hech kimga bermang)")
    print(f"✓ Ochiq kalit:  {pub_path}")
    print("\nBackend'ga ochiq kalitni joylashtiring:")
    print(f"  HP_LICENSE_PUBKEY={open(pub_path).read().strip()}")
    print("  (yoki app/licensing.py ichidagi EMBEDDED_PUBKEY_B64 ga)")


def _load_priv(path: str) -> Ed25519PrivateKey:
    with open(path) as f:
        raw = base64.b64decode(f.read().strip())
    return Ed25519PrivateKey.from_private_bytes(raw)


def cmd_issue(args):
    # Sana tekshiruvi
    try:
        datetime.strptime(args.expires, "%Y-%m-%d")
    except ValueError:
        sys.exit("--expires formati: YYYY-MM-DD")

    payload = {
        "license_id": args.license_id,
        "org_name": args.org,
        "max_agents": int(args.max_agents),
        "features": [f.strip() for f in args.features.split(",") if f.strip()] if args.features else [],
        "issued_at": datetime.utcnow().strftime("%Y-%m-%d"),
        "expires_at": args.expires,
        "grace_days": int(args.grace_days),
        "hw_fingerprint": args.bind_hw or None,
    }
    priv = _load_priv(args.key)
    sig = priv.sign(_canonical(payload))
    payload["sig"] = base64.b64encode(sig).decode()

    out = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(out)
        print(f"✓ Litsenziya yozildi: {args.out}")
        print(f"  org={payload['org_name']}  max_agents={payload['max_agents']}  expires={payload['expires_at']}")
        if payload["hw_fingerprint"]:
            print(f"  apparatga bog'langan: {payload['hw_fingerprint']}")
    else:
        print(out)


def cmd_sign_release(args):
    """Agent exe relizini imzolash: imzo sha256 (hex) ustidan. Panelga yuklashda "Imzo" maydoniga qo'yiladi."""
    import hashlib
    data = open(args.file, "rb").read()
    sha = hashlib.sha256(data).hexdigest()
    sig = base64.b64encode(_load_priv(args.key).sign(sha.encode())).decode()
    print(f"fayl:   {args.file} ({len(data)} bayt)")
    print(f"sha256: {sha}")
    print(f"IMZO:   {sig}")


def main():
    ap = argparse.ArgumentParser(description="HP DLP litsenziya chiqarish (vendor)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("genkey", help="Ed25519 kalit juftlik yaratish")
    g.add_argument("--out-dir", default="./_vendor_keys")
    g.set_defaults(func=cmd_genkey)

    i = sub.add_parser("issue", help="Litsenziya imzolash")
    i.add_argument("--key", required=True, help="Maxfiy kalit fayli (private.key)")
    i.add_argument("--org", required=True, help="Tashkilot nomi")
    i.add_argument("--license-id", required=True)
    i.add_argument("--max-agents", required=True, type=int)
    i.add_argument("--expires", required=True, help="YYYY-MM-DD")
    i.add_argument("--grace-days", default=14, type=int)
    i.add_argument("--features", default="", help="vergul bilan: dlp,ocr,web,...")
    i.add_argument("--bind-hw", default="", help="server hardware_fingerprint (ixtiyoriy)")
    i.add_argument("--out", default="", help="chiqish fayli (bo'sh — ekranga)")
    i.set_defaults(func=cmd_issue)

    r = sub.add_parser("sign-release", help="Agent exe relizini imzolash (avtomatik yangilanish uchun)")
    r.add_argument("--key", required=True, help="Maxfiy kalit fayli (private.key)")
    r.add_argument("--file", required=True, help="hp-dlp-agent.exe")
    r.set_defaults(func=cmd_sign_release)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
