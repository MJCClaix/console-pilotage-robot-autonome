import pytest

from robot_core.instructions import Axis
from robot_core.protocol import ACK, ACK_SIZE, MOVE, STOP, crc16, encode_ack, encode_move, encode_stop


def test_crc16_matches_the_standard_check_value() -> None:
    # Valeur de contrôle officielle du CRC-16/CCITT-FALSE.
    assert crc16(b"123456789") == 0x29B1


def test_move_message_layout() -> None:
    frame = encode_move(Axis.FORWARD, 100, seq=7)
    body = bytes([1, MOVE, 7, 6]) + bytes([0, 100, 0, 0, 0, 0])
    assert frame == b"\xaa\x55" + body + crc16(body).to_bytes(2, "big")
    assert len(frame) == 14


def test_negative_values_use_twos_complement() -> None:
    assert encode_move(Axis.ROTATION, -5, seq=0)[6:12] == b"\x00\x00\x00\x00\xff\xfb"


def test_move_fills_only_its_axis() -> None:
    assert encode_move(Axis.TRANSLATION, 5, 0)[6:12] == b"\x00\x00\x00\x05\x00\x00"
    assert encode_move(Axis.ROTATION, -5, 0)[6:12] == b"\x00\x00\x00\x00\xff\xfb"


def test_stop_message_has_no_payload() -> None:
    frame = encode_stop(3)
    assert frame[3] == STOP and frame[5] == 0
    assert len(frame) == 8


def test_ack_is_the_expected_reply() -> None:
    assert ACK_SIZE == 8
    assert encode_ack(9)[3] == ACK and encode_ack(9)[4] == 9


def test_sequence_numbers_change_the_crc() -> None:
    assert encode_stop(0)[-2:] != encode_stop(1)[-2:]
