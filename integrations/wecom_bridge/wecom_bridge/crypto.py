from __future__ import annotations

import base64
import hashlib
import random
import socket
import struct
import time
import xml.etree.ElementTree as ET
from typing import Mapping

from .adapters import NormalizedMessage

try:
    from Crypto.Cipher import AES
except ImportError:  # pragma: no cover - exercised only without optional dependency
    AES = None  # type: ignore[assignment]


class WeComCryptoError(ValueError):
    pass


def _sha1_signature(token: str, timestamp: str, nonce: str, encrypted: str) -> str:
    return hashlib.sha1("".join(sorted([token, timestamp, nonce, encrypted])).encode("utf-8")).hexdigest()


def _xml_text(root: ET.Element, name: str) -> str:
    node = root.find(name)
    return node.text if node is not None and node.text is not None else ""


def _pkcs7_unpad(data: bytes) -> bytes:
    pad = data[-1]
    if pad < 1 or pad > 32:
        raise WeComCryptoError("invalid pkcs7 padding")
    return data[:-pad]


def _pkcs7_pad(data: bytes) -> bytes:
    block_size = 32
    pad = block_size - (len(data) % block_size)
    return data + bytes([pad]) * pad


class WeComAdapter:
    def __init__(self, *, corp_id: str, token: str, encoding_aes_key: str) -> None:
        self.corp_id = corp_id
        self.token = token
        self.encoding_aes_key = encoding_aes_key
        if len(encoding_aes_key) != 43:
            raise WeComCryptoError("encoding_aes_key must be 43 characters")
        self._aes_key = base64.b64decode(encoding_aes_key + "=")

    def _verify_signature(self, args: Mapping[str, str], encrypted: str) -> None:
        timestamp = str(args.get("timestamp") or "")
        nonce = str(args.get("nonce") or "")
        signature = str(args.get("msg_signature") or "")
        if not timestamp or not nonce or not signature:
            raise WeComCryptoError("missing signature fields")
        expected = _sha1_signature(self.token, timestamp, nonce, encrypted)
        if expected != signature:
            raise WeComCryptoError("invalid signature")

    def decrypt(self, encrypted: str) -> str:
        if AES is None:
            raise WeComCryptoError("pycryptodome is required for WeCom crypto")
        cipher = AES.new(self._aes_key, AES.MODE_CBC, self._aes_key[:16])
        plain = _pkcs7_unpad(cipher.decrypt(base64.b64decode(encrypted)))
        if len(plain) < 20:
            raise WeComCryptoError("invalid plaintext")
        msg_len = struct.unpack(">I", plain[16:20])[0]
        xml_bytes = plain[20 : 20 + msg_len]
        receive_id = plain[20 + msg_len :].decode("utf-8")
        if receive_id != self.corp_id:
            raise WeComCryptoError("receive_id mismatch")
        return xml_bytes.decode("utf-8")

    def encrypt(self, xml_text: str, timestamp: str | None = None, nonce: str | None = None) -> tuple[str, str, str, str]:
        if AES is None:
            raise WeComCryptoError("pycryptodome is required for WeCom crypto")
        timestamp = timestamp or str(int(time.time()))
        nonce = nonce or str(random.randint(100000, 999999))
        random_prefix = random.randbytes(16) if hasattr(random, "randbytes") else bytes(random.getrandbits(8) for _ in range(16))
        payload = random_prefix + struct.pack(">I", len(xml_text.encode("utf-8"))) + xml_text.encode("utf-8") + self.corp_id.encode("utf-8")
        cipher = AES.new(self._aes_key, AES.MODE_CBC, self._aes_key[:16])
        encrypted = base64.b64encode(cipher.encrypt(_pkcs7_pad(payload))).decode("utf-8")
        signature = _sha1_signature(self.token, timestamp, nonce, encrypted)
        return encrypted, signature, timestamp, nonce

    def verify_url(self, args: Mapping[str, str]) -> str:
        encrypted = str(args.get("echostr") or "")
        self._verify_signature(args, encrypted)
        return self.decrypt(encrypted)

    def parse_message(self, args: Mapping[str, str], body: bytes) -> NormalizedMessage:
        outer = ET.fromstring(body.decode("utf-8"))
        encrypted = _xml_text(outer, "Encrypt")
        self._verify_signature(args, encrypted)
        plain_xml = self.decrypt(encrypted)
        inner = ET.fromstring(plain_xml)
        msg_type = _xml_text(inner, "MsgType")
        sender = _xml_text(inner, "FromUserName")
        message_id = _xml_text(inner, "MsgId") or _xml_text(inner, "CreateTime")
        text = _xml_text(inner, "Content") if msg_type == "text" else ""
        return NormalizedMessage(
            source="wecom-app",
            sender=sender,
            group="",
            message_id=message_id,
            text=text.strip(),
            raw={"msg_type": msg_type},
        )

    def render_reply(self, message: NormalizedMessage, reply: str) -> str:
        plain = (
            "<xml>"
            f"<ToUserName><![CDATA[{message.sender}]]></ToUserName>"
            f"<FromUserName><![CDATA[{self.corp_id}]]></FromUserName>"
            f"<CreateTime>{int(time.time())}</CreateTime>"
            "<MsgType><![CDATA[text]]></MsgType>"
            f"<Content><![CDATA[{reply}]]></Content>"
            "</xml>"
        )
        encrypted, signature, timestamp, nonce = self.encrypt(plain)
        return (
            "<xml>"
            f"<Encrypt><![CDATA[{encrypted}]]></Encrypt>"
            f"<MsgSignature><![CDATA[{signature}]]></MsgSignature>"
            f"<TimeStamp>{timestamp}</TimeStamp>"
            f"<Nonce><![CDATA[{nonce}]]></Nonce>"
            "</xml>"
        )
