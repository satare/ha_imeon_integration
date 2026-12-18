# Imeon (local, lecture seule) pour Home Assistant

Intégration personnalisée qui lit un onduleur **Imeon** via son interface web
locale (`http://<onduleur>`), **sans jamais rien écrire** : la seule requête
POST est l'authentification, tout le reste est en GET.

Elle utilise le domaine `imeon_local` et cohabite donc avec l'intégration
officielle `imeon_inverter` de Home Assistant sans la remplacer.

## Principes

- **Une grandeur = un capteur**, pas de doublons.
- **Aucune valeur inventée** : une valeur absente ou illisible est *inconnue*,
  jamais `0`.
- **Pas de données périmées** : si une lecture échoue, même partiellement, tous
  les capteurs passent en *indisponible*. Les intégrations de Riemann
  n'accumulent donc pas de kWh fantômes pendant une coupure.
- **Bilan énergétique explicite** : `maison = PV + réseau − batterie`, calculé
  uniquement à partir de mesures.

## Installation

### HACS (dépôt personnalisé)

1. HACS → ⋮ → *Dépôts personnalisés* → `https://github.com/satare/ha_imeon_integration`,
   catégorie *Intégration*.
2. Installer **Imeon (local, read-only)**, puis redémarrer Home Assistant.

### Manuelle

Copier `custom_components/imeon_local/` dans `<config>/custom_components/`,
puis redémarrer Home Assistant.

### Configuration

*Paramètres → Appareils et services → Ajouter une intégration → Imeon (local,
read-only)*, puis saisir l'IP de l'onduleur et les identifiants de son
interface web.

Si l'onduleur refuse un jour les identifiants, Home Assistant propose de les
ressaisir (réauthentification) au lieu d'échouer en silence.

Versions requises : Home Assistant **2026.10** ou plus récent.

## Capteurs

Conventions de signe : **réseau > 0 = import**, **batterie > 0 = charge**.

| Capteur | Unité | Source |
|---|---|---|
| Production solaire | W | `imeon-status.state_pv` |
| Puissance réseau (signée) | W | `imeon-status.state_meter` |
| Puissance importée du réseau | W | réseau si > 0 |
| Puissance injectée sur le réseau | W | −réseau si < 0 |
| État réseau | import / injection / au repos | signe du réseau |
| Consommation maison | W | PV + réseau − batterie |
| Puissance batterie (signée) | W | tension × courant (BMS) |
| Puissance de charge / de décharge batterie | W | partie positive / négative |
| Charge batterie | % | BMS (`bms-soc`), sinon `state_battery` |
| Statut batterie | charge / décharge / repos | signe du courant (seuil 0,1 A) |
| Température batterie | °C | `tmp-bat` |
| *Diagnostic* : tension, courant, températures min/max des cellules | V, A, °C | `data-lithium` |
| *Diagnostic* : puissance du port réseau de l'onduleur | W | `imeon-status.state_grid` |
| *Diagnostic, désactivé par défaut* : puissance retrofit | W | `imeon-status.state_retrofit` |

### ⚠️ Quel champ mesure le réseau ?

L'intégration prend `state_meter` (le compteur au point de raccordement) comme
mesure des échanges avec le réseau. `state_grid` (le port réseau de l'onduleur)
est seulement exposé en diagnostic. Ce choix est fait à un seul endroit du code,
`ImeonData.grid_power` dans `api.py`.

**À valider sur votre installation** avec la sonde ci-dessous :

- une capture la nuit (batterie en décharge) ;
- une capture en plein soleil (batterie en charge ou injection sur le réseau).

Le signe et l'ordre de grandeur de `state_meter` doivent correspondre à ce
qu'affiche le compteur Linky.

## Tableau Énergie

L'API ne fournit que des puissances instantanées. Pour obtenir des kWh,
créer un helper **Intégration – somme de Riemann** pour chacun de ces capteurs :

| Capteur source | Usage dans le tableau Énergie |
|---|---|
| Puissance importée du réseau | Consommation du réseau |
| Puissance injectée sur le réseau | Retour vers le réseau |
| Production solaire | Production solaire |
| Puissance de charge batterie | Énergie entrant dans la batterie |
| Puissance de décharge batterie | Énergie sortant de la batterie |

Pour chaque helper, régler :

- méthode **gauche** (*left*) : la plus juste pour des mesures échantillonnées
  qui varient par paliers ;
- préfixe **k** ;
- unité de temps **heures**.

## Diagnostic et sonde

- **Diagnostics HA** (page de l'appareil → *Télécharger les diagnostics*) :
  ils contiennent les réponses JSON brutes, les valeurs mesurées et les valeurs
  calculées. Les identifiants, l'hôte et le numéro de série sont masqués.
- **Sonde hors Home Assistant**, qui n'a besoin que d'`aiohttp` :

  ```bash
  export IMEON_HOST=192.168.1.50 IMEON_USER=... IMEON_PASSWORD=...
  python tools/probe.py --samples 5 --interval 10 > capture.json
  ```

  Les identifiants passent par des variables d'environnement, jamais par la
  ligne de commande. Le numéro de série est masqué dans la sortie.

## Sécurité

- L'interface web de l'onduleur ne parle que **HTTP**, donc les identifiants
  circulent en clair sur le réseau local. Gardez l'onduleur sur un réseau
  isolé (VLAN IoT) et utilisez un compte dédié s'il est possible d'en créer
  un.
- Les identifiants sont stockés dans l'entrée de configuration de Home
  Assistant (`.storage/core.config_entries`), comme pour toute intégration.
  Ils ne sont jamais écrits dans les logs ni dans les diagnostics.

## Développement

```bash
uv sync --group dev
uv run ruff format . && uv run ruff check .
uv run mypy
uv run pytest --cov        # couverture exigée : 100 %
```

`custom_components/imeon_local/api.py` ne dépend pas de Home Assistant.
Toute la logique de lecture et de calcul y est, et peut être testée
isolément. Les jeux de données de test (`tests/fixtures/`) sont synthétiques :
il est préférable de les compléter avec de vraies captures de la sonde, en
masquant le numéro de série.

## Licence

Apache-2.0, voir [LICENSE](LICENSE).
