"""Encodage des messages échangés avec le récepteur WiFi du robot (ESP8266 / Arduino).

Format d'un message (voir docs/protocole-propose.md) :
    AA 55 | version | type | séquence | longueur N | charge utile (N) | CRC-16 (2)

Tous les entiers sont big-endian. Le CRC-16/CCITT-FALSE porte sur les octets
version à fin de charge utile. Le robot répond à chaque message valide par un ACK
qui reprend sa séquence.
"""

import struct

from robot_core.instructions import Axis

SYNC = b"\xaa\x55"
VERSION = 1

MOVE = 0x01  # charge utile : 3 × int16 [avant/arrière][translation][rotation]
ACK = 0x81  # charge utile vide, séquence du message acquitté

MOVE_FORMAT = ">hhh"

# Position de chaque axe dans la charge utile d'un MOVE.
AXIS_SLOT = {
    Axis.FORWARD: 0,
    Axis.TRANSLATION: 1,
    Axis.ROTATION: 2,
}


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (polynôme 0x1021, initialisation 0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def encode_message(msg_type: int, seq: int, payload: bytes = b"") -> bytes:
    """Encode un message complet (en-tête, charge utile et CRC)."""
    body = bytes([VERSION, msg_type, seq, len(payload)]) + payload
    return SYNC + body + struct.pack(">H", crc16(body))


def encode_move_values(forward: int, translation: int, rotation: int, seq: int) -> bytes:
    """Encode un déplacement avec les trois valeurs (int16 signés)."""
    return encode_message(MOVE, seq, struct.pack(MOVE_FORMAT, forward, translation, rotation))


def encode_move(axis: Axis, intensity: int, seq: int) -> bytes:
    """Encode une commande sur un seul axe, les autres restant à zéro."""
    values = [0, 0, 0]
    values[AXIS_SLOT[axis]] = intensity
    return encode_move_values(*values, seq)


def encode_stop(seq: int) -> bytes:
    """Encode l'arrêt : un déplacement nul sur les trois axes."""
    return encode_move_values(0, 0, 0, seq)


def encode_ack(seq: int) -> bytes:
    """Encode l'acquittement du message `seq` (utilisé pour vérifier la réponse du robot)."""
    return encode_message(ACK, seq)


ACK_SIZE = len(encode_ack(0))
