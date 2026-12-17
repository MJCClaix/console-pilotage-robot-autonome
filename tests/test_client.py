import socket
import threading
import time

import pytest

from conftest import STOP_PAYLOAD, FakeRobot, wait_until

from robot_core.client import RobotClient
from robot_core.errors import RobotLinkError
from robot_core.instructions import Axis, Move, Sleep
from robot_core.protocol import ACK_SIZE, encode_ack, encode_move
from robot_core.settings import Settings


def test_client_sends_frames_then_stop_frame(robot: FakeRobot) -> None:
    with RobotClient(robot.settings()) as client:
        client.run(
            [Move(axis=Axis.FORWARD, intensity=100, duration=0.05), Sleep(duration=0.05)]
        )
    assert wait_until(lambda: robot.payloads()[-1:] == [STOP_PAYLOAD])
    assert robot.frames()[0] == encode_move(Axis.FORWARD, 100, 0)


def test_cancel_interrupts_a_long_move(robot: FakeRobot) -> None:
    cancel = threading.Event()
    steps: list[int] = []
    threading.Timer(0.2, cancel.set).start()
    with RobotClient(robot.settings(), cancel) as client:
        client.run(
            [Move(axis=Axis.ROTATION, intensity=50, duration=30), Sleep(duration=30)],
            on_step=steps.append,
        )
    assert steps == [1]  # la seconde instruction n'a jamais démarré
    assert wait_until(lambda: robot.payloads()[-1:] == [STOP_PAYLOAD])


def test_wrong_ack_raises_link_error() -> None:
    server = socket.create_server(("127.0.0.1", 0))

    def silent_robot() -> None:
        connection, _ = server.accept()
        with connection:
            connection.recv(1024)
            connection.sendall(bytes(ACK_SIZE))  # réponse qui n'acquitte pas le message

    threading.Thread(target=silent_robot, daemon=True).start()
    settings = Settings(host="127.0.0.1", port=server.getsockname()[1])
    with pytest.raises(RobotLinkError), RobotClient(settings) as client:
        client.run([Move(axis=Axis.FORWARD, intensity=100, duration=0.05)])
    server.close()


def test_silent_robot_raises_user_facing_link_error() -> None:
    server = socket.create_server(("127.0.0.1", 0))

    def mute_robot() -> None:
        connection, _ = server.accept()
        with connection:
            connection.recv(1024)
            time.sleep(1)  # ne répond jamais dans le délai

    threading.Thread(target=mute_robot, daemon=True).start()
    settings = Settings(host="127.0.0.1", port=server.getsockname()[1], timeout=0.2)
    with pytest.raises(RobotLinkError, match="réception du message par le robot"):
        with RobotClient(settings) as client:
            client.run([Move(axis=Axis.FORWARD, intensity=100, duration=0.05)])
    server.close()


def test_missing_ack_of_final_stop_is_not_swallowed() -> None:
    # Le robot acquitte le premier mouvement, mais pas l'arrêt envoyé après l'interruption.
    server = socket.create_server(("127.0.0.1", 0))

    def robot() -> None:
        connection, _ = server.accept()
        with connection:
            connection.recv(1024)
            connection.sendall(encode_ack(0))
            connection.recv(1024)  # reçoit l'arrêt, sans l'acquitter
            time.sleep(1)

    threading.Thread(target=robot, daemon=True).start()
    cancel = threading.Event()
    threading.Timer(0.1, cancel.set).start()
    settings = Settings(host="127.0.0.1", port=server.getsockname()[1], timeout=0.2)
    chained = [Move(axis=Axis.FORWARD, intensity=100, duration=30), Move(axis=Axis.ROTATION, intensity=50, duration=1)]
    with pytest.raises(RobotLinkError), RobotClient(settings, cancel) as client:
        client.run(chained)
    server.close()
