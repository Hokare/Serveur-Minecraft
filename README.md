# MC Panel

Interface web pour gérer, sous Linux, des serveurs **itzg/minecraft-server** derrière **itzg/mc-router**, avec suivi des performances.

- Créer / démarrer / arrêter / redémarrer / supprimer des serveurs Minecraft (conteneurs Docker)
- Modifier leurs paramètres (type, version, difficulté, MOTD, mémoire, CPU, hostname, variables personnalisées…)
- Console : journal en direct + commandes RCON
- Performances en direct : CPU, RAM, réseau, joueurs, latence (historique 10 min), ressources de l'hôte
- Routeur mc-router : création, routes découvertes automatiquement, journal, routes manuelles
- Docker : version, images, téléchargement/mise à jour des images

## Installation

Prérequis : Linux avec Docker (et le plugin Compose).

```bash
git clone https://github.com/Hokare/Serveur-Minecraft.git && cd Serveur-Minecraft
docker compose up -d --build
```

Ouvre <http://127.0.0.1:8080> depuis le serveur (pour y accéder depuis un autre appareil du réseau, en HTTPS, voir la section
« HTTPS sur le réseau local » plus bas) et connecte-toi avec **admin / admin** (identifiants par défaut). Un bandeau rouge te rappelle de les changer
dans le menu profil tant que c'est le cas. Pour choisir toi-même les identifiants initiaux, mets `PANEL_USER=...` et `PANEL_PASSWORD=...`
dans un fichier `.env` avant le premier lancement.

> Le panel est construit **depuis GitHub** (`main`) : le code doit donc être poussé sur le dépôt.
> Pour construire depuis le dossier local, mets `PANEL_BUILD_CONTEXT=.` dans `.env`.

## HTTPS sur le réseau local

Le panel est servi en **HTTPS** par un conteneur Caddy (`mc-panel-proxy`), de façon à ce que ton mot de passe ne circule jamais en clair,
et il n'accepte que les connexions venant d'adresses privées (192.168.x.x, 10.x.x.x, 172.16-31.x.x) : même si le port était redirigé
par erreur depuis ta box, un accès depuis Internet est refusé.

1. Dans `.env`, indique l'adresse avec laquelle tu ouvriras le panel — le plus simple est l'IP du serveur sur ton réseau :
   ```
   PANEL_HOSTNAME=192.168.1.50
   ```
   (un nom comme `panel.local` marche aussi, à condition que ton PC sache le résoudre : fichier `hosts` ou DNS de la box.)
2. `docker compose up -d --build`, puis ouvre **https://192.168.1.50** (ou `https://<PANEL_HOSTNAME>`).
3. Le navigateur affiche un avertissement : le certificat est signé par une autorité locale créée sur ton serveur, pas par une autorité
   publique. Pour le faire disparaître, installe cette autorité sur ton PC (une seule fois) :
   ```bash
   docker cp mc-panel-proxy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
   ```
   puis importe `caddy-root.crt` comme autorité de certification racine de confiance (Windows : double-clic → « Installer le certificat »
   → « Autorités de certification racines de confiance » ; Firefox : Paramètres → Certificats → Autorités). Sinon, accepte l'exception :
   la connexion reste chiffrée.
4. Ne redirige **jamais** le port 443 de ta box vers le serveur.

Variables facultatives : `PANEL_HTTPS_PORT` (port d'écoute, 443 par défaut ; mets `8443` si 443 est déjà pris, l'adresse devient
`https://IP:8443`) et `PANEL_BIND` (n'écouter que sur l'IP locale du serveur). Le port `127.0.0.1:8080` en HTTP reste ouvert,
mais seulement depuis le serveur lui-même (secours, tunnel SSH).

## Importer un serveur existant

Onglet Serveurs → **Importer un serveur**, trois sources :

- **Depuis mon PC** : un dossier de serveur (ou de monde) ou une archive `.zip` / `.tar.gz`. Les fichiers sont copiés dans un
  nouveau volume `mc-data-<nom>`. Limite : `PANEL_MAX_IMPORT_MB` (8192 Mo par défaut) ; il faut de la place libre sur le disque.
- **Dossier du serveur** : choisis un dossier déjà présent sur la machine (sous `/home`, `/srv`, `/opt`, `/root`, `/mnt`, `/media`
  ou `/var/lib/docker/volumes`) ; le serveur l'utilise directement.
- **Conteneurs Docker** : liste les conteneurs `itzg/minecraft-server` créés hors du panel. Leur dossier ou volume
`/data` et leurs réglages (type, version détectée, mémoire, port, limites, hostname) sont repris. L'ancien conteneur est arrêté,
son redémarrage automatique désactivé, puis renommé `…-avant-import` ; supprime-le (`docker rm`) quand tu as vérifié le nouveau.
Les autres montages et ports (RCON, plugins vocaux…) ne sont pas repris. Si l'ancien serveur est géré par docker compose,
retire-le de ce fichier. Les données importées ne sont jamais effacées par le bouton « Supprimer ».

## Synchronisation avec le serveur

Toutes les 30 s (et aussitôt après `/op`, `/deop`, `/whitelist` ou l'enregistrement d'un fichier dans l'explorateur), le panel
reprend dans les paramètres ce qui a changé sur un serveur démarré :
- `LATEST` est remplacé par la version réellement installée (le serveur ne changera donc plus de version tout seul) ;
- pour un modpack, le type de serveur utilisé (Forge, NeoForge, Fabric…) et sa version sont affichés à côté de l'état ;
- `server.properties` (MOTD, difficulté, mode, joueurs max, PvP…), `ops.json` et `whitelist.json` modifiés hors du panel.

Ces mises à jour sont gardées dans le volume du panel (`/data/specs`), sans redémarrer le serveur ; elles sont appliquées
au conteneur au prochain « Appliquer ». Limites : un serveur arrêté n'est pas synchronisé, et les réglages que le jeu ne
garde pas dans ces fichiers (ex. `/difficulty`, enregistré dans le monde) ne sont pas repris.

## Sauvegardes et changements risqués

- Onglet **Sauvegardes** d'un serveur : créer, télécharger, restaurer, supprimer. Une sauvegarde est une archive `.tar.gz`
  du dossier de données (sans `logs`, `cache`, `crash-reports`), stockée dans le volume du panel (`/data/backups/<serveur>/`).
  Le serveur peut rester allumé : le panel suspend l'écriture du monde (`save-off` / `save-all flush`) pendant l'archivage.
- **Restaurer** remplace tout le contenu du serveur par la sauvegarde ; une sauvegarde « avant restauration » est créée d'abord,
  et l'archive est testée avant d'effacer quoi que ce soit.
- Modifier le **type** ou la **version** d'un serveur existant affiche un avertissement et propose une sauvegarde automatique
  avant d'appliquer (baisser la version est signalé comme risque élevé).
- Les sauvegardes sont sur le **même disque** que les serveurs : télécharge les importantes.

## Explorateur de fichiers

Icône **Fichiers** du rail : la liste des serveurs (ordre alphabétique) s'affiche sur le côté ; un clic ouvre le dossier `/data`
du serveur. Tu peux naviguer, ouvrir et modifier les fichiers texte (1 Mo max, Ctrl+S pour enregistrer), créer fichiers et dossiers,
envoyer des fichiers (bouton ou glisser-déposer), télécharger, renommer et supprimer. Ça marche serveur allumé ou arrêté.
Attention : `server.properties` est régénéré au démarrage depuis les paramètres du serveur, et un fichier supprimé ne se récupère pas
(fais une sauvegarde avant les gros changements).

## Modpacks CurseForge

Dans les paramètres d'un serveur, choisis le type **Modpack CurseForge**, puis colle le lien de la page du modpack
(ex. `https://www.curseforge.com/minecraft/modpacks/all-the-mods-9`) ou son nom. L'image installe le modpack et ses mods
au démarrage (variables `TYPE=AUTO_CURSEFORGE`, `CF_PAGE_URL` / `CF_SLUG`, `CF_FILE_ID` optionnel).
Aucune clé n'est nécessaire avec l'image par défaut (une clé CurseForge y est intégrée) ; une clé personnelle
(console.curseforge.com, bouton « Configurer ») n'est requise qu'avec une image `java8`. Prévois 6 à 8 Go de mémoire ; certains mods
interdits de téléchargement automatique doivent être ajoutés à la main (le journal du serveur indique lesquels).

Les **modpacks Modrinth** fonctionnent de la même façon (type **Modpack Modrinth**, variables `MODRINTH_MODPACK` et
`MODRINTH_VERSION`), sans aucune clé.

## Mods et plugins

Onglet **Mods / Plugins** : envoi de fichiers `.jar` (128 Mo max, variable `PANEL_MAX_UPLOAD_MB`), liste et suppression.
Le dossier est `plugins/` pour Paper/Purpur/Spigot/Folia, `mods/` pour Fabric/Forge/NeoForge/Quilt. Redémarre ensuite le serveur.

## Profil : compte et mise à jour

Clique sur le cercle **MC** en bas à gauche :

- **Compte** : change le nom d'utilisateur et/ou le mot de passe (le mot de passe actuel est demandé).
  Ils sont stockés hachés dans le volume `mc-panel-data`. Après le changement, le navigateur te redemande de te connecter.
  Si tu perds le mot de passe : `docker compose down -v` n'est **pas** nécessaire, supprime juste `auth.json` :
  `docker exec mc-panel rm /data/auth.json && docker restart mc-panel` (les identifiants reviennent à `admin` / `admin`, ou à `PANEL_USER` / `PANEL_PASSWORD` s'ils sont définis).
- **Logiciel** : compare la version installée au dernier commit GitHub. « Mettre à jour » lance un conteneur
  temporaire `mc-panel-updater` qui reconstruit le panel puis le recrée ; la page se recharge toute seule.
  Tes serveurs Minecraft et le routeur ne sont pas touchés.
  La mise à jour automatique n'est disponible que si le panel a été lancé avec le `docker-compose.yml` fourni.

Sans Docker, pour développer :

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
PANEL_PASSWORD=dev python -m app        # http://127.0.0.1:8080 (données dans ./data)
```

## Fonctionnement

- Les serveurs sont des conteneurs `mc-<nom>` sur le réseau Docker `mc-net`, avec un volume `mc-data-<nom>` monté sur `/data`.
- La configuration d'un serveur est stockée dans un label du conteneur : pas de base de données.
- **Modifier un paramètre** recrée le conteneur à l'identique (le monde est conservé) et le redémarre s'il tournait : Docker ne permet pas de changer l'environnement à chaud. Si la recréation échoue, l'ancien conteneur est restauré.
- **mc-router** découvre les serveurs via les labels `mc-router.host` (champ « Hostname(s) » d'un serveur) grâce au socket Docker. Les joueurs se connectent tous sur le port 25565 avec le hostname voulu, ex. `survie.exemple.com`.
- Les joueurs et la latence viennent d'un ping Minecraft (Server List Ping) ; CPU/RAM/réseau viennent de l'API stats de Docker.
- **EULA** : un serveur n'est créé que si tu acceptes l'[EULA de Minecraft](https://www.minecraft.net/en-us/eula).

## Sécurité

Le panel pilote Docker : y accéder équivaut à être root sur la machine.

- L'authentification (HTTP Basic) est toujours active : sans `PANEL_PASSWORD`, les identifiants par défaut sont `admin` / `admin`. **Change-les dès la première connexion** : le panel pilote Docker,
donc quiconque l'atteint avec ces identifiants contrôle ta machine. Ne l'expose jamais sur Internet tant qu'ils n'ont pas changé.
- Le port est publié sur `127.0.0.1` uniquement. Pour un accès distant, place-le derrière un reverse proxy **HTTPS** (Caddy, Traefik, nginx) ou un tunnel SSH : `ssh -L 8080:127.0.0.1:8080 serveur`.
- Les requêtes d'écriture exigent l'en-tête `X-Requested-With` (anti-CSRF).
- Redirige le port 25565 (routeur) sur ta box, jamais le port 8080.

## Limites connues / pistes

- Le TPS/MSPT n'est pas mesuré (dépend du type de serveur, ex. `/tps` sur Paper).
- Pas encore d'explorateur de fichiers (server.properties, plugins, sauvegardes) ni de sauvegardes planifiées.
- mc-router peut aussi démarrer/arrêter automatiquement les serveurs selon les connexions (auto-scale) : non exposé pour l'instant.
- Le fonctionnement avec un vrai démon Docker n'a pas pu être testé de bout en bout pendant le développement (poste Windows sans Docker actif) : seules la logique (tests unitaires) et l'interface (backend simulé) ont été vérifiées. Fais un premier essai sur une machine Linux avec un serveur de test.
