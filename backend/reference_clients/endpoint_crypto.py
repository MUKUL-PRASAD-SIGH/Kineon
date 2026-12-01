"""Endpoint-only adapter for public, illustrative Fernet fixtures."""
import json

from cryptography.fernet import Fernet

_DEMO_KEY = b'rpCfNXgJniopac4WNiKMMmr1GIrg1XJ71a7bgXFBlx8='
_SEALED = {
    "guardian_file": b'gAAAAAAAAAAAhgmERLrpkq-mtqAfuyzNOzJq3ls2Kwf3CtopcltPtVQ00AucQyTfyZYrMynG9YtS-Jdm9yFGCuZN4j5ZT6CkxSwtaG34wiKmnCMETcwT7Hsnyfs5EuYw7kbvFzP8VLp7f4QD2ABYMJXO_FSZVnM_7A==',
    "guardian_measurement": b'gAAAAAAAAAAAz-G48JFYo1B93EfPm5c9pMCYo7s-gnNKXDj9HC3mQHe2tITpgKagZemx8UK3FLhkqdPCUxuySQCjVQ6o2T7vztyT92rbIRO90IhxtbitApCv2kkZvyuOCdMzQGQzk8xm',
    "hospital_snapshot": b'gAAAAAAAAAAAYSeMb5yzzXPV14yVHt7BHZnLwg6jjvI8sC-8FffOSw7TL7266b7muBCMyi3CAPhDGowSh3o3WRZWzTkluUdCymBcKZkgc1kjazWsJNWchOF_BNhvAxn3FNJqmx2iSXx9ZmQy7RX__uiuHSWCihTAkA==',
}


class FixtureCrypto:
    def envelope(self, name: str) -> bytes:
        return _SEALED[name]

    def open(self, envelope: bytes) -> dict:
        return json.loads(Fernet(_DEMO_KEY).decrypt(envelope))
