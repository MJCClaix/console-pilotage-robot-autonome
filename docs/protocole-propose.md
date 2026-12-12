# Protocole WiFi PC ↔ robot

> **Statut : implémenté côté console (`protocol.py`, `client.py`) et côté firmware (`WiFiClient.ino`).**
> Restent à faire : NACK, watchdog de 300 ms, sécurité d'accès (sections 4).

## 1. Ancien format (remplacé)

- TCP, port 80, IP fixe `192.168.1.3`, un seul client à la fois.
- Trame de 12 octets, sans en-tête : 3 entiers 32 bits signés big-endian.
- Aucune réponse. Fermeture de la connexion après 3 s sans données.

## 2. Défauts corrigés

| # | Défaut | Correction |
|---|--------|------------|
| 1 | Pas de délimiteur : un octet perdu décale toutes les trames suivantes | Synchro `AA 55` : le récepteur se resynchronise sur la trame suivante |
| 2 | Aucune validation : une trame corrompue va aux moteurs | CRC-16 sur tout le message |
| 3 | Aucune réponse : le PC ne sait pas si l'ordre est reçu | ACK pour chaque message valide, attendu par le PC |
| 4 | Valeurs en int32 | Valeurs en int16, suffisantes pour la plage de commande |

## 3. Format

Tous les entiers sont **big-endian**. Le CRC-16/CCITT-FALSE (polynôme `0x1021`, initialisation `0xFFFF`) porte sur tous les octets entre la synchro et le CRC.

### 3.1 Déplacement (PC → robot), 12 octets

```
offset  taille  champ
0       2       synchro : AA 55
2       1       destinataire : 52 (seuls les messages portant cet octet sont pour le robot)
3       1       numéro de séquence (0-255, incrémenté à chaque message du PC)
4       2       avant/arrière (int16)
6       2       translation (int16)
8       2       rotation (int16)
10      2       CRC-16 sur les octets 2 à 9
```

Exemple, avant = 100, séquence 7 : `AA 55 | 52 | 07 | 00 64 | 00 00 | 00 00 | CRC16`.

### 3.2 Arrêt

L'arrêt est un déplacement nul : les trois valeurs à zéro. Il n'existe pas de message dédié.

### 3.3 Acquittement (robot → PC), 5 octets

```
offset  taille  champ
0       2       synchro : AA 55
2       1       numéro de séquence du message acquitté
3       2       CRC-16 sur l'octet 2
```

Le PC attend l'ACK qui reprend le numéro de séquence de son message. Sans ACK valide, la commande échoue.

### 3.4 Comportement du récepteur (Arduino)

1. **Synchronisation** : chercher `AA 55`. Si le message qui suit n'est pas valide (destinataire ou CRC faux), avancer d'un octet et chercher à nouveau `AA 55`. Un message invalide n'est jamais exécuté et n'a pas d'ACK.
2. **Exécution** : envoyer les trois valeurs au contrôleur par I2C, puis répondre par l'ACK.

### 3.5 Comportement du client (PC)

- Envoie un déplacement par message, répété `repeat` fois au début d'une commande (voir `docs/cli.md`).
- Après chaque envoi, attend l'ACK de ce numéro de séquence. S'il est absent ou incorrect, la commande échoue (`RobotLinkError`).
- Envoie un déplacement nul à la fin d'une commande et à la sortie, y compris sur erreur ou Ctrl-C.

## 4. Non implémenté

- **NACK** : le récepteur n'indique pas pourquoi un message est rejeté. Le PC constate l'absence d'ACK.
- **Watchdog** : si aucun message n'arrive pendant 300 ms, le robot devrait s'arrêter. Ce n'est pas encore fait côté firmware.
- **Sécurité d'accès** : à décider, par ordre de simplicité croissante :
  - sortir le mot de passe WiFi du code source (fichier de configuration non versionné) ;
  - accepter uniquement l'adresse IP du PC de pilotage ;
  - ajouter un jeton partagé en début de connexion.

## 5. Alternatives écartées

- **UDP** : envoi continu sans connexion, adapté avec watchdog, mais impose de gérer pertes et réordonnancements. TCP suffit ici.
- **HTTP/JSON ou WebSocket** : plus lisible, mais plus lourd pour un microcontrôleur, sans bénéfice ici.

## 6. Points à valider

- Comportement du contrôleur I2C quand plus aucune trame n'arrive.
- Plage réelle d'intensité acceptée (±255 supposé).
- Sens exact des trois valeurs (avant/arrière, translation, rotation).
- Le firmware appartient au dépôt `reception-wifi-robot-autonome` : toute modification doit être convenue avec son propriétaire.

## 7. Impact sur la console

Les fichiers `src/robot_core/protocol.py` (encodage) et `src/robot_core/client.py` (attente de l'ACK) sont les seuls concernés. La CLI, les instructions et le langage `.rbs` restent identiques.
