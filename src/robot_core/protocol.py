"""Encodage des messages échangés avec le récepteur WiFi du robot (Arduino UNO R4 WiFi).

Message PC → robot (12 octets) :
    AA 55 | destinataire | séquence | x (int16) | y (int16) | angle (int16) | CRC-16

Réponse robot → PC, ACK (5 octets) :
    AA 55 | séquence | CRC-16

Tous les entiers sont big-endian. Le CRC-16/CCITT-FALSE porte sur tous les octets
entre la synchro et le CRC. Un arrêt est un déplacement nul.
"""

import struct

from robot_core.instructions import Axis

SYNC = b"\xaa\x55"

# Destinataire : seuls les messages portant cet octet sont destinés au robot.
DEVICE = 0x52

MOVE_FORMAT = ">hhh"

# Position de chaque axe dans le message.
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


def encode_move_values(forward: int, translation: int, rotation: int, seq: int) -> bytes:
    """Encode un déplacement avec les trois valeurs (int16 signés)."""
    body = bytes([DEVICE, seq]) + struct.pack(MOVE_FORMAT, forward, translation, rotation)
    return SYNC + body + struct.pack(">H", crc16(body))


def encode_move(axis: Axis, intensity: int, seq: int) -> bytes:
    """Encode une commande sur un seul axe, les autres restant à zéro."""
    values = [0, 0, 0]
    values[AXIS_SLOT[axis]] = intensity
    return encode_move_values(*values, seq)


def encode_stop(seq: int) -> bytes:
    """Encode l'arrêt : un déplacement nul sur les trois axes."""
    return encode_move_values(0, 0, 0, seq)


def encode_ack(seq: int) -> bytes:
    """Encode l'acquittement du message `seq` (la réponse du robot doit être identique)."""
    body = bytes([seq])
    return SYNC + body + struct.pack(">H", crc16(body))


FRAME_SIZE = len(encode_stop(0))
ACK_SIZE = len(encode_ack(0))
