"""Exceptions propres à la console de pilotage."""

from pydantic import ValidationError


class RobotConsoleError(Exception):
    """Erreur de base de la console, affichable telle quelle à l'utilisateur."""


class InstructionError(RobotConsoleError):
    """Instruction invalide (valeur hors limites, format incorrect)."""


class ScriptError(RobotConsoleError):
    """Erreur de syntaxe dans un fichier de script."""


class SettingsError(RobotConsoleError):
    """Réglages de connexion illisibles ou invalides."""


class RobotLinkError(RobotConsoleError):
    """Le robot n'a pas acquitté un message (connexion coupée ou réponse incorrecte)."""


class RobotConnectionError(RobotConsoleError):
    """Le robot est injoignable ou la communication avec lui a échoué."""


def connection_error(host: str, port: int, exc: OSError) -> RobotConnectionError:
    """Traduit une erreur réseau brute en message compréhensible pour l'utilisateur."""
    check = "Vérifiez que le robot est allumé et que ce PC est connecté à son réseau WiFi."
    if isinstance(exc, TimeoutError):
        return RobotConnectionError(
            f"le robot ne répond pas ({host}:{port}), délai dépassé. {check}"
        )
    cause = exc.strerror or str(exc) or type(exc).__name__
    return RobotConnectionError(
        f"communication avec le robot impossible ({host}:{port}) : {cause}. {check}"
    )


def describe_validation_error(error: ValidationError) -> str:
    """Résume une erreur de validation pydantic en une phrase lisible."""
    return "; ".join(
        f"{'.'.join(map(str, detail['loc']))} : {detail['msg']}"
        for detail in error.errors()
    )
