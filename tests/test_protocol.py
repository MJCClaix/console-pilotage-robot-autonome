from robot_core.instructions import Axis
from robot_core.protocol import (
    ACK_SIZE,
    DEVICE,
    FRAME_SIZE,
    crc16,
    encode_ack,
    encode_move,
    encode_move_values,
    encode_stop,
)


def test_crc16_matches_the_standard_check_value() -> None:
    # Valeur de contrôle officielle du CRC-16/CCITT-FALSE.
    assert crc16(b"123456789") == 0x29B1


def test_move_frame_layout() -> None:
    frame = encode_move(Axis.FORWARD, 100, seq=7)
    body = bytes([DEVICE, 7, 0, 100, 0, 0, 0, 0])
    assert frame == b"\xaa\x55" + body + crc16(body).to_bytes(2, "big")
    assert len(frame) == FRAME_SIZE == 12


def test_negative_values_use_twos_complement() -> None:
    assert encode_move(Axis.ROTATION, -5, seq=0)[4:10] == b"\x00\x00\x00\x00\xff\xfb"


def test_move_fills_only_its_axis() -> None:
    assert encode_move(Axis.TRANSLATION, 5, 0)[4:10] == b"\x00\x00\x00\x05\x00\x00"
    assert encode_move(Axis.ROTATION, -5, 0)[4:10] == b"\x00\x00\x00\x00\xff\xfb"


def test_stop_is_a_zero_move() -> None:
    assert encode_stop(3) == encode_move_values(0, 0, 0, 3)


def test_ack_layout() -> None:
    ack = encode_ack(9)
    assert ack[:2] == b"\xaa\x55" and ack[2] == 9
    assert len(ack) == ACK_SIZE == 5


def test_sequence_numbers_change_the_crc() -> None:
    assert encode_stop(0)[-2:] != encode_stop(1)[-2:]
