# Intero TP : Conception et simulation de systèmes IoT (Smart City et Smart Grid)

**Module :** Réseaux pour l'IoT (M2 IoT & Cybersécurité, Université d'El Oued)  **Enseignant :** Dr. KHEBBACHE Mohib Eddine
**Étudiant :** Abderrazzak Aiba  **Année :** 2025–2026  **Outil :** Cisco Packet Tracer 9.0.1
**Fichier :** `smart-city-grid.patched.pkt`

## 1. Objectif

Réaliser deux réseaux d'accès IoT (Smart City et Smart Grid), chacun relié au réseau de contrôle par
son propre nuage ISP. Les objets sont pilotés par des contrôleurs programmés (MCU-PT, SBC-PT) et sont
surveillés à distance via l'enregistrement HTTP sur deux serveurs IoT (City IoT Server, Grid IoT
Server) depuis des postes utilisateurs. Tout l'adressage est en IPv6 global unicast manuel au format
EUI-64, avec un préfixe différent par réseau, et seuls des liens GigabitEthernet sont utilisés.

## 2. Topologie

{{Capture d'écran de la topologie Packet Tracer}}

```
[Smart City LAN]                     [Réseau de contrôle]                  [Smart Grid LAN]
Parking-MCU ─┐                       City-IoT-Server ─┐                  ┌─ Grid-MCU, Solar-Panel,
Traffic-SBC ─┤                       Grid-IoT-Server ─┤                  │  Solar-Meter, Wind-Meter,
Webcam ──────┼ City-SW ─ City-R ─ ISP-City ─ CM-City ─ Core-R ─ Ctrl-SW ┤  Wind-Turbine, Battery
Street-Light ┘                                        │   Admin-PC ─────┤        │
                                                      │   Laptop ───────┘     Grid-SW
                                                      └─ CM-Grid ─ ISP-Grid ─ Grid-R ┘
```

| Rôle | Équipements |
|---|---|
| Routage | 3 × routeur 2911 (City-R, Grid-R, Core-R), OSPFv3 zone 0 |
| Commutation | 3 × Catalyst 3650-24PS (tous ports Gigabit) + module AC-POWER-SUPPLY |
| ISP | 2 × Cloud-PT (module PT-CLOUD-NM-1CGE) + 2 × Cable-Modem-PT |
| Contrôle | 2 × Server-PT (service IoT), Admin-PC, Laptop (cartes Gigabit) |
| Smart Parking | Parking-MCU (MCU-PT), 2 × Metal Sensor, 2 × RGB LED (une par place), Old-Car |
| Smart Traffic | Traffic-SBC (SBC-PT), Webcam, Photo Sensor, Street-Light (objet *Light*) |
| Smart Grid | Grid-MCU (MCU-PT), Solar Panel, Wind Turbine, 2 × Power Meter, Battery |

Choix de conception :

- **Gigabit partout :** les cartes FastEthernet ou Wi-Fi d'origine des serveurs, PC, portable, MCU,
  SBC et objets sont remplacées par des modules Gigabit (`PT-HOST-NM-1CGE`, `PT-LAPTOP-NM-1CGE`,
  `PT-IOT-NM-1CGE`).
- **Nuage ISP + modem câble :** dans Packet Tracer, un Cloud-PT ne relie pas deux ports Ethernet
  entre eux. Il relie un port Ethernet à un port DSL (Modem) ou câble (Coaxial). Chaque ISP est donc
  modélisé comme dans la réalité : routeur IoT → Cloud-PT (GigabitEthernet8) → réseau câble (Coaxial7)
  → modem câble → Core-R. Les deux interfaces des routeurs restent GigabitEthernet ; seul le
  tronçon coaxial/modem, imposé par Packet Tracer, n'est pas Gigabit.
- **Lampe pilotée :** l'objet *Street Lamp* de PT décide seul (capteurs internes) et n'accepte aucune
  commande. Pour que le contrôleur commande l'éclairage, comme le demande l'énoncé, j'utilise l'objet
  *Light* (Off / Dim / On), nommé Street-Light.
- **Détection de voiture par image :** la Webcam est allumée par le SBC. Une voiture est
  « vue » quand un véhicule se trouve dans le champ de la caméra, c'est-à-dire la zone de l'espace de
  travail devant la Webcam.
- **Détection métallique :** le Metal Sensor mesure la propriété `ALLOY` des objets proches. La
  carrosserie de la voiture reçoit donc la propriété `ALLOY = 80`.

## 3. Plan d'adressage (IPv6, EUI-64)

| Réseau | Préfixe |
|---|---|
| Smart City LAN | 2001:DB8:C1::/64 |
| Smart Grid LAN | 2001:DB8:A1::/64 |
| Réseau de contrôle | 2001:DB8:F1::/64 |
| Lien ISP City (City-R ↔ Core-R) | 2001:DB8:E1::/64 |
| Lien ISP Grid (Grid-R ↔ Core-R) | 2001:DB8:E2::/64 |

### Format EUI-64

L'identifiant d'interface (64 bits) est construit à partir de l'adresse MAC (48 bits) :

1. Couper la MAC en deux : `000A.F3 | 91.351D`.
2. Insérer `FFFE` au milieu : `000A:F3FF:FE91:351D`.
3. Inverser le 7e bit (bit U/L) du premier octet : `00` → `02`.

Par exemple, pour Admin-PC, la MAC `000A.F391.351D` donne l'identifiant `020A:F3FF:FE91:351D` et
l'adresse `2001:DB8:F1:0:20A:F3FF:FE91:351D/64`. Les routeurs utilisent
`ipv6 address <préfixe>/64 eui-64`. Les hôtes reçoivent la même construction, en adresse manuelle.

Remarque : dans Packet Tracer, une adresse link-local fixée à la main (par exemple `FE80::1`)
remplace aussi l'identifiant de l'adresse globale `eui-64` (on obtient `2001:DB8:C1::1`, qui n'est
plus EUI-64). Les routeurs gardent donc leur link-local EUI-64, et la passerelle de chaque hôte est
la link-local EUI-64 de l'interface du routeur.

| Équipement | Interface | Adresse IPv6 globale (/64) | Passerelle |
|---|---|---|---|
| Core-R | G0/0 (ISP City) | 2001:DB8:E1:0:209:7CFF:FE04:A401 | – |
| Core-R | G0/1 (ISP Grid) | 2001:DB8:E2:0:209:7CFF:FE04:A402 | – |
| Core-R | G0/2 (contrôle) | 2001:DB8:F1:0:209:7CFF:FE04:A403 | – |
| City-R | G0/0 (City LAN) | 2001:DB8:C1:0:260:5CFF:FEA8:6601 | – |
| City-R | G0/1 (ISP City) | 2001:DB8:E1:0:260:5CFF:FEA8:6602 | – |
| Grid-R | G0/0 (Grid LAN) | 2001:DB8:A1:0:290:2BFF:FE89:4001 | – |
| Grid-R | G0/1 (ISP Grid) | 2001:DB8:E2:0:290:2BFF:FE89:4002 | – |
| City-IoT-Server | G0 | 2001:DB8:F1:0:230:A3FF:FE1D:715C | FE80::209:7CFF:FE04:A403 |
| Grid-IoT-Server | G0 | 2001:DB8:F1:0:201:97FF:FE2A:B191 | FE80::209:7CFF:FE04:A403 |
| Admin-PC | G0 | 2001:DB8:F1:0:20A:F3FF:FE91:351D | FE80::209:7CFF:FE04:A403 |
| Laptop | G0 | 2001:DB8:F1:0:240:BFF:FE58:408 | FE80::209:7CFF:FE04:A403 |
| Parking-MCU | G0 | 2001:DB8:C1:0:290:CFF:FEAA:866B | FE80::260:5CFF:FEA8:6601 |
| Traffic-SBC | G3 | 2001:DB8:C1:0:210:11FF:FEE3:98E1 | FE80::260:5CFF:FEA8:6601 |
| Webcam | G3 | 2001:DB8:C1:0:202:16FF:FE74:4814 | FE80::260:5CFF:FEA8:6601 |
| Street-Light | G0 | 2001:DB8:C1:0:250:FFF:FE61:3A57 | FE80::260:5CFF:FEA8:6601 |
| Grid-MCU | G0 | 2001:DB8:A1:0:201:96FF:FE99:5A22 | FE80::290:2BFF:FE89:4001 |
| Solar-Panel | G0 | 2001:DB8:A1:0:290:2BFF:FEE0:831D | FE80::290:2BFF:FE89:4001 |
| Solar-Meter | G0 | 2001:DB8:A1:0:207:ECFF:FE16:C5BA | FE80::290:2BFF:FE89:4001 |
| Wind-Meter | G0 | 2001:DB8:A1:0:2D0:BCFF:FE2A:9D93 | FE80::290:2BFF:FE89:4001 |
| Wind-Turbine | G0 | 2001:DB8:A1:0:230:F2FF:FEC5:920B | FE80::290:2BFF:FE89:4001 |
| Battery | G0 | 2001:DB8:A1:0:2D0:58FF:FEEE:9C82 | FE80::290:2BFF:FE89:4001 |

## 4. Configuration

### Routeurs (exemple City-R ; Grid-R et Core-R sont identiques avec leurs préfixes)

```
hostname City-R
no ip domain-lookup
ipv6 unicast-routing                  ! active le routage IPv6
ipv6 router ospf 1
 router-id 1.1.1.1                    ! pas d'IPv4 : router-id obligatoire pour OSPFv3
interface GigabitEthernet0/0
 description Smart City LAN
 ipv6 address 2001:DB8:C1::/64 eui-64
 ipv6 ospf 1 area 0
 no shutdown
interface GigabitEthernet0/1
 description ISP-City link
 ipv6 address 2001:DB8:E1::/64 eui-64
 ipv6 ospf 1 area 0
 no shutdown
```

Les router-id sont : City-R 1.1.1.1, Grid-R 2.2.2.2, Core-R 3.3.3.3.

### Nuages ISP

ISP-City et ISP-Grid : onglet *Config > Connections*, connexion **Coaxial7 ↔ GigabitEthernet8**
(type *Cable*). Le modem câble relie le Coaxial7 du nuage à GigabitEthernet0/0 (ISP-City) ou
GigabitEthernet0/1 (ISP-Grid) de Core-R.

### Serveurs IoT et enregistrement

- City-IoT-Server : service IoT activé, compte `city-admin`.
- Grid-IoT-Server : service IoT activé, compte `grid-admin`.
- Chaque objet réseau et chaque contrôleur : *Config > IoT Server = Remote Server*, avec l'adresse
  IPv6 du serveur de son réseau et le compte correspondant.
  - Ville : Parking-MCU, Traffic-SBC, Webcam, Street-Light.
  - Réseau électrique : Grid-MCU, Solar-Panel, Solar-Meter, Wind-Meter, Wind-Turbine, Battery.

Les capteurs sans carte réseau (Metal Sensor, RGB LED, Photo Sensor) sont surveillés à travers leur
contrôleur, qui publie leurs états sur le serveur (`IoEClient.setup` / `reportStates`).

### Câblage IoT (custom I/O) et scripts

| Système | Câblage | Logique du script (Python) |
|---|---|---|
| Smart Parking | Metal-Sensor-1/2 A0 → MCU A0/A1 ; MCU D0/D1 → LED-1 A0 (R) / A1 (V) ; MCU D2/D3 → LED-2 | niveau métal > 50 → place occupée → LED rouge, sinon verte ; publie « Space 1/2 : Free/Occupied » |
| Smart Traffic | SBC D0 ↔ Webcam D0 ; Photo Sensor D0 → SBC D1 ; SBC D2 → Street-Light D0 | allume la caméra ; lampe ON si voiture dans le champ ET obscurité ; une fois allumée, elle reste allumée tant que la voiture est là (le capteur voit la lumière de la lampe) ; publie « Car detected / Dark / Street light » |
| Smart Grid | Solar → Solar-Meter D0, Wind → Wind-Meter D0 ; Meters D1 → MCU A0/A1 ; MCU D0 → Battery D0 | lit les deux compteurs, charge la batterie depuis la source qui produit le plus (égalité → solaire) ; publie puissances et source |

Les valeurs de puissance des objets PT sont sur une échelle logarithmique :
`W = 1.0749^niveau`, avec `niveau = analogRead × 255 / 1023`. Le contrôleur compare donc les niveaux,
qui ont le même ordre que les puissances. Scripts complets : annexe (`parking.py`, `traffic.py`,
`grid.py`).

## 5. Vérification

| Test | Commande / action | Résultat attendu | Résultat obtenu |
|---|---|---|---|
| Voisinage OSPFv3 | `show ipv6 ospf neighbor` (Core-R) | 1.1.1.1 et 2.2.2.2 en FULL | FULL/BDR sur G0/0 et G0/1 |
| Routes | `show ipv6 route ospf` (Core-R) | C1 et A1 appris par OSPF | `O 2001:DB8:A1::/64`, `O 2001:DB8:C1::/64` |
| EUI-64 | `ipconfig` (Admin-PC) | ID d'interface issu de la MAC | `2001:DB8:F1:0:20A:F3FF:FE91:351D` |
| Connectivité | `ping` IPv6 depuis Admin-PC vers 16 cibles (3 routeurs, 2 serveurs, Laptop, 3 contrôleurs, 7 objets) | 100 % | 16/16, 3 réponses sur 3 chacun |
| Enregistrement | liste des objets sur chaque serveur IoT | 4 objets ville, 6 objets réseau électrique | 10/10 enregistrés |
| Parking | voiture déplacée sur la place 1 puis retirée | LED-1 rouge puis verte | « Parking spaces: 1,0 » → « 0,0 » ; LED rouge → verte |
| Traffic | voiture dans le champ de la Webcam, nuit | lampe ON puis OFF au départ | « Car: Old-Car, dark: True → street light ON », puis OFF |
| Grid | variation de la production | choix de la meilleure source | « wind 7166 W → battery charged from wind », puis « none » à 0 W |

{{Captures : show ipv6 ospf neighbor, ping, page web du serveur IoT, LED rouge/verte, lampe allumée.}}

Remarque : la production solaire dépend de l'heure simulée (Environment > Sunlight) et la production
éolienne de *Wind Speed*. La nuit, le panneau produit 0 W.

## 6. Problèmes rencontrés et solutions

- Le Cloud-PT ne relie pas Ethernet à Ethernet → limitation de PT → nuage + modem câble (Cable).
- L'adresse globale n'était plus EUI-64 → la link-local manuelle `FE80::1` en change l'identifiant
  dans PT → link-local EUI-64 sur les routeurs, passerelle = link-local du routeur.
- `%OSPFv3-4-NORTRID` → aucune adresse IPv4 → `router-id` configuré à la main.
- La Street Lamp de PT ne peut pas être commandée → objet *Light* commandé par le SBC.
- Le Metal Sensor ne détectait pas la voiture → l'Old Car n'a pas de propriété `ALLOY` → propriété
  `ALLOY = 80` ajoutée à la voiture.
- Retour lumineux sur le Photo Sensor (la lampe éclaire le capteur) → maintien de la lampe tant que
  la voiture reste dans le champ.

## 7. Aspects sécurité

- Comptes distincts par serveur IoT (`city-admin`, `grid-admin`). Les mots de passe de ce TP sont des
  valeurs de laboratoire à changer.
- Faiblesses du modèle : l'enregistrement IoT et l'interface web passent en HTTP non chiffré, et
  OSPFv3 n'est pas authentifié.
- Améliorations pour un déploiement réel :
  - HTTPS sur les serveurs IoT ;
  - authentification OSPFv3 (IPsec) ;
  - ACL IPv6 sur Core-R limitant l'accès aux serveurs IoT aux réseaux IoT et aux postes
    d'administration ;
  - `enable secret`, SSH et `login local` sur les routeurs ;
  - segmentation des objets (VLAN), car un objet compromis ne doit pas atteindre le réseau de
    contrôle librement.

## 8. Conclusion

Le TP montre une architecture IoT complète. Deux réseaux d'accès en IPv6 EUI-64 sont routés par
OSPFv3 à travers deux nuages ISP vers un réseau de contrôle. Les contrôleurs MCU et SBC exécutent la
logique locale (stationnement, éclairage, choix de source d'énergie) et publient l'état des capteurs
sur les serveurs IoT, d'où les postes utilisateurs les surveillent. J'ai aussi appris plusieurs
particularités de Packet Tracer : les nuages ISP, l'interaction link-local/EUI-64 et les propriétés
des objets IoT, qu'il faut connaître pour obtenir une simulation fidèle.
