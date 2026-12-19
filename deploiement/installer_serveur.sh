#!/usr/bin/env bash
# Installe insta-sender en mode distant sur un serveur Ubuntu 24.04 neuf.
#
# A RELIRE avant de l'executer : il touche au pare-feu et a la configuration SSH.
# A lancer en root, une fois la cle SSH de l'administrateur posee dans
# /root/.ssh/authorized_keys (sinon il refuse de couper la connexion par mot de passe) :
#
#   sudo bash deploiement/installer_serveur.sh insta.exemple.fr git@github.com:BilouKass/insta-sender.git
#
# Le depot est prive : avec une URL git@..., le premier passage cree la cle de
# deploiement de l'utilisateur `insta`, l'affiche et s'arrete ; l'ajouter sur GitHub
# (Settings > Deploy keys, lecture seule), puis relancer la meme commande.
#
# Ce qu'il fait, dans l'ordre (chaque etape se rejoue sans dommage) :
#   1. paquets : git, ufw, caddy (depot officiel), unattended-upgrades ;
#   2. pare-feu : entrant refuse sauf 22, 80, 443 ;
#   3. SSH : cle seulement, pas de root par mot de passe ;
#   4. utilisateur `insta` sans mot de passe, linger (ses services tournent sans session),
#      uv, le depot clone dans ~insta/insta-sender, l'environnement installe ;
#   5. services utilisateur insta-api et le modele insta-organisateur@ ;
#   6. Caddy sur le domaine (HTTPS Let's Encrypt automatique).
# Il ne cree ni le .env ni le premier admin : voir la fin, et
# documentation/exploitation/mode_distant.md.

set -euo pipefail

DOMAINE="${1:?usage : installer_serveur.sh <domaine> <url du depot>}"
DEPOT="${2:?usage : installer_serveur.sh <domaine> <url du depot>}"
COMPTE=insta
MAISON="/home/${COMPTE}"

[[ $EUID -eq 0 ]] || { echo "a lancer en root (sudo)" >&2; exit 1; }
[[ "$DOMAINE" =~ ^[a-z0-9.-]+\.[a-z]{2,}$ ]] || { echo "domaine impropre : $DOMAINE" >&2; exit 1; }

echo "== 1. paquets"
apt-get update -q
apt-get install -y -q git ufw curl gpg debian-keyring debian-archive-keyring \
  apt-transport-https unattended-upgrades ffmpeg
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q && apt-get install -y -q caddy
fi

echo "== 2. pare-feu"
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

echo "== 3. SSH par cle seulement"
if [[ -s /root/.ssh/authorized_keys ]] || compgen -G "/home/*/.ssh/authorized_keys" >/dev/null; then
  cat > /etc/ssh/sshd_config.d/10-insta.conf <<'FIN'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
FIN
  sshd -t && systemctl reload ssh
else
  echo "   AUCUNE cle SSH autorisee trouvee : connexion par mot de passe laissee ouverte." >&2
fi

echo "== 4. utilisateur ${COMPTE}, uv, depot"
id "$COMPTE" >/dev/null 2>&1 || adduser --disabled-password --gecos "" "$COMPTE"
loginctl enable-linger "$COMPTE"
if [[ "$DEPOT" == git@* ]]; then
  # Cle de deploiement : lecture seule, propre a ce serveur, jamais une cle personnelle.
  sudo -iu "$COMPTE" bash -euo pipefail <<'FIN'
mkdir -p -m 700 ~/.ssh
[[ -f ~/.ssh/id_ed25519_depot ]] \
  || ssh-keygen -q -t ed25519 -N "" -C "insta-sender deploiement" -f ~/.ssh/id_ed25519_depot
grep -q id_ed25519_depot ~/.ssh/config 2>/dev/null || {
  printf 'Host github.com\n  IdentityFile ~/.ssh/id_ed25519_depot\n  IdentitiesOnly yes\n  StrictHostKeyChecking accept-new\n' >> ~/.ssh/config
  chmod 600 ~/.ssh/config
}
FIN
  if ! sudo -iu "$COMPTE" git ls-remote "$DEPOT" >/dev/null 2>&1; then
    echo
    echo "Le depot refuse la cle de deploiement de ${COMPTE}. L'ajouter sur GitHub"
    echo "(Settings > Deploy keys > Add deploy key, sans droit d'ecriture), puis relancer :"
    echo
    cat "${MAISON}/.ssh/id_ed25519_depot.pub"
    exit 2
  fi
fi
sudo -iu "$COMPTE" bash -euo pipefail <<FIN
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="\$HOME/.local/bin:\$PATH"
[[ -d insta-sender/.git ]] || git clone "$DEPOT" insta-sender
cd insta-sender
git pull --ff-only
uv sync --frozen --extra api --extra appareil
mkdir -p donnees ~/.config/systemd/user
chmod 700 donnees
cp deploiement/systemd/*.service deploiement/systemd/*.timer ~/.config/systemd/user/
FIN

echo "== 5. services utilisateur"
sudo -iu "$COMPTE" XDG_RUNTIME_DIR="/run/user/$(id -u "$COMPTE")" systemctl --user daemon-reload
# La verification journaliere du statut des comptes : sans cle ALI, elle echoue et le dit.
sudo -iu "$COMPTE" XDG_RUNTIME_DIR="/run/user/$(id -u "$COMPTE")" \
  systemctl --user enable --now insta-verification.timer

echo "== 6. Caddy"
install -m 644 "${MAISON}/insta-sender/deploiement/Caddyfile" /etc/caddy/Caddyfile
if grep -q "^INSTA_DOMAINE=" /etc/default/caddy 2>/dev/null; then
  sed -i "s/^INSTA_DOMAINE=.*/INSTA_DOMAINE=${DOMAINE}/" /etc/default/caddy
else
  echo "INSTA_DOMAINE=${DOMAINE}" >> /etc/default/caddy
fi
mkdir -p /etc/systemd/system/caddy.service.d /var/log/caddy
chown caddy:caddy /var/log/caddy
cat > /etc/systemd/system/caddy.service.d/insta.conf <<'FIN'
[Service]
EnvironmentFile=/etc/default/caddy
FIN
systemctl daemon-reload
# Valider sous l'utilisateur caddy : en root, `validate` creerait le journal
# /var/log/caddy/insta.log a root (600), et le service ne pourrait plus l'ouvrir.
# Le chown d'abord repare un journal deja cree a root par une version precedente.
chown -R caddy:caddy /var/log/caddy
runuser -u caddy -- env INSTA_DOMAINE="$DOMAINE" \
  caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl enable caddy
systemctl restart caddy

cat <<FIN

Reste a faire, en tant que ${COMPTE} (sudo -iu ${COMPTE}) :
  cd insta-sender
  cp deploiement/env.distant.exemple .env && chmod 600 .env && nano .env
  .venv/bin/insta utilisateur ajouter <vous> --role admin --cle '<contenu de votre id_ed25519.pub>'
  systemctl --user enable --now insta-api
  curl -s https://${DOMAINE}/sante
FIN
