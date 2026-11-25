"""Print a new VAPID key pair for Backend/.env (standard Web Push, no Firebase).

Usage: python Backend/scripts/generate_vapid_keys.py
Keep WEBPUSH_VAPID_PRIVATE_KEY secret. Changing keys invalidates every existing
browser subscription; users re-enable device notifications afterwards.
"""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def main() -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    print(f"WEBPUSH_VAPID_PUBLIC_KEY={b64url(public)}")
    print(f"WEBPUSH_VAPID_PRIVATE_KEY={b64url(private)}")
    print("WEBPUSH_SUBJECT=mailto:alerts@your-domain.example")


if __name__ == "__main__":
    main()
