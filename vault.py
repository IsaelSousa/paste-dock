import base64
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


FORMAT = b"paste-dock-v1"


def read_envelope(path):
    envelope = json.loads(path.read_bytes())
    if envelope["version"] != 1:
        raise ValueError("Formato de cofre incompatível.")
    salt, nonce, ciphertext = (
        base64.b64decode(envelope[field], validate=True)
        for field in ("salt", "nonce", "ciphertext")
    )
    if len(salt) != 16 or len(nonce) != 12:
        raise ValueError("Formato de cofre inválido.")
    return salt, nonce, ciphertext


def derive_key(password, salt):
    return Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password)


class Vault:
    def __init__(self, path: Path, salt: bytes, key: bytes, entries: dict[str, str]):
        self.path = path
        self.salt = salt
        self.cipher = AESGCM(key)
        self.entries = entries

    @classmethod
    def unlock(cls, path, password):
        salt, nonce, ciphertext = read_envelope(path)
        key = derive_key(password, salt)
        entries = json.loads(AESGCM(key).decrypt(nonce, ciphertext, FORMAT))
        if not isinstance(entries, dict) or any(
            not isinstance(secret, str) for secret in entries.values()
        ):
            raise ValueError("Entradas do cofre inválidas.")
        return cls(path, salt, key, entries)

    @classmethod
    def create(cls, path, password):
        salt = os.urandom(16)
        vault = cls(path, salt, derive_key(password, salt), {})
        vault.save({})
        return vault

    def save(self, entries):
        nonce = os.urandom(12)
        plaintext = json.dumps(entries, ensure_ascii=False).encode("utf-8")
        ciphertext = self.cipher.encrypt(nonce, plaintext, FORMAT)
        envelope = {"version": 1}
        for field, value in (("salt", self.salt), ("nonce", nonce), ("ciphertext", ciphertext)):
            envelope[field] = base64.b64encode(value).decode("ascii")

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
        try:
            with temporary_path.open("wb") as stream:
                stream.write(json.dumps(envelope).encode("ascii"))
                stream.flush()
                os.fsync(stream.fileno())
            temporary_path.replace(self.path)
        finally:
            temporary_path.unlink(missing_ok=True)
        self.entries = entries
