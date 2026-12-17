"""Client TCP exécutant des instructions sur le robot."""

import contextlib
import functools
import select
import socket
import threading
from collections.abc import Callable, Iterable
from types import TracebackType
from typing import Self

from robot_core.errors import RobotLinkError
from robot_core.instructions import Instruction, Move, Sleep
from robot_core.protocol import encode_ack, encode_move, encode_stop
from robot_core.settings import Settings

# Écart entre deux envois successifs d'une même commande (répétitions au début).
REPEAT_GAP = 0.05

# Message affiché à l'utilisateur quand le robot n'acquitte pas un message.
ACK_ERROR = (
    "problème lors de la réception du message par le robot "
    "(accusé de réception absent ou incorrect : vérifier la connexion et le firmware du robot)"
)


class RobotClient:
    """Connexion au robot, à utiliser comme gestionnaire de contexte.

    Une commande est envoyée `repeat` fois au début, puis rien pendant sa durée.
    Le robot s'arrête à la fin de la durée grâce à un ordre d'arrêt. Le récepteur
    coupe la connexion après 3 s sans donnée : une commande de plus de 3 s ne peut donc
    pas être arrêtée à temps par ce client (voir CLAUDE.md).

    Chaque message porte un numéro de séquence et attend l'ACK du robot.

    À la sortie du contexte (y compris sur erreur ou Ctrl-C), un ordre d'arrêt est
    envoyé. Positionner `cancel` interrompt l'exécution en cours.
    """

    def __init__(
        self, settings: Settings, cancel: threading.Event | None = None
    ) -> None:
        self._settings = settings
        self._cancel = cancel if cancel is not None else threading.Event()
        self._socket: socket.socket | None = None
        self._seq = 0  # numéro de séquence du prochain message (0 à 255)
        self._robot_moving = False  # vrai tant qu'une trame de mouvement n'a pas été arrêtée
        self._pending_repeat = 1

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    @property
    def is_open(self) -> bool:
        """Vrai si une connexion est ouverte (sans vérifier qu'elle est encore vivante)."""
        return self._socket is not None

    def open(self) -> None:
        """Ouvre la connexion ; sans effet si elle est déjà ouverte."""
        if self._socket is not None:
            return
        self._socket = socket.create_connection(
            (self._settings.host, self._settings.port),
            timeout=self._settings.timeout,
        )

    def close(self) -> None:
        """Envoie un ordre d'arrêt puis ferme la connexion ; sans effet si elle est fermée."""
        if self._socket is None:
            return
        with contextlib.suppress(OSError, RobotLinkError):
            self._send(encode_stop)
        self._socket.close()
        self._socket = None

    def is_alive(self) -> bool:
        """Vrai si la connexion est ouverte et que le récepteur ne l'a pas fermée.

        Le récepteur ferme la connexion après 3 s d'inactivité : le socket devient alors
        lisible avec une fin de flux (`recv` renvoie b""), ce qu'on détecte ici sans envoyer de donnée.
        """
        if self._socket is None:
            return False
        readable, _, _ = select.select([self._socket], [], [], 0)
        if not readable:
            return True
        try:
            return self._socket.recv(1, socket.MSG_PEEK) != b""
        except OSError:
            return False

    def run(
        self,
        instructions: Iterable[Instruction],
        on_step: Callable[[int], None] | None = None,
    ) -> None:
        """Exécute les instructions une à une ; `on_step` reçoit le rang (à partir de 1).

        Deux déplacements enchaînés ne sont pas séparés par un ordre d'arrêt : le second
        remplace le premier. Un arrêt est envoyé à la fin de la série, ou à l'interruption.
        """
        items = list(instructions)
        try:
            for step, instruction in enumerate(items, start=1):
                if self._cancel.is_set():
                    break
                if on_step is not None:
                    on_step(step)
                followed_by_move = step < len(items) and isinstance(items[step], Move)
                self._execute(instruction, followed_by_move)
        except BaseException:
            # Une erreur est déjà en cours : l'arrêt est tenté sans masquer cette erreur.
            with contextlib.suppress(OSError, RobotLinkError):
                self._stop_pending_move()
            raise
        # Sans erreur, un échec de cet arrêt est signalé à l'appelant.
        self._stop_pending_move()

    def _stop_pending_move(self) -> None:
        """Envoie l'arrêt d'un déplacement enchaîné resté ouvert (interruption en cours de série)."""
        if self._robot_moving:
            self._robot_moving = False
            self._send_burst(encode_stop, self._pending_repeat)

    def _execute(self, instruction: Instruction, followed_by_move: bool) -> None:
        match instruction:
            case Move(axis=axis, intensity=intensity, duration=duration, repeat=repeat):
                self._send_burst(functools.partial(encode_move, axis, intensity), repeat)
                self._cancel.wait(duration)
                self._pending_repeat = repeat
                if followed_by_move:
                    self._robot_moving = True
                else:
                    # Arrêt à la fin de la durée : sans lui, le robot garde la dernière trame.
                    self._send_burst(encode_stop, repeat)
            case Sleep(duration=duration):
                self._send_burst(encode_stop, 1)
                self._cancel.wait(duration)

    def _send_burst(self, build: Callable[[int], bytes], count: int) -> None:
        """Envoie `count` messages, espacés de `REPEAT_GAP`, chacun avec son propre numéro."""
        for index in range(count):
            if index:
                self._cancel.wait(REPEAT_GAP)
            self._send(build)

    def _send(self, build: Callable[[int], bytes]) -> None:
        """Envoie un message (`build` reçoit son numéro de séquence) et attend son ACK."""
        if self._socket is None:
            raise RuntimeError("client non connecté : utiliser `with RobotClient(...)`")
        seq = self._seq
        self._seq = (self._seq + 1) % 256
        self._socket.sendall(build(seq))
        self._wait_ack(seq)

    def _wait_ack(self, seq: int) -> None:
        """Lit la réponse du robot et vérifie qu'elle acquitte le message `seq`.

        Délai dépassé, connexion coupée ou réponse incorrecte donnent la même erreur,
        affichée telle quelle à l'utilisateur.
        """
        expected = encode_ack(seq)
        reply = b""
        try:
            while len(reply) < len(expected):
                chunk = self._socket.recv(len(expected) - len(reply))
                if not chunk:
                    raise RobotLinkError(ACK_ERROR)
                reply += chunk
        except OSError as error:
            raise RobotLinkError(ACK_ERROR) from error
        if reply != expected:
            raise RobotLinkError(ACK_ERROR)
