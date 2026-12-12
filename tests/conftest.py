import socket
import threading
import time
from collections.abc import Callable, Iterator

import pytest

from robot_web.controller import RobotController
from robot_core.protocol import FRAME_SIZE, encode_ack
from robot_core.settings import Settings

# Un déplacement nul sur les trois axes : c'est l'arrêt du robot.
STOP_PAYLOAD = bytes(6)


class FakeRobot:
    """Faux récepteur TCP local : enregistre les messages reçus et répond par un ACK."""

    def __init__(self) -> None:
        self.messages: list[bytes] = []  # messages complets, dans l'ordre de réception
        self.connections = 0  # nombre de connexions reçues
        self._server = socket.create_server(("127.0.0.1", 0))
        self._server.settimeout(0.1)
        self._stopped = threading.Event()
        self.port: int = self._server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def settings(self) -> Settings:
        return Settings(host="127.0.0.1", port=self.port)

    def frames(self) -> list[bytes]:
        return list(self.messages)

    def payloads(self) -> list[bytes]:
        """Charge utile (les trois int16) de chaque message reçu."""
        return [message[4:10] for message in self.messages]

    def close(self) -> None:
        self._stopped.set()
        self._server.close()

    def _serve(self) -> None:
        while not self._stopped.is_set():
            try:
                connection, _ = self._server.accept()
                self.connections += 1
            except TimeoutError:
                continue
            except OSError:
                return
            threading.Thread(target=self._drain, args=(connection,), daemon=True).start()

    def _drain(self, connection: socket.socket) -> None:
        pending = b""
        with connection:
            while chunk := connection.recv(1024):
                pending += chunk
                while len(pending) >= FRAME_SIZE:
                    message, pending = pending[:FRAME_SIZE], pending[FRAME_SIZE:]
                    self.messages.append(message)
                    connection.sendall(encode_ack(message[3]))


@pytest.fixture
def robot() -> Iterator[FakeRobot]:
    fake = FakeRobot()
    yield fake
    fake.close()


@pytest.fixture
def controller(robot: FakeRobot) -> RobotController:
    return RobotController(settings_loader=robot.settings)


def wait_until(condition: Callable[[], bool], timeout: float = 3.0) -> bool:
    """Attend qu'une condition devienne vraie ; renvoie son état final."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()
