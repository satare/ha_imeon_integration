# Changelog

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versions
[SemVer](https://semver.org/lang/fr/).

## [0.1.2] - 2026-12-18

### Corrigé
- Ne ferme plus elle-même la session HTTP créée par Home Assistant (avertissement
  « closes the Home Assistant aiohttp session ») : HA la détache au déchargement
  de l'entrée ; le formulaire de configuration détache la sienne.

## [0.1.1] - 2026-12-18

### Sécurité
- Diagnostics : l'adresse IP locale (`state_ethernet`), les informations Wi-Fi
  et les numéros de série/références de la batterie et du BMS sont désormais
  masqués. Ils apparaissaient en clair dans les réponses brutes.

## [0.1.0] - 2026-12-18

Réécriture complète de l'intégration personnalisée précédente.

### Ajouté
- Domaine `imeon_local`, qui cohabite avec l'intégration officielle
  `imeon_inverter`.
- Réauthentification quand l'onduleur refuse les identifiants.
- Diagnostics téléchargeables : réponses brutes, valeurs mesurées et calculées,
  données sensibles masquées.
- `tools/probe.py` : sonde en lecture seule, hors Home Assistant.
- Tests à 100 % de couverture, typage strict, CI (lint, mypy, pytest, hassfest,
  HACS).

### Corrigé (par rapport à l'ancienne version)
- Import et injection réseau : ils sont désormais mesurés (`state_meter`) au
  lieu d'être déduits d'un bilan qui comptait deux fois la batterie.
- Une lecture en échec rend les capteurs *indisponibles*, au lieu de
  republier les anciennes valeurs.
- Une valeur absente est *inconnue*, et non plus `0`.
- Les erreurs du formulaire sont distinctes : onduleur injoignable,
  identifiants invalides, réponse inattendue.
- La session HTTP est fermée au déchargement.

### Supprimé
- Les 9 capteurs en double (PV ×5, compteur ×4).
- Les libellés faux : la « température air » et la « température composant »
  étaient en réalité les températures de la batterie, et la « limite
  d'injection » était la puissance retrofit.
