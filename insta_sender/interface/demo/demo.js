// Page de demonstration de l'API insta-sender.
//
// Tout passe par api(methode, gabarit, options), avec un gabarit de route
// litteral : tests/test_demo.py verifie que chaque route appelee existe. Rien
// de ce qui vient du serveur n'est insere comme HTML : textContent partout.
"use strict";

const etat = {
  version: null,        // dernier ETag recu, guillemets compris
  document: null,       // le fichier de regles en JSON
  lot: [],              // operations en attente
  journal: [],
  sondage: null,        // minuterie du suivi de simulation
};

// ---------------------------------------------------------------------------
// Outils DOM
// ---------------------------------------------------------------------------

function el(balise, attributs = {}, ...enfants) {
  const noeud = document.createElement(balise);
  for (const [cle, valeur] of Object.entries(attributs)) {
    if (valeur === null || valeur === undefined || valeur === false) continue;
    if (cle === "class") noeud.className = valeur;
    else if (cle.startsWith("on")) noeud.addEventListener(cle.slice(2), valeur);
    else noeud.setAttribute(cle, valeur === true ? "" : String(valeur));
  }
  for (const enfant of enfants.flat()) {
    if (enfant === null || enfant === undefined || enfant === false) continue;
    noeud.append(enfant instanceof Node ? enfant : document.createTextNode(String(enfant)));
  }
  return noeud;
}

const $ = (selecteur) => document.querySelector(selecteur);
const remplir = (noeud, ...enfants) => noeud.replaceChildren(...enfants.flat().filter((e) => e != null && e !== false));
const sansGuillemets = (etag) => (etag || "").replace(/^W\//, "").replace(/"/g, "");
const formaterNombre = (n, chiffres = 2) =>
  n === null || n === undefined ? "—" : Number(n).toLocaleString("fr-FR", { maximumFractionDigits: chiffres });

function jsonLisible(valeur) {
  const texte = JSON.stringify(valeur, null, 2);
  return texte.length > 20000 ? texte.slice(0, 20000) + "\n… tronqué" : texte;
}

async function avecAttente(bouton, travail) {
  const boutons = bouton ? [bouton] : [];
  boutons.forEach((b) => (b.disabled = true));
  try {
    return await travail();
  } finally {
    boutons.forEach((b) => (b.disabled = false));
  }
}

// ---------------------------------------------------------------------------
// Appels a l'API et journal
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Session du mode distant (2026-11-15) : jeton de 30 minutes, garde pour
// l'onglet seulement ; en mode local, le serveur n'en demande pas.
// ---------------------------------------------------------------------------

const session = { jeton: null, nom: null, role: null };

function lireSession() {
  try {
    Object.assign(session, JSON.parse(sessionStorage.getItem("insta-session") || "{}"));
  } catch (_erreur) { /* stockage indisponible : on se reconnectera */ }
  afficherSession();
}

function garderSession(donnees) {
  Object.assign(session, { jeton: donnees.jeton, nom: donnees.nom, role: donnees.role });
  try {
    sessionStorage.setItem("insta-session", JSON.stringify(session));
  } catch (_erreur) { /* le jeton vit alors jusqu'au rechargement */ }
  afficherSession();
}

function oublierSession() {
  Object.assign(session, { jeton: null, nom: null, role: null });
  try { sessionStorage.removeItem("insta-session"); } catch (_erreur) { /* rien */ }
  afficherSession();
}

function afficherSession() {
  $("#session").hidden = !session.jeton;
  $("#session-nom").textContent = session.jeton ? `${session.nom} · ${session.role}` : "";
}

function demanderConnexion(invitation = null) {
  arreterFlux();
  document.body.classList.add("deconnecte");
  $("#connexion").hidden = false;
  $("#connexion-passkey").hidden = Boolean(invitation);
  $("#invitation").hidden = !invitation;
}

function finirConnexion(donnees) {
  garderSession(donnees);
  document.body.classList.remove("deconnecte");
  $("#connexion").hidden = true;
  remplir($("#connexion-resultat"));
  chargerEtat();
}

const versOctets = (b64url) =>
  Uint8Array.from(atob(b64url.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(b64url.length / 4) * 4, "=")), (c) => c.charCodeAt(0));
const versB64url = (tampon) =>
  btoa(String.fromCharCode(...new Uint8Array(tampon))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

async function connecterParPasskey(bouton) {
  if (!window.PublicKeyCredential) {
    remplir($("#connexion-resultat"), message("erreur", "Ce navigateur ne connaît pas les passkeys (WebAuthn)."));
    return;
  }
  await avecAttente(bouton, async () => {
    const r = await api("POST", "/auth/passkey/options");
    if (!r.ok) return remplir($("#connexion-resultat"), messageErreurs(r));
    const o = r.donnees.options;
    let preuve;
    try {
      preuve = await navigator.credentials.get({
        publicKey: {
          ...o,
          challenge: versOctets(o.challenge),
          allowCredentials: (o.allowCredentials || []).map((c) => ({ ...c, id: versOctets(c.id) })),
        },
      });
    } catch (erreur) {
      return remplir($("#connexion-resultat"), message("alerte", `Connexion annulée : ${erreur.message}`));
    }
    const reponse = {
      id: preuve.id,
      rawId: versB64url(preuve.rawId),
      type: preuve.type,
      response: {
        clientDataJSON: versB64url(preuve.response.clientDataJSON),
        authenticatorData: versB64url(preuve.response.authenticatorData),
        signature: versB64url(preuve.response.signature),
        userHandle: preuve.response.userHandle ? versB64url(preuve.response.userHandle) : null,
      },
      clientExtensionResults: preuve.getClientExtensionResults(),
    };
    const j = await api("POST", "/auth/passkey/jeton", { corps: { ceremonie: r.donnees.ceremonie, reponse } });
    if (!j.ok) return remplir($("#connexion-resultat"), messageErreurs(j));
    finirConnexion(j.donnees);
  });
}

async function preparerInvitation(jeton) {
  demanderConnexion(jeton);
  const r = await api("POST", "/auth/invitation/options", { corps: { jeton } });
  if (!r.ok) {
    $("#invitation").hidden = true;
    $("#connexion-passkey").hidden = false;
    return remplir($("#connexion-resultat"), messageErreurs(r, "Invitation : "));
  }
  $("#invitation-nom").textContent = r.donnees.nom;
  $("#invitation").onsubmit = async (evenement) => {
    evenement.preventDefault();
    await inscrirePasskey(r.donnees, evenement.submitter);
  };
}

async function inscrirePasskey({ ceremonie, options: o }, bouton) {
  await avecAttente(bouton, async () => {
    let creee;
    try {
      creee = await navigator.credentials.create({
        publicKey: {
          ...o,
          challenge: versOctets(o.challenge),
          user: { ...o.user, id: versOctets(o.user.id) },
          excludeCredentials: (o.excludeCredentials || []).map((c) => ({ ...c, id: versOctets(c.id) })),
        },
      });
    } catch (erreur) {
      return remplir($("#connexion-resultat"), message("alerte", `Inscription annulée : ${erreur.message}`));
    }
    const reponse = {
      id: creee.id,
      rawId: versB64url(creee.rawId),
      type: creee.type,
      response: {
        clientDataJSON: versB64url(creee.response.clientDataJSON),
        attestationObject: versB64url(creee.response.attestationObject),
        transports: creee.response.getTransports ? creee.response.getTransports() : [],
      },
      clientExtensionResults: creee.getClientExtensionResults(),
    };
    // Le jeton de l'invitation est garde dans la ceremonie, cote serveur : il ne repart pas.
    const corps = { ceremonie, reponse, nom_passkey: $("#invitation-appareil").value };
    const r = await api("POST", "/auth/invitation/inscription", { corps });
    if (!r.ok) return remplir($("#connexion-resultat"), messageErreurs(r));
    history.replaceState(null, "", location.pathname);
    if (r.donnees.session) finirConnexion(r.donnees.session);
    else remplir($("#connexion-resultat"), message("succes", "Passkey inscrite. Connectez-vous."));
  });
}

async function urlImage(chemin) {
  // Une balise <img> n'envoie pas d'en-tete Authorization : en distant, un ticket
  // de deux minutes passe dans l'URL, et ne vaut que pour la capture et le flux.
  if (!session.jeton) return chemin;
  const r = await api("POST", "/auth/ticket");
  return r.ok && r.donnees.ticket ? `${chemin}&ticket=${encodeURIComponent(r.donnees.ticket)}` : chemin;
}

async function api(methode, gabarit, options = {}) {
  // `fichier` : un File envoye brut (application/octet-stream), pour le depot d'un media.
  const { params = {}, requete = {}, corps, fichier, entetes = {}, garderVersion = false } = options;
  let chemin = gabarit.replace(/\{(\w+)\}/g, (_, nom) => encodeURIComponent(params[nom]));
  const recherche = new URLSearchParams();
  for (const [cle, valeur] of Object.entries(requete)) {
    if (valeur === null || valeur === undefined || valeur === false) continue;
    (Array.isArray(valeur) ? valeur : [valeur]).forEach((v) => recherche.append(cle, String(v)));
  }
  if ([...recherche].length) chemin += "?" + recherche.toString();

  const init = { method: methode, headers: { ...entetes } };
  if (corps !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(corps);
  } else if (fichier !== undefined) {
    init.headers["Content-Type"] = "application/octet-stream";
    init.body = fichier;
  }
  if (session.jeton) init.headers["Authorization"] = `Bearer ${session.jeton}`;
  const debut = performance.now();
  let reponse;
  let enveloppe = null;
  try {
    reponse = await fetch(chemin, init);
    enveloppe = await reponse.json().catch(() => null);
  } catch (erreur) {
    const resultat = { statut: 0, ok: false, donnees: null, erreurs: [{ code: "reseau", message: String(erreur) }] };
    journaliser({ methode, chemin, init, corps: corps ?? decrireFichier(fichier), resultat, duree: performance.now() - debut });
    return resultat;
  }
  if (reponse.status === 401 && enveloppe && enveloppe.erreurs?.[0]?.code === "auth.requise") {
    oublierSession();
    demanderConnexion();
  }
  const etag = reponse.headers.get("ETag");
  if (etag && !garderVersion) definirVersion(etag);
  const resultat = {
    statut: reponse.status,
    ok: reponse.ok && Boolean(enveloppe && enveloppe.ok),
    donnees: enveloppe ? enveloppe.donnees : null,
    erreurs: enveloppe ? enveloppe.erreurs : [{ code: "reponse.illisible", message: `statut ${reponse.status}` }],
    etag,
    location: reponse.headers.get("Location"),
  };
  journaliser({ methode, chemin, init, corps: corps ?? decrireFichier(fichier), resultat, enveloppe, duree: performance.now() - debut });
  return resultat;
}

const decrireFichier = (fichier) => (fichier === undefined ? undefined : `(fichier ${fichier.name}, ${fichier.size} octets)`);

function journaliser({ methode, chemin, init, corps, resultat, enveloppe, duree }) {
  const entetes = { ...init.headers };
  if (entetes.Authorization) entetes.Authorization = "Bearer …";
  // Ni jeton de session, ni jeton d'invitation, ni reponse WebAuthn au journal de la page.
  const corpsVu = chemin.startsWith("/auth/") ? "(masqué)" : corps;
  const enveloppeVue = chemin.startsWith("/auth/") ? { ok: enveloppe?.ok, erreurs: enveloppe?.erreurs } : enveloppe;
  etat.journal.unshift({ methode, chemin, entetes, corps: corpsVu, resultat: { ...resultat, donnees: chemin.startsWith("/auth/") ? "(masqué)" : resultat.donnees }, enveloppe: enveloppeVue, duree, quand: new Date() });
  etat.journal = etat.journal.slice(0, 200);
  $("#compteur-journal").textContent = String(etat.journal.length);
  $("#pied").textContent = `${methode} ${chemin} → ${resultat.statut} en ${Math.round(duree)} ms`;
  if (!$("#onglet-journal").hidden) rendreJournal();
}

function rendreJournal() {
  const conteneur = $("#journal");
  if (!etat.journal.length) {
    remplir(conteneur, el("p", { class: "discret" }, "Aucun appel."));
    return;
  }
  remplir(
    conteneur,
    etat.journal.map((entree) => {
      const famille = `s${String(entree.resultat.statut)[0]}`;
      const entetes = Object.entries(entree.entetes).map(([k, v]) => `${k}: ${v}`).join("\n");
      return el(
        "details",
        { class: "entree-journal" },
        el(
          "summary",
          {},
          el("span", { class: "methode" }, entree.methode),
          el("code", {}, entree.chemin),
          el("span", { class: `statut ${famille}` }, String(entree.resultat.statut)),
          el("span", { class: "discret" }, `${Math.round(entree.duree)} ms`),
          entree.resultat.etag ? el("span", { class: "puce info" }, `ETag ${sansGuillemets(entree.resultat.etag)}`) : null,
          entree.resultat.erreurs && entree.resultat.erreurs.length
            ? el("span", { class: "puce erreur" }, entree.resultat.erreurs[0].code)
            : null,
          el("span", { class: "discret" }, entree.quand.toLocaleTimeString("fr-FR")),
        ),
        el(
          "div",
          { class: "contenu" },
          entetes ? [el("h4", {}, "En-têtes envoyés"), el("pre", {}, entetes)] : null,
          entree.corps !== undefined ? [el("h4", {}, "Corps envoyé"), el("pre", {}, jsonLisible(entree.corps))] : null,
          el("h4", {}, "Réponse"),
          el("pre", {}, jsonLisible(entree.enveloppe ?? entree.resultat)),
        ),
      );
    }),
  );
}

// ---------------------------------------------------------------------------
// Messages
// ---------------------------------------------------------------------------

function messageErreurs(resultat, prefixe = "") {
  return el(
    "div",
    { class: "message erreur", role: "alert" },
    el("strong", {}, `${prefixe}Refusé, statut ${resultat.statut}`),
    el(
      "ul",
      {},
      (resultat.erreurs || []).map((e) =>
        el("li", {}, el("code", { class: "code-erreur" }, e.code), " : ", e.message),
      ),
    ),
  );
}

const message = (genre, ...contenu) => el("div", { class: `message ${genre}` }, ...contenu);

function rendreDiff(diff) {
  if (!diff) return el("p", { class: "discret" }, "Aucun changement.");
  return el(
    "pre",
    { class: "diff" },
    diff.split("\n").map((ligne) => {
      const genre = ligne.startsWith("@@")
        ? "bloc"
        : ligne.startsWith("+") && !ligne.startsWith("+++")
          ? "ajout"
          : ligne.startsWith("-") && !ligne.startsWith("---")
            ? "retrait"
            : "";
      return el("span", { class: genre }, ligne + "\n");
    }),
  );
}

// ---------------------------------------------------------------------------
// Bandeau et etat du serveur
// ---------------------------------------------------------------------------

function definirVersion(etag) {
  etat.version = etag;
  const puce = $("#puce-version");
  if (puce) puce.textContent = `version ${sansGuillemets(etag)}`;
}

async function chargerEtat() {
  const r = await api("GET", "/etat");
  if (!r.ok) {
    remplir($("#puces"), el("span", { class: "puce erreur" }, "serveur injoignable"));
    remplir($("#etat-cartes"), messageErreurs(r));
    return;
  }
  const d = r.donnees;
  const nomFichier = d.regles.split(/[\\/]/).pop();
  remplir(
    $("#puces"),
    el("span", { class: "puce info" }, `mode ${d.mode}`),
    d.bac_a_sable
      ? el("span", { class: "puce succes", title: d.regles }, "bac à sable")
      : el("span", { class: "puce alerte", title: d.regles }, "fichiers réels"),
    el("span", { class: "puce", title: d.regles }, nomFichier),
    el("span", { class: "puce mono", id: "puce-version" }, `version ${d.version_regles ?? "?"}`),
  );
  if (!etat.version && d.version_regles) etat.version = `"${d.version_regles}"`;
  const carte = (libelle, valeur) => el("div", { class: "carte" }, el("div", { class: "libelle" }, libelle), el("div", { class: "valeur" }, valeur));
  remplir(
    $("#etat-cartes"),
    carte("Outil", `${d.outil} ${d.version_outil}`),
    carte("Mode de l'API", d.mode),
    carte("Données", d.bac_a_sable ? "bac à sable" : "fichiers réels"),
    carte("Fichier de règles", d.regles),
    carte("Version des règles", d.version_regles ?? "fichier absent"),
  );
  remplir(
    $("#etat-avertissement"),
    d.bac_a_sable
      ? message("succes", "Bac à sable : les règles, les comptes et le .env sont des copies jetables, refaites à chaque lancement. Tout peut être modifié sans risque.")
      : message("alerte", "Attention : cette page modifie les vrais fichiers. Pour une démonstration sans risque, relancez avec ", el("code", {}, "uv run insta api servir --bac-a-sable"), "."),
  );
}

// ---------------------------------------------------------------------------
// Onglets
// ---------------------------------------------------------------------------

const chargeurs = {
  etat: chargerEtat,
  regles: () => (etat.document ? null : chargerDocument()),
  flotte: chargerFlotte,
  contenu: chargerContenu,
  comptes: chargerComptes,
  parametres: chargerParametres,
  simulations: async () => {
    if (!etat.document) await chargerDocument();
    remplirProfils();
    await chargerSimulations();
  },
  telephones: chargerTelephones,
  journal: rendreJournal,
};

function ouvrirOnglet(nom) {
  // Un flux regarde coute meme onglet cache : on le coupe en quittant l'onglet.
  if (nom !== "telephones") arreterFlux();
  document.querySelectorAll("[role=tab]").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.onglet === nom)));
  document.querySelectorAll("[role=tabpanel]").forEach((p) => (p.hidden = p.id !== `onglet-${nom}`));
  const chargeur = chargeurs[nom];
  if (chargeur) chargeur();
}

function ouvrirVue(nom) {
  document.querySelectorAll(".sous-onglets button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.vue === nom)));
  document.querySelectorAll(".vue").forEach((v) => (v.hidden = v.id !== `vue-${nom}`));
  if (nom === "texte") chargerTexte();
  if (nom === "historique") chargerHistorique();
  if (nom === "schema") chargerSchema();
}

// ---------------------------------------------------------------------------
// Regles : chemins
// ---------------------------------------------------------------------------

// Un chemin est une liste de morceaux ; il s'ecrit pointe, ou en liste JSON
// des qu'un morceau contient lui-meme un point.
const cheminVersTexte = (morceaux) =>
  morceaux.some((m) => m.includes(".")) ? JSON.stringify(morceaux) : morceaux.join(".");

function texteVersChemin(texte) {
  const brut = texte.trim();
  if (brut.startsWith("[")) {
    const liste = JSON.parse(brut);
    if (!Array.isArray(liste)) throw new Error("une liste JSON de morceaux est attendue");
    return liste.map(String);
  }
  return brut;
}

// Dans une liste, l'API designe un jour du programme par son numero et un objet
// nomme par son nom ; ailleurs, par sa position.
function morceauDeListe(parent, element, position) {
  if (parent === "programme" && element && typeof element === "object" && "jour" in element) return String(element.jour);
  if (element && typeof element === "object" && typeof element.nom === "string" && !/^\d+$/.test(element.nom)) return element.nom;
  return String(position);
}

// ---------------------------------------------------------------------------
// Regles : document et arbre
// ---------------------------------------------------------------------------

async function chargerDocument() {
  const r = await api("GET", "/regles");
  if (!r.ok) {
    remplir($("#arbre"), messageErreurs(r));
    return;
  }
  etat.document = r.donnees.document;
  rendreArbre();
  remplirProfils();
}

function remplirProfils() {
  const profils = Object.keys((etat.document && etat.document.profils) || {});
  for (const id of ["#texte-profil", "#simulation-profil"]) {
    const select = $(id);
    const choisi = select.value;
    remplir(select, el("option", { value: "" }, "aucun"), profils.map((p) => el("option", { value: p }, p)));
    if (profils.includes(choisi)) select.value = choisi;
  }
}

function rendreArbre() {
  remplir($("#arbre"), Object.entries(etat.document).map(([cle, valeur]) => noeud(cle, valeur, [cle])));
}

function boutonAction(libelle, titre, action) {
  return el("button", { class: "petit", type: "button", title: titre, onclick: (e) => { e.preventDefault(); e.stopPropagation(); action(); } }, libelle);
}

function actions(chemin, valeur, conteneur) {
  return el(
    "span",
    { class: "actions-noeud" },
    boutonAction("modifier", "Préparer un definir sur cet élément", () => preparerOperation("definir", chemin, valeur)),
    conteneur
      ? boutonAction("+", "Préparer un ajouter dans cet élément", () =>
          preparerOperation("ajouter", [...chemin, Array.isArray(valeur) ? "-" : "nouvelle_cle"], Array.isArray(valeur) ? "" : {}),
        )
      : null,
    boutonAction("×", "Ajouter un supprimer au lot", () => ajouterAuLot({ op: "supprimer", chemin: cheminPourApi(chemin) })),
  );
}

const cheminPourApi = (morceaux) => (morceaux.some((m) => m.includes(".")) ? morceaux : morceaux.join("."));

function noeud(cle, valeur, chemin) {
  if (valeur !== null && typeof valeur === "object") {
    const taille = Array.isArray(valeur) ? `${valeur.length} éléments` : `${Object.keys(valeur).length} clés`;
    const details = el("details", {}, el("summary", {}, el("span", { class: "cle" }, cle), el("span", { class: "discret" }, taille), actions(chemin, valeur, true)));
    let rendu = false;
    details.addEventListener("toggle", () => {
      if (!details.open || rendu) return;
      rendu = true;
      const enfants = Array.isArray(valeur)
        ? valeur.map((v, i) => {
            const morceau = morceauDeListe(chemin[chemin.length - 1], v, i);
            return noeud(morceau, v, [...chemin, morceau]);
          })
        : Object.entries(valeur).map(([k, v]) => noeud(k, v, [...chemin, k]));
      details.append(...enfants);
    });
    return details;
  }
  return el(
    "div",
    { class: "feuille" },
    el("span", { class: "cle" }, cle),
    el("button", { class: "valeur-feuille", type: "button", title: cheminVersTexte(chemin), onclick: () => preparerOperation("definir", chemin, valeur) }, JSON.stringify(valeur)),
    actions(chemin, valeur, false),
  );
}

async function inspecter(chemin) {
  const requete = Array.isArray(chemin) ? { morceau: chemin } : { chemin };
  const r = await api("GET", "/regles", { requete });
  const zone = $("#inspecteur-resultat");
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  remplir(
    zone,
    el("p", { class: "discret" }, `ligne ${r.donnees.ligne ?? "?"} du fichier, version ${r.donnees.version}`),
    el("pre", {}, jsonLisible(r.donnees.valeur)),
  );
}

function preparerOperation(op, chemin, valeur) {
  $("#operation-type").value = op;
  $("#operation-chemin").value = cheminVersTexte(chemin);
  $("#operation-valeur").value = valeur === "" ? "" : JSON.stringify(valeur, null, typeof valeur === "object" ? 2 : 0);
  basculerValeur();
  $("#inspecteur-chemin").value = cheminVersTexte(chemin);
  if (op !== "ajouter") inspecter(cheminPourApi(chemin));
  $("#operation-valeur").focus();
}

function basculerValeur() {
  $("#operation-valeur-libelle").hidden = $("#operation-type").value === "supprimer";
}

// ---------------------------------------------------------------------------
// Regles : lot d'operations
// ---------------------------------------------------------------------------

function lireValeur(texte) {
  try {
    return JSON.parse(texte);
  } catch {
    return texte;
  }
}

function ajouterAuLot(operation) {
  etat.lot.push(operation);
  rendreLot();
}

function rendreLot() {
  remplir(
    $("#lot"),
    etat.lot.map((op, rang) =>
      el(
        "li",
        {},
        el("strong", {}, op.op), " ",
        el("code", {}, typeof op.chemin === "string" ? op.chemin : JSON.stringify(op.chemin)),
        op.op === "supprimer" ? null : [" = ", el("code", {}, JSON.stringify(op.valeur))],
        " ",
        boutonAction("retirer", "Retirer cette opération du lot", () => {
          etat.lot.splice(rang, 1);
          rendreLot();
        }),
      ),
    ),
  );
}

async function envoyerLot(aBlanc, bouton) {
  const zone = $("#lot-resultat");
  if (!etat.lot.length) {
    remplir(zone, message("info", "Le lot est vide : préparez une opération ou choisissez un exemple."));
    return;
  }
  await avecAttente(bouton, async () => {
    const r = await api("PATCH", "/regles", {
      corps: { operations: etat.lot },
      requete: { a_blanc: aBlanc },
      entetes: aBlanc ? {} : { "If-Match": etat.version ?? "*" },
    });
    if (r.ok) {
      const d = r.donnees;
      remplir(
        zone,
        message(
          d.ecrit ? "succes" : "info",
          d.ecrit
            ? `Écrit : version ${d.version_avant} → ${d.version}. Une copie de l'ancienne version est dans l'historique.`
            : d.version === d.version_avant
              ? "Rien à écrire : le fichier contient déjà ces valeurs."
              : `Aperçu sans écriture : la version deviendrait ${d.version}.`,
        ),
        rendreDiff(d.diff),
      );
      if (d.ecrit) {
        etat.lot = [];
        rendreLot();
        await chargerDocument();
      }
      return;
    }
    const contenu = [messageErreurs(r)];
    if (r.statut === 412) {
      contenu.push(
        message(
          "alerte",
          "Le fichier a changé depuis votre lecture. ",
          el("button", { type: "button", onclick: async () => { await chargerDocument(); remplir(zone, message("info", `Relu : version ${sansGuillemets(etat.version)}. Le lot est gardé, vous pouvez réappliquer.`)); } }, "Relire le fichier"),
        ),
      );
    }
    remplir(zone, contenu);
  });
}

const TRANSITIONS = "plans_journee.standard.enchainement.transitions.parcourir_reels";
const EXEMPLES = [
  {
    titre: "Rééquilibrer deux poids qui doivent faire 1",
    attendu: "accepté : changés ensemble, la somme reste 1",
    operations: [
      { op: "definir", chemin: `${TRANSITIONS}.parcourir_reels`, valeur: 0.4 },
      { op: "definir", chemin: `${TRANSITIONS}.parcourir_fil`, valeur: 0.31 },
    ],
  },
  {
    titre: "Changer un seul de ces poids",
    attendu: "refusé : regles.semantique, avec la ligne fautive",
    operations: [{ op: "definir", chemin: `${TRANSITIONS}.parcourir_reels`, valeur: 0.9 }],
  },
  {
    titre: "Interdire une action que le protocole utilise",
    attendu: "refusé : une activité déclencherait une action interdite",
    operations: [{ op: "ajouter", chemin: "interdictions.-", valeur: "regarder_reel" }],
  },
  {
    titre: "Changer une surcharge dont la clé contient des points",
    attendu: "accepté : le chemin s'écrit en liste de morceaux",
    operations: [
      {
        op: "definir",
        chemin: ["profils", "prudent", "surcharges", "modeles_probabilite.p_aimer_contenu.ordonnee_origine"],
        valeur: -3.3,
      },
    ],
  },
  {
    titre: "Ajouter un profil, utilisable ensuite en simulation",
    attendu: "accepté : écrit avant l'en-tête de la section suivante",
    operations: [
      {
        op: "ajouter",
        chemin: "profils.audacieux",
        valeur: {
          description: "plus de likes que le protocole de base",
          surcharges: { "modeles_probabilite.p_aimer_contenu.ordonnee_origine": -2.6 },
        },
      },
    ],
  },
  {
    titre: "Viser un créneau par son nom",
    attendu: "accepté : creneaux_horaires.soir désigne l'objet nommé soir",
    operations: [{ op: "definir", chemin: "creneaux_horaires.soir.poids", valeur: 2.0 }],
  },
];

function rendreExemples() {
  remplir(
    $("#exemples"),
    EXEMPLES.map((exemple) =>
      el(
        "button",
        {
          type: "button",
          onclick: () => {
            etat.lot = structuredClone(exemple.operations);
            rendreLot();
            remplir($("#lot-resultat"), message("info", `Exemple chargé dans le lot. Attendu : ${exemple.attendu}. Cliquez sur Aperçu ou Appliquer.`));
          },
        },
        exemple.titre,
        el("div", { class: "attendu" }, exemple.attendu),
      ),
    ),
  );
}

async function provoquerConflit(bouton) {
  await avecAttente(bouton, async () => {
    const heure = new Date().toLocaleTimeString("fr-FR");
    const r = await api("PATCH", "/regles", {
      corps: { operations: [{ op: "definir", chemin: "meta.description", valeur: `modifié ailleurs à ${heure}` }] },
      entetes: { "If-Match": "*" },
      garderVersion: true,
    });
    remplir(
      $("#conflit-resultat"),
      r.ok
        ? message("alerte", `Le fichier est passé en version ${r.donnees.version}, mais la page croit toujours être en ${sansGuillemets(etat.version)}. Préparez un lot puis Appliquer : l'API répondra 412.`)
        : messageErreurs(r),
    );
  });
}

// ---------------------------------------------------------------------------
// Regles : texte brut, historique, schema
// ---------------------------------------------------------------------------

async function chargerTexte() {
  const r = await api("GET", "/regles", { requete: { texte: true } });
  if (r.ok) $("#texte").value = r.donnees.texte;
  else remplir($("#texte-resultat"), messageErreurs(r));
}

async function validerTexte(bouton) {
  await avecAttente(bouton, async () => {
    const profil = $("#texte-profil").value || null;
    const r = await api("POST", "/regles/valider", { corps: { texte: $("#texte").value, profil } });
    remplir(
      $("#texte-resultat"),
      r.ok
        ? message("succes", `Valide${profil ? ` avec le profil ${profil}` : ""}, profils et variantes compris. Version du texte : ${r.donnees.version}. Rien n'est écrit.`)
        : messageErreurs(r),
    );
  });
}

async function remplacerTexte(aBlanc, bouton) {
  await avecAttente(bouton, async () => {
    const r = await api("PUT", "/regles/texte", {
      corps: { texte: $("#texte").value },
      requete: { a_blanc: aBlanc },
      entetes: aBlanc ? {} : { "If-Match": etat.version ?? "*" },
    });
    const zone = $("#texte-resultat");
    if (!r.ok) {
      remplir(zone, messageErreurs(r));
      return;
    }
    remplir(zone, message(r.donnees.ecrit ? "succes" : "info", r.donnees.ecrit ? `Remplacé : version ${r.donnees.version}.` : "Aperçu sans écriture."), rendreDiff(r.donnees.diff));
    if (r.donnees.ecrit) await chargerDocument();
  });
}

async function chargerHistorique() {
  const r = await api("GET", "/regles/historique");
  const zone = $("#historique");
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  if (!r.donnees.length) {
    remplir(zone, el("p", { class: "discret" }, "Aucune écriture pour l'instant."));
    return;
  }
  remplir(
    zone,
    el(
      "div",
      { class: "tableau-defilant" },
      el(
        "table",
        {},
        el("thead", {}, el("tr", {}, ["Quand", "Nature", "Avant", "Après", "Détail", ""].map((t) => el("th", {}, t)))),
        el(
          "tbody",
          {},
          r.donnees.map((ligne) =>
            el(
              "tr",
              {},
              el("td", {}, new Date(ligne.horodatage).toLocaleString("fr-FR")),
              el("td", {}, ligne.nature),
              el("td", {}, el("code", {}, ligne.avant)),
              el("td", {}, el("code", {}, ligne.apres)),
              el("td", {}, ligne.operations ? `${ligne.operations.length} opération(s)` : ligne.version_restauree ? `restaure ${ligne.version_restauree}` : "texte complet"),
              el(
                "td",
                {},
                ligne.avant_disponible
                  ? el("button", { class: "petit", type: "button", onclick: (e) => restaurer(ligne.avant, e.currentTarget) }, `Restaurer ${ligne.avant.slice(0, 8)}`)
                  : null,
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

async function restaurer(version, bouton) {
  if (!confirm(`Remettre le fichier dans la version ${version} ?`)) return;
  await avecAttente(bouton, async () => {
    const r = await api("POST", "/regles/restaurer", { corps: { version }, entetes: { "If-Match": etat.version ?? "*" } });
    remplir($("#historique-resultat"), r.ok ? [message("succes", `Restauré : version ${r.donnees.version}.`), rendreDiff(r.donnees.diff)] : messageErreurs(r));
    if (r.ok) {
      await chargerDocument();
      await chargerHistorique();
    }
  });
}

async function chargerSchema() {
  const r = await api("GET", "/regles/schema");
  const zone = $("#schema");
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  const schema = r.donnees.schema;
  const proprietes = Object.entries(schema.properties || {});
  remplir(
    zone,
    el(
      "div",
      { class: "tableau-defilant" },
      el(
        "table",
        {},
        el("thead", {}, el("tr", {}, el("th", {}, "Section"), el("th", {}, "Obligatoire"), el("th", {}, "Description"))),
        el(
          "tbody",
          {},
          proprietes.map(([nom, p]) =>
            el("tr", {}, el("td", {}, el("code", {}, nom)), el("td", {}, (schema.required || []).includes(nom) ? "oui" : ""), el("td", {}, p.description || "")),
          ),
        ),
      ),
    ),
    el("details", {}, el("summary", {}, `Schéma complet, ${Object.keys(schema.$defs || {}).length} définitions`), el("pre", {}, jsonLisible(schema))),
  );
}

// ---------------------------------------------------------------------------
// Comptes
// ---------------------------------------------------------------------------

async function chargerComptes() {
  const r = await api("GET", "/comptes");
  const zone = $("#comptes");
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  if (!r.donnees.length) {
    remplir(zone, el("p", { class: "discret" }, "Aucun compte dans le dépôt."));
    return;
  }
  remplir(
    zone,
    el(
      "table",
      {},
      el("thead", {}, el("tr", {}, ["Compte", "Dernier jour", "Dernière date", "Jour de rupture"].map((t) => el("th", {}, t)))),
      el(
        "tbody",
        {},
        r.donnees.map((c) =>
          el(
            "tr",
            {
              class: "cliquable",
              tabindex: 0,
              onclick: (e) => lireCompte(c.identifiant, e.currentTarget),
              onkeydown: (e) => { if (e.key === "Enter") lireCompte(c.identifiant, e.currentTarget); },
            },
            el("td", {}, el("code", {}, c.identifiant)),
            el("td", {}, c.dernier_jour ?? "jamais"),
            el("td", {}, c.derniere_date ?? "—"),
            el("td", {}, (c.jour_rupture || []).join(", ") || "—"),
          ),
        ),
      ),
    ),
  );
}

async function lireCompte(identifiant, ligne) {
  document.querySelectorAll("#comptes tr.choisi").forEach((l) => l.classList.remove("choisi"));
  if (ligne) ligne.classList.add("choisi");
  const r = await api("GET", "/comptes/{identifiant}", { params: { identifiant } });
  remplir($("#compte-detail"), r.ok ? [el("h3", {}, identifiant), el("pre", {}, jsonLisible(r.donnees))] : messageErreurs(r));
}

// ---------------------------------------------------------------------------
// Parametres
// ---------------------------------------------------------------------------

let parametresLus = {};

async function chargerParametres() {
  const r = await api("GET", "/parametres");
  const zone = $("#parametres");
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  parametresLus = r.donnees.parametres;
  $("#parametres-fichier").textContent = `Fichier écrit : ${r.donnees.fichier_env}`;
  remplir(
    zone,
    el(
      "div",
      { class: "tableau-defilant" },
      el(
        "table",
        {},
        el("thead", {}, el("tr", {}, ["Paramètre", "Valeur", "Retirer", "Remarques"].map((t) => el("th", {}, t)))),
        el("tbody", {}, Object.entries(parametresLus).map(([nom, p]) => ligneParametre(nom, p))),
      ),
    ),
  );
}

function ligneParametre(nom, p) {
  let champ;
  if (p.secret) {
    champ = el("input", { type: "password", "data-nom": nom, autocomplete: "off", placeholder: p.defini ? "défini ; vide pour le garder" : "non défini" });
  } else if (typeof p.valeur === "boolean") {
    champ = el("input", { type: "checkbox", "data-nom": nom, checked: p.valeur });
  } else if (typeof p.valeur === "number") {
    champ = el("input", { type: "number", "data-nom": nom, value: p.valeur, step: "any" });
  } else if (p.valeur !== null && typeof p.valeur === "object") {
    champ = el("input", { "data-nom": nom, "data-json": "1", value: JSON.stringify(p.valeur) });
  } else {
    champ = el("input", { "data-nom": nom, value: p.valeur ?? "" });
  }
  return el(
    "tr",
    {},
    el("td", {}, el("code", {}, nom), el("div", { class: "discret" }, p.description || ""), el("div", { class: "discret mono" }, p.variable)),
    el("td", {}, champ),
    el("td", {}, el("input", { type: "checkbox", "data-retirer": nom, title: "Retirer la ligne de .env : valeur par défaut" })),
    el(
      "td",
      {},
      p.secret ? el("span", { class: "puce info" }, p.defini ? "secret défini" : "secret non défini") : null,
      p.au_demarrage ? el("span", { class: "puce alerte" }, "lu au démarrage") : null,
      p.masque_par_environnement ? el("span", { class: "puce erreur" }, "masqué par l'environnement") : null,
    ),
  );
}

function valeursModifiees() {
  const valeurs = {};
  for (const champ of document.querySelectorAll("#parametres [data-nom]")) {
    const nom = champ.dataset.nom;
    const lu = parametresLus[nom];
    let valeur;
    if (lu.secret) {
      if (!champ.value) continue;
      valeur = champ.value;
    } else if (champ.type === "checkbox") {
      valeur = champ.checked;
    } else if (champ.type === "number") {
      valeur = champ.value === "" ? null : Number(champ.value);
    } else if (champ.dataset.json) {
      valeur = lireValeur(champ.value);
    } else {
      valeur = champ.value;
    }
    // Un champ laisse vide pour un parametre sans valeur n'est pas une modification.
    if (lu.valeur === null && (valeur === "" || valeur === null)) continue;
    if (JSON.stringify(valeur) !== JSON.stringify(lu.valeur)) valeurs[nom] = valeur;
  }
  for (const caseRetirer of document.querySelectorAll("#parametres [data-retirer]")) {
    if (caseRetirer.checked) valeurs[caseRetirer.dataset.retirer] = null;
  }
  return valeurs;
}

async function ecrireParametres(aBlanc, bouton) {
  const valeurs = valeursModifiees();
  const zone = $("#parametres-resultat");
  if (!Object.keys(valeurs).length) {
    remplir(zone, message("info", "Aucun paramètre modifié."));
    return;
  }
  await avecAttente(bouton, async () => {
    const r = await api("PATCH", "/parametres", { corps: { valeurs }, requete: { a_blanc: aBlanc } });
    if (!r.ok) {
      remplir(zone, messageErreurs(r));
      return;
    }
    const d = r.donnees;
    remplir(
      zone,
      message(d.ecrit ? "succes" : "info", d.ecrit ? `Écrit dans ${d.fichier_env} : ${d.modifies.join(", ")}.` : `Valide, rien n'est écrit : ${d.modifies.join(", ")}.`),
      d.au_demarrage.length ? message("alerte", `Lus au démarrage, effet au prochain lancement du serveur : ${d.au_demarrage.join(", ")}.`) : null,
      d.masques_par_environnement.length ? message("erreur", `Masqués par une variable d'environnement, sans effet tant qu'elle existe : ${d.masques_par_environnement.join(", ")}.`) : null,
    );
    if (d.ecrit) await chargerParametres();
  });
}

// ---------------------------------------------------------------------------
// Simulations
// ---------------------------------------------------------------------------

async function lancerSimulation(evenement) {
  evenement.preventDefault();
  const bouton = evenement.submitter;
  const processus = $("#simulation-processus").value;
  const corps = {
    comptes: Number($("#simulation-comptes").value),
    profil: $("#simulation-profil").value || null,
    processus: processus ? Number(processus) : null,
  };
  // Un champ vide n'est pas envoye : le serveur applique son propre defaut
  // (`DemandeSimulation`), au lieu d'une valeur recopiee ici.
  for (const cle of ["jours", "debut"]) {
    const valeur = $(`#simulation-${cle}`).value;
    if (valeur) corps[cle] = valeur;
  }
  await avecAttente(bouton, async () => {
    const r = await api("POST", "/simulations", { corps });
    if (!r.ok) {
      remplir($("#simulation-suivi"), messageErreurs(r));
      return;
    }
    remplir($("#simulation-rapport"));
    suivre(r.donnees.identifiant);
    chargerSimulations();
  });
}

// Les defauts de la simulation, lus dans le schema OpenAPI quand le serveur le sert
// (jamais en mode distant) : seule source, `DemandeSimulation` cote Python. Sans
// schema, les champs restent vides et le serveur applique ses defauts a l'envoi.
async function remplirDefautsSimulation() {
  try {
    const reponse = await fetch("/openapi.json");
    if (!reponse.ok) return;
    const schema = await reponse.json();
    const proprietes = schema?.components?.schemas?.CorpsSimulation?.properties || {};
    for (const cle of ["jours", "debut"]) {
      const champ = $(`#simulation-${cle}`);
      const defaut = proprietes[cle]?.default;
      if (champ && !champ.value && typeof defaut === "string") champ.value = defaut;
    }
  } catch {
    // Pas de schema : les defauts du serveur s'appliqueront a l'envoi.
  }
}

function suivre(identifiant) {
  clearTimeout(etat.sondage);
  const tour = async () => {
    const r = await api("GET", "/simulations/{identifiant}", { params: { identifiant } });
    if (!r.ok) {
      remplir($("#simulation-suivi"), messageErreurs(r));
      return;
    }
    const t = r.donnees;
    const ecoule = t.debut ? ((Date.now() - new Date(t.debut).getTime()) / 1000).toFixed(0) : 0;
    remplir(
      $("#simulation-suivi"),
      message(
        t.etat === "echoue" ? "erreur" : t.etat === "termine" ? "succes" : "info",
        el("strong", {}, `Travail ${t.identifiant} : ${t.etat}`),
        t.etat === "en_cours" ? ` depuis ${ecoule} s` : "",
        t.duree_s != null ? `, ${formaterNombre(t.duree_s, 1)} s` : "",
      ),
    );
    if (t.etat === "termine") {
      rendreRapport(t.resultat);
      chargerSimulations();
    } else if (t.etat === "echoue") {
      remplir($("#simulation-rapport"), messageErreurs({ statut: "travail échoué", erreurs: t.erreurs }));
      chargerSimulations();
    } else {
      etat.sondage = setTimeout(tour, 1000);
    }
  };
  tour();
}

async function chargerSimulations() {
  const r = await api("GET", "/simulations");
  const zone = $("#simulations");
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  if (!r.donnees.length) {
    remplir(zone, el("p", { class: "discret" }, "Aucune simulation depuis le lancement du serveur."));
    return;
  }
  remplir(
    zone,
    el(
      "table",
      {},
      el("thead", {}, el("tr", {}, ["Travail", "État", "Comptes", "Jours", "Profil", "Durée"].map((t) => el("th", {}, t)))),
      el(
        "tbody",
        {},
        r.donnees.map((t) =>
          el(
            "tr",
            { class: "cliquable", tabindex: 0, onclick: () => suivre(t.identifiant), onkeydown: (e) => { if (e.key === "Enter") suivre(t.identifiant); } },
            el("td", {}, el("code", {}, t.identifiant)),
            el("td", {}, t.etat),
            el("td", { class: "nombre" }, t.demande.comptes),
            el("td", {}, t.demande.jours),
            el("td", {}, t.demande.profil ?? "—"),
            el("td", { class: "nombre" }, t.duree_s != null ? `${formaterNombre(t.duree_s, 1)} s` : "—"),
          ),
        ),
      ),
    ),
  );
}

// Lecture humaine des metriques du rapport : un nom, une unite, une definition.
// Le JSON de l'API garde ses valeurs brutes ; seul l'affichage change.
const enHeure = (h) => {
  if (h === null || h === undefined) return "—";
  let heures = Math.floor(h);
  let minutes = Math.round((h - heures) * 60);
  if (minutes === 60) { heures += 1; minutes = 0; }
  return `${heures} h ${String(minutes).padStart(2, "0")}`;
};
const enMinutes = (m) => {
  if (m === null || m === undefined) return "—";
  let minutes = Math.floor(m);
  let secondes = Math.round((m - minutes) * 60);
  if (secondes === 60) { minutes += 1; secondes = 0; }
  return `${minutes} min ${String(secondes).padStart(2, "0")} s`;
};
const enPourcent = (p) => (p === null || p === undefined ? "—" : `${formaterNombre(100 * p, 0)} %`);
const avecUnite = (unite, chiffres = 1) => (v) => (v === null || v === undefined ? "—" : `${formaterNombre(v, chiffres)} ${unite}`);

const METRIQUES = {
  minutes_budget: { libelle: "Temps prévu", format: enMinutes, aide: "Temps prévu sur Instagram ce jour-là, toutes sessions comprises." },
  nb_sessions: { libelle: "Sessions", format: (v) => formaterNombre(v, 2), aide: "Nombre de sessions dans la journée." },
  debut_premiere_session_h: { libelle: "Première session", format: enHeure, aide: "Heure locale du compte à laquelle commence la première session." },
  centre_horaire_h: { libelle: "Cœur de l'activité", format: enHeure, aide: "Heure moyenne d'activité, chaque session pesant selon sa durée." },
  contenus_par_minute: { libelle: "Contenus vus", format: avecUnite("/ min"), aide: "Contenus vus par minute de session." },
  part_reels: { libelle: "Part de reels", format: enPourcent, aide: "Parmi les contenus vus, la part de reels." },
  temps_median_reel_s: { libelle: "Temps sur un reel", format: avecUnite("s"), aide: "Temps médian passé sur un reel." },
  taux_like_reels: { libelle: "Reels likés", format: enPourcent, aide: "Parmi les reels vus, la part likée. À ne pas confondre avec le nombre de likes." },
  taux_profil_ouvert: { libelle: "Profils ouverts", format: enPourcent, aide: "Parmi les contenus vus, la part dont le profil de l'auteur a été ouvert." },
  part_gestes_rapides: { libelle: "Gestes rapides", format: enPourcent, aide: "Parmi les gestes, la part rapide ou frénétique." },
  likes: { libelle: "Likes", format: (v) => formaterNombre(v, 1), aide: "Nombre de likes dans la journée, tous contenus." },
  abonnements: { libelle: "Abonnements", format: (v) => formaterNombre(v, 2), aide: "Nombre d'abonnements dans la journée." },
  actions_par_jour: { libelle: "Actions par jour", format: (v) => formaterNombre(v, 0), aide: "Actions envoyées au téléphone dans la journée, celles que facture la plateforme." },
};
const metrique = (nom) =>
  METRIQUES[nom] ?? { libelle: nom.replaceAll("_", " "), format: (v) => formaterNombre(v), aide: "" };

function rendreRapport(rapport) {
  const cout = rapport.cout;
  const carte = (libelle, valeur) => el("div", { class: "carte" }, el("div", { class: "libelle" }, libelle), el("div", { class: "valeur" }, valeur));
  const jours = Object.entries(rapport.par_jour);
  const metriques = [...new Set(jours.flatMap(([, b]) => Object.keys(b.moyennes)))];
  const histogrammes = Object.keys(rapport.histogrammes);
  const choix = el("select", { "aria-label": "Histogramme à afficher" }, histogrammes.map((h) => el("option", { value: h }, metrique(h).libelle)));
  const graphique = el("div");
  const dessiner = () => remplir(graphique, histogramme(rapport.histogrammes[choix.value], choix.value));
  choix.addEventListener("change", dessiner);
  remplir(
    $("#simulation-rapport"),
    el("h3", {}, "Rapport"),
    el(
      "div",
      { class: "cartes" },
      carte("Comptes", rapport.comptes),
      carte("Comptes-jours", formaterNombre(rapport.journees, 0)),
      carte("Durée de calcul", `${formaterNombre(rapport.duree_s, 1)} s`),
      carte("Profil", rapport.profil ?? "aucun"),
      carte("Version des règles", rapport.version_regles ?? "?"),
      carte("Coût estimé", `${formaterNombre(cout.cout_usd)} $`),
      carte("Actions", formaterNombre(cout.actions, 0)),
      carte("Minutes d'occupation", formaterNombre(cout.minutes_occupation, 0)),
    ),
    el("h4", {}, rapport.comptes > 1 ? `Moyennes par jour du protocole, par compte, sur ${rapport.comptes} comptes` : "Valeurs par jour du protocole"),
    el("p", { class: "discret" }, "Survolez un en-tête pour sa définition. Les likes et abonnements sont des nombres ; « Reels likés » est une part des reels vus."),
    el(
      "div",
      { class: "tableau-defilant" },
      el(
        "table",
        {},
        el(
          "thead",
          {},
          el(
            "tr",
            {},
            el("th", {}, "Jour"),
            el("th", { class: "nombre", title: "Comptes qui avaient un plan ce jour-là" }, "Comptes actifs"),
            el("th", { class: "nombre", title: "Comptes au repos ce jour-là" }, "Au repos"),
            el("th", { class: "nombre", title: "Part des comptes actifs qui ont fait trois sessions" }, "À 3 sessions"),
            metriques.map((m) => el("th", { class: "nombre", title: metrique(m).aide }, metrique(m).libelle)),
          ),
        ),
        el(
          "tbody",
          {},
          jours.map(([numero, b]) =>
            el(
              "tr",
              {},
              el("td", {}, `J${numero}`),
              el("td", { class: "nombre" }, b.journees),
              el("td", { class: "nombre" }, b.repos),
              el("td", { class: "nombre" }, enPourcent(b.part_trois_sessions)),
              metriques.map((m) => el("td", { class: "nombre" }, metrique(m).format(b.moyennes[m]))),
            ),
          ),
        ),
      ),
    ),
    histogrammes.length ? [el("h4", {}, "Histogramme"), choix, graphique] : null,
    Object.keys(rapport.relachements).length
      ? [el("h4", {}, "Contraintes relâchées"), el("ul", {}, Object.entries(rapport.relachements).map(([k, v]) => el("li", {}, el("code", {}, k), ` : ${v}`)))]
      : null,
    el("details", {}, el("summary", {}, "Coût détaillé"), el("pre", {}, jsonLisible(cout))),
  );
  if (histogrammes.length) dessiner();
}

function histogramme(h, nom) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = (balise, attributs, texte) => {
    const n = document.createElementNS(NS, balise);
    for (const [k, v] of Object.entries(attributs)) n.setAttribute(k, String(v));
    if (texte !== undefined) n.textContent = texte;
    return n;
  };
  const lire = metrique(nom).format;
  const largeur = 720, hauteur = 240, marge = 34;
  const max = Math.max(1, ...h.effectifs);
  const pas = (largeur - 2 * marge) / h.effectifs.length;
  const racine = svg("svg", { viewBox: `0 0 ${largeur} ${hauteur}`, class: "histogramme", role: "img", "aria-label": `Histogramme de ${nom}` });
  racine.append(svg("line", { x1: marge, y1: hauteur - marge, x2: largeur - marge, y2: hauteur - marge }));
  h.effectifs.forEach((effectif, i) => {
    const haut = ((hauteur - 2 * marge) * effectif) / max;
    const rect = svg("rect", { x: marge + i * pas + 1, y: hauteur - marge - haut, width: Math.max(1, pas - 2), height: haut });
    rect.append(svg("title", {}, `${lire(h.bornes[i])} à ${lire(h.bornes[i + 1])} : ${effectif} comptes-jours`));
    racine.append(rect);
  });
  const etiquettes = Math.min(h.bornes.length, 8);
  for (let k = 0; k < etiquettes; k++) {
    const i = Math.round((k * (h.bornes.length - 1)) / Math.max(1, etiquettes - 1));
    racine.append(svg("text", { x: marge + i * pas, y: hauteur - marge + 16, "text-anchor": "middle" }, lire(h.bornes[i])));
  }
  racine.append(svg("text", { x: marge, y: 14 }, `${metrique(nom).libelle} : au plus ${max} comptes-jours par classe${h.hors_bornes ? `, ${h.hors_bornes} hors bornes` : ""}`));
  return racine;
}

// ---------------------------------------------------------------------------
// Demarrage
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Flotte : rapport du matin, organisateurs, affectations (2026-12-02, T1)
// ---------------------------------------------------------------------------

const tableau = (entetes, lignes) =>
  el(
    "div",
    { class: "tableau-defilant" },
    el(
      "table",
      {},
      el("thead", {}, el("tr", {}, entetes.map((t) => (typeof t === "string" ? el("th", {}, t) : el("th", { class: "nombre" }, t.nombre))))),
      el("tbody", {}, lignes),
    ),
  );
const carte = (libelle, valeur) => el("div", { class: "carte" }, el("div", { class: "libelle" }, libelle), el("div", { class: "valeur" }, valeur));
const avecSigne = (n) => (n === null || n === undefined ? "" : ` (${n > 0 ? "+" : ""}${n})`);

function hier() {
  const jour = new Date();
  jour.setDate(jour.getDate() - 1);
  return `${jour.getFullYear()}-${String(jour.getMonth() + 1).padStart(2, "0")}-${String(jour.getDate()).padStart(2, "0")}`;
}

async function chargerFlotte() {
  if (!$("#rapport-jour").value) $("#rapport-jour").value = hier();
  await Promise.all([lireRapport(), chargerStatuts(), chargerOrganisateurs(), chargerAffectations()]);
}

// Le statut et la quarantaine de chaque compte (D7, 2026-12-18).
const STATUTS = {
  non_demarre: ["pas commencé", "info"],
  warmup: ["warmup", "succes"],
  daily: ["daily", "succes"],
  flagge: ["flaggé", "alerte"],
  deconnecte: ["déconnecté", "alerte"],
};

const dateLisible = (iso) => new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });

async function chargerStatuts() {
  const zone = $("#statuts");
  const [statuts, quarantaines] = await Promise.all([api("GET", "/flotte/statuts"), api("GET", "/flotte/quarantaines")]);
  if (!statuts.ok || !quarantaines.ok) {
    remplir(zone, messageErreurs(statuts.ok ? quarantaines : statuts));
    return;
  }
  if (!statuts.donnees.length) {
    remplir(zone, el("p", { class: "discret" }, "Aucun compte affecté."));
    return;
  }
  const dossiers = Object.fromEntries(quarantaines.donnees.map((d) => [d.compte, d]));
  remplir(
    zone,
    tableau(
      ["Compte", "Statut", "Jour", "Quarantaine", { nombre: "Incidents de suite" }, "Dernière vérification", ""],
      statuts.donnees.map((c) => {
        const [libelle, ton] = STATUTS[c.statut] || [c.statut, "info"];
        const dossier = dossiers[c.compte];
        const gel = dossier ? dossier.quarantaine : null;
        return el(
          "tr",
          {},
          el("td", {}, el("code", {}, c.compte), el("div", { class: "discret" }, `@${c.pseudo}`)),
          el("td", {}, el("span", { class: `puce ${ton}` }, libelle), c.detail ? el("div", { class: "discret" }, c.detail) : null),
          el("td", {}, `J${c.jour_protocole}`),
          el(
            "td",
            {},
            gel ? el("span", { class: "puce alerte" }, "en quarantaine") : "—",
            gel ? el("div", { class: "discret" }, `${gel.raison} (par ${gel.par}, depuis le ${dateLisible(gel.depuis)})`) : null,
            dossier && dossier.derniers_incidents.length
              ? el("details", {}, el("summary", {}, "Derniers incidents"), el("ul", {}, dossier.derniers_incidents.map((i) => el("li", {}, `${i.jour}, session ${i.session} : ${i.detail}`))))
              : null,
          ),
          el("td", { class: "nombre" }, dossier ? `${dossier.incidents_de_suite} / ${dossier.seuil}` : "—"),
          el("td", {}, c.verification ? `${c.verification.suivi_ali ? c.verification.statut_ali : "non suivi par ALI"}, ${dateLisible(c.verification.verifie_le)}` : "jamais"),
          el(
            "td",
            {},
            gel
              ? el("button", { class: "petit", onclick: (e) => leverQuarantaine(c.compte, e.currentTarget) }, "Lever")
              : el("button", { class: "petit", onclick: (e) => geler(c.compte, e.currentTarget) }, "Geler"),
          ),
        );
      }),
    ),
  );
}

async function geler(compte, bouton) {
  const raison = (prompt(`Geler ${compte} : plus aucune session tant qu'on ne l'a pas levée. Pourquoi ?`) || "").trim();
  if (!raison) return;
  await avecAttente(bouton, async () => {
    const r = await api("PUT", "/comptes/{compte}/quarantaine", { params: { compte }, corps: { raison } });
    remplir($("#statuts-resultat"), r.ok ? message("succes", `${compte} est en quarantaine.`) : messageErreurs(r));
    await chargerStatuts();
  });
}

async function leverQuarantaine(compte, bouton) {
  const raison = (prompt(`Lever la quarantaine de ${compte} : ses sessions reprendront. Pourquoi peut-il repartir ?`) || "").trim();
  if (!raison) return;
  await avecAttente(bouton, async () => {
    const r = await api("DELETE", "/comptes/{compte}/quarantaine", { params: { compte }, requete: { raison } });
    remplir($("#statuts-resultat"), r.ok ? message("succes", `Quarantaine de ${compte} levée.`) : messageErreurs(r));
    await chargerStatuts();
  });
}

async function verifierStatuts(bouton) {
  await avecAttente(bouton, async () => {
    const r = await api("POST", "/flotte/statuts/verification", { corps: {} });
    const n = r.ok ? r.donnees.changements.length : 0;
    remplir($("#statuts-resultat"), r.ok ? message("succes", n ? `${n} compte(s) ont changé de santé.` : "Vérification faite, aucun changement.") : messageErreurs(r));
    await chargerStatuts();
  });
}

async function lireRapport(evenement) {
  if (evenement) evenement.preventDefault();
  const zone = $("#rapport");
  remplir(zone, el("p", { class: "discret" }, "Lecture du rapport…"));
  const r = await api("GET", "/flotte/rapport", {
    requete: { jour: $("#rapport-jour").value || null, sans_reseau: $("#rapport-sans-reseau").checked },
  });
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  const d = r.donnees;
  const agence = d.agence;
  remplir(
    zone,
    el(
      "div",
      { class: "puces" },
      el("span", { class: `puce ${d.au_vert ? "succes" : "alerte"}` }, d.au_vert ? "tout est au vert" : `${d.alertes.length} alerte(s)`),
      el("span", { class: "puce info" }, `journée du ${d.jour}`),
    ),
    d.alertes.length
      ? el("div", { class: "message alerte", role: "alert" }, el("strong", {}, "À regarder"), el("ul", {}, d.alertes.map((a) => el("li", {}, a))))
      : null,
    d.erreurs.length
      ? el("div", { class: "message info" }, el("strong", {}, "ALI n'a pas tout rendu"), el("ul", {}, d.erreurs.map((e) => el("li", {}, e))))
      : null,
    agence
      ? el(
          "div",
          { class: "cartes" },
          carte("Crédits de l'agence aujourd'hui", `${formaterNombre(agence.credits_du_jour, 0)} / ${formaterNombre(agence.forfait_inclus, 0)}`),
          ...Object.entries(d.telephones).map(([tel, t]) => carte(`Crédits du jour, ${tel}`, formaterNombre(t.credits_du_jour, 0))),
        )
      : null,
    d.comptes.length
      ? tableau(
          ["Compte", "Téléphone", "Jour", "Journée", { nombre: "Sessions" }, { nombre: "Minutes" }, { nombre: "Publications" }, { nombre: "Échecs" }, "Abonnés", "Actions uniques"],
          d.comptes.map((c) => {
            const insta = d.instagram[c.compte];
            const s = c.sessions;
            return el(
              "tr",
              {},
              el("td", {}, el("code", {}, c.compte), c.pseudo ? el("div", { class: "discret" }, `@${c.pseudo}`) : null),
              el("td", {}, el("code", {}, c.telephone)),
              el("td", {}, `J${c.jour_protocole}`),
              el("td", {}, c.journee),
              el("td", { class: "nombre" }, s ? `${s.faites} / ${s.prevues}${s.manquees ? `, ${s.manquees} manquée(s)` : ""}` : "—"),
              el("td", { class: "nombre" }, s ? formaterNombre(c.minutes_jouees, 1) : "—"),
              el("td", { class: "nombre" }, s ? String(c.publications_emises) : "—"),
              el("td", { class: "nombre" }, c.captures_d_echec ?? "—"),
              el("td", {}, insta ? `${formaterNombre(insta.abonnes, 0)}${avecSigne(insta.variation_24h)}` : "—"),
              el("td", {}, (c.actions_uniques_faites || []).join(", ") || "—"),
            );
          }),
        )
      : el("p", { class: "discret" }, "Aucun compte affecté."),
    d.sessions_proches.length
      ? el(
          "details",
          {},
          el("summary", {}, `${d.sessions_proches.length} début(s) de session proches dans une même niche`),
          el("ul", {}, d.sessions_proches.map((p) => el("li", {}, `${p.niche} : ${p.comptes.join(" et ")}, à ${formaterNombre(p.ecart_min, 1)} min d'écart`))),
        )
      : null,
    el("details", {}, el("summary", {}, "Résumé texte"), el("pre", {}, (d.resume || []).join("\n"))),
  );
}

async function chargerOrganisateurs() {
  const zone = $("#organisateurs");
  const r = await api("GET", "/organisateur");
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  if (!r.donnees.length) {
    remplir(zone, el("p", { class: "discret" }, "Aucun téléphone ne porte de compte : affectez-en un plus bas."));
    return;
  }
  remplir(
    zone,
    r.donnees.map(({ organisateur: o, comptes }) =>
      el(
        "div",
        { class: "carte" },
        el(
          "div",
          { class: "groupe-boutons" },
          el("strong", {}, el("code", {}, o.telephone)),
          el("span", { class: `puce ${o.actif ? "succes" : "info"}` }, o.actif ? `tourne depuis ${o.depuis ?? "?"}` : "arrêté"),
          o.en_relance ? el("span", { class: "puce alerte" }, "en relance") : null,
          o.actif
            ? el("button", { onclick: (e) => arreterOrganisateur(o.telephone, e.currentTarget) }, "Arrêter")
            : el("button", { class: "principal", onclick: (e) => lancerOrganisateur(o.telephone, e.currentTarget) }, "Lancer"),
        ),
        comptes.map((c) =>
          el(
            "div",
            {},
            el("p", { class: "discret" }, `${c.compte} : J${c.numero}, ${c.jour} (${c.fuseau})${c.journee_ouverte ? (c.close ? ", journée close" : ", journée ouverte") : ", pas de journée"}`),
            c.sessions.length
              ? tableau(
                  ["Session", "Créneau", "Début", { nombre: "Durée" }, "Statut", "Détail"],
                  c.sessions.map((s) =>
                    el("tr", {}, el("td", {}, String(s.rang)), el("td", {}, s.creneau), el("td", {}, s.debut ?? "—"), el("td", { class: "nombre" }, `${formaterNombre(s.duree_min, 1)} min`), el("td", {}, s.statut), el("td", {}, s.detail || "")),
                  ),
                )
              : null,
          ),
        ),
      ),
    ),
  );
}

async function lancerOrganisateur(telephoneVise, bouton) {
  const plafond = Number($("#organisateur-plafond").value) || 6000;
  if (!confirm(`Lancer l'organisateur de ${telephoneVise} ? Il jouera les vraies journées de ses comptes, au plus ${plafond} crédits par jour.`)) return;
  await avecAttente(bouton, async () => {
    const r = await api("POST", "/organisateur/{telephone}", { params: { telephone: telephoneVise }, corps: { plafond_credits: plafond } });
    remplir($("#organisateurs-resultat"), r.ok ? message("succes", `Organisateur de ${telephoneVise} lancé.`) : messageErreurs(r));
    await chargerOrganisateurs();
  });
}

async function arreterOrganisateur(telephoneVise, bouton) {
  if (!confirm(`Arrêter l'organisateur de ${telephoneVise} ? Instagram se fermera ; la journée reprendra au prochain lancement.`)) return;
  await avecAttente(bouton, async () => {
    const r = await api("DELETE", "/organisateur/{telephone}", { params: { telephone: telephoneVise } });
    remplir($("#organisateurs-resultat"), r.ok ? message("succes", `Organisateur de ${telephoneVise} arrêté.`) : messageErreurs(r));
    await chargerOrganisateurs();
  });
}

async function chargerAffectations() {
  const zone = $("#affectations");
  const r = await api("GET", "/affectations");
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  if (!r.donnees.length) {
    remplir(zone, el("p", { class: "discret" }, "Aucune affectation."));
    return;
  }
  remplir(
    zone,
    tableau(
      ["Compte", "Téléphone", "Pseudo", "Fuseau", "Jour 0", "Niche", "Modèle", ""],
      r.donnees.map((a) =>
        el(
          "tr",
          {},
          el("td", {}, el("code", {}, a.compte)),
          el("td", {}, el("code", {}, a.telephone)),
          el("td", {}, `@${a.pseudo}`),
          el("td", {}, a.fuseau),
          el("td", {}, a.debut),
          el("td", {}, a.niche ?? "—"),
          el("td", {}, a.modele ?? "—"),
          el(
            "td",
            {},
            el("button", { class: "petit", onclick: () => remplirAffectation(a) }, "Modifier"),
            " ",
            el("button", { class: "petit", onclick: (e) => retirerAffectation(a.compte, e.currentTarget) }, "Retirer"),
          ),
        ),
      ),
    ),
  );
}

function remplirAffectation(a) {
  $("#affectation-compte").value = a.compte;
  $("#affectation-telephone").value = a.telephone;
  $("#affectation-pseudo").value = a.pseudo;
  $("#affectation-fuseau").value = a.fuseau;
  $("#affectation-debut").value = a.debut;
  $("#affectation-niche").value = a.niche ?? "";
  $("#affectation-modele").value = a.modele ?? "";
  $("#affectation-remplacer").checked = true;
  $("#affectation-compte").focus();
}

async function affecter(evenement) {
  evenement.preventDefault();
  const valeur = (id) => $(id).value.trim() || null;
  const compte = valeur("#affectation-compte");
  const corps = {
    telephone: valeur("#affectation-telephone"),
    pseudo: (valeur("#affectation-pseudo") || "").replace(/^@/, ""),
    fuseau: valeur("#affectation-fuseau") || "America/Chicago",
    debut: valeur("#affectation-debut"),
    niche: valeur("#affectation-niche"),
    modele: valeur("#affectation-modele"),
    remplacer: $("#affectation-remplacer").checked,
  };
  const r = await api("PUT", "/affectations/{compte}", { params: { compte }, corps });
  remplir($("#affectations-resultat"), r.ok ? message("succes", `${compte} affecté à ${corps.telephone}.`) : messageErreurs(r));
  if (r.ok) await Promise.all([chargerAffectations(), chargerOrganisateurs()]);
}

async function retirerAffectation(compte, bouton) {
  if (!confirm(`Retirer ${compte} de son téléphone ? Son état au dépôt reste intact.`)) return;
  await avecAttente(bouton, async () => {
    const r = await api("DELETE", "/affectations/{compte}", { params: { compte } });
    remplir($("#affectations-resultat"), r.ok ? message("succes", `${compte} retiré.`) : messageErreurs(r));
    await Promise.all([chargerAffectations(), chargerOrganisateurs()]);
  });
}

// ---------------------------------------------------------------------------
// Contenu : bibliotheque, vignettes, stats Instagram (2026-12-02, T1)
// ---------------------------------------------------------------------------

const ticketImages = { valeur: null, jusqua: 0 };

async function suffixeTicket() {
  // Un seul ticket pour toutes les vignettes de l'affichage : il vaut deux minutes.
  if (!session.jeton) return "";
  if (!ticketImages.valeur || performance.now() > ticketImages.jusqua) {
    const r = await api("POST", "/auth/ticket");
    ticketImages.valeur = r.ok ? r.donnees.ticket : null;
    ticketImages.jusqua = performance.now() + 90_000;
  }
  return ticketImages.valeur ? `&ticket=${encodeURIComponent(ticketImages.valeur)}` : "";
}

async function chargerContenu() {
  await Promise.all([chargerBibliotheque(), lireStats()]);
}

async function chargerBibliotheque() {
  const r = await api("GET", "/bibliotheque");
  if (!r.ok) {
    remplir($("#bibliotheque-stock"), messageErreurs(r));
    remplir($("#bibliotheque"));
    return;
  }
  const d = r.donnees;
  const types = [...new Set(d.comptes.flatMap((c) => Object.keys(c.restantes)))];
  remplir(
    $("#bibliotheque-stock"),
    el("p", { class: "discret" }, `${d.sources} source(s) dans `, el("code", {}, d.dossier)),
    d.comptes.length
      ? tableau(
          ["Compte", "Modèle", { nombre: "Publiées" }, ...types.map((t) => ({ nombre: `${t} restant(s)` }))],
          d.comptes.map((c) =>
            el(
              "tr",
              {},
              el("td", {}, el("code", {}, c.compte)),
              el("td", {}, c.modele),
              el("td", { class: "nombre" }, String(c.publiees)),
              types.map((t) => {
                const n = c.restantes[t];
                return el("td", { class: `nombre${n === 0 ? " epuise" : ""}` }, n === undefined ? "—" : String(n));
              }),
            ),
          ),
        )
      : el("p", { class: "discret" }, "Aucun compte affecté n'a de modèle."),
  );
  const ticket = await suffixeTicket();
  remplir(
    $("#bibliotheque"),
    d.modeles.map((m) =>
      el(
        "details",
        { class: "modele", open: d.modeles.length === 1 },
        el("summary", {}, el("strong", {}, m.modele), " ", el("span", { class: "discret" }, m.types.map((t) => `${t.sources.length} ${t.type}`).join(", "))),
        m.types.map((t) =>
          el(
            "div",
            {},
            el("h3", {}, t.type),
            el(
              "div",
              { class: "sources" },
              t.sources.map((s) =>
                el(
                  "figure",
                  { class: "source" },
                  el(
                    "div",
                    { class: "vignettes" },
                    s.images.length
                      ? s.images.slice(0, 4).map((rang) =>
                          el("img", {
                            src: `/bibliotheque/vignette?source=${encodeURIComponent(s.identifiant)}&rang=${rang}${ticket}`,
                            alt: s.fichiers[rang],
                            loading: "lazy",
                          }),
                        )
                      : el("div", { class: "sans-vignette" }, s.fichiers.join(", ") || "aucun fichier"),
                  ),
                  el(
                    "figcaption",
                    {},
                    el("code", {}, s.identifiant.split("/").pop()),
                    s.fichiers.length > 1 ? el("span", { class: "discret" }, ` · ${s.fichiers.length} fichiers`) : null,
                    s.legende ? el("div", { class: "legende" }, s.legende) : null,
                    s.publications.length
                      ? el("ul", { class: "publications" }, s.publications.map((p) => el("li", {}, `${p.compte}, ${p.date}, ${p.issue ?? "réservée"}`)))
                      : el("div", { class: "discret" }, "jamais publiée"),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

async function lireStats(evenement) {
  if (evenement) evenement.preventDefault();
  const fenetre = $("#stats-fenetre").value;
  const [comptes, publications] = await Promise.all([
    api("GET", "/stats/comptes", { requete: { fenetre } }),
    api("GET", "/stats/publications", { requete: { fenetre, pseudo: $("#stats-pseudo").value || null, tri: $("#stats-tri").value, limite: 50 } }),
  ]);
  if (!comptes.ok) {
    // Sans cle ALI, les deux appels refusent pour la meme raison : un seul message.
    remplir($("#stats-comptes"), messageErreurs(comptes));
    remplir($("#stats-publications"));
    return;
  } else {
    const choix = $("#stats-pseudo");
    const avant = choix.value;
    remplir(choix, el("option", { value: "" }, "tous"), comptes.donnees.map((c) => el("option", { value: c.pseudo }, `@${c.pseudo}`)));
    choix.value = avant;
    remplir(
      $("#stats-comptes"),
      comptes.donnees.length
        ? tableau(
            ["Compte", "Statut", { nombre: "Abonnés" }, { nombre: "Publications" }, { nombre: "Vues" }, { nombre: "Nouvelles vues" }, "Lu le"],
            comptes.donnees.map((c) =>
              el(
                "tr",
                {},
                el("td", {}, `@${c.pseudo}`),
                el("td", {}, el("span", { class: `puce ${c.statut === "active" ? "succes" : "alerte"}` }, c.statut)),
                el("td", { class: "nombre" }, `${formaterNombre(c.abonnes, 0)}${avecSigne(c.variation_abonnes)}`),
                el("td", { class: "nombre" }, formaterNombre(c.publications, 0)),
                el("td", { class: "nombre" }, formaterNombre(c.vues, 0)),
                el("td", { class: "nombre" }, formaterNombre(c.nouvelles_vues, 0)),
                el("td", {}, c.lu_le ?? "—"),
              ),
            ),
          )
        : el("p", { class: "discret" }, "ALI ne suit aucun compte."),
    );
  }
  if (!publications.ok) {
    remplir($("#stats-publications"), messageErreurs(publications));
    return;
  }
  const liste = publications.donnees.publications;
  remplir(
    $("#stats-publications"),
    el("h3", {}, "Publications"),
    liste.length
      ? tableau(
          ["Compte", "Genre", "Publiée le", { nombre: "Vues" }, { nombre: "Likes" }, { nombre: "Commentaires" }, "Légende"],
          liste.map((p) =>
            el(
              "tr",
              {},
              el("td", {}, `@${p.pseudo}`),
              el("td", {}, /^https:\/\/(www\.)?instagram\.com\//.test(p.url || "") ? el("a", { href: p.url, target: "_blank", rel: "noopener noreferrer" }, p.genre) : p.genre),
              el("td", {}, p.publiee_le ?? "—"),
              el("td", { class: "nombre" }, `${formaterNombre(p.vues, 0)}${avecSigne(p.nouvelles_vues)}`),
              el("td", { class: "nombre" }, formaterNombre(p.likes, 0)),
              el("td", { class: "nombre" }, formaterNombre(p.commentaires, 0)),
              el("td", {}, (p.legende || "").slice(0, 120)),
            ),
          ),
        )
      : el("p", { class: "discret" }, "Aucune publication suivie sur la fenêtre."),
    publications.donnees.tronque ? el("p", { class: "discret" }, "Liste tronquée à 50.") : null,
  );
}

// ---------------------------------------------------------------------------
// Telephones : flux relaye par le serveur, prise de main, actions
// ---------------------------------------------------------------------------

const telephone = {
  identifiant: null,
  plateforme: null,
  mainPrise: false,
  fluxMax: 600,     // secondes, lues dans GET /appareils/{identifiant}
  fluxDebut: null,
  minuterie: null,
  appui: null,      // le poser en cours, pour distinguer tap, appui long et balayage
  dernierDefilement: 0,
};

function activerPilotage() {
  document.querySelectorAll("#onglet-telephones .pilotage").forEach((b) => (b.disabled = !telephone.mainPrise));
  $("#telephone-ecran").classList.toggle("pilotable", telephone.mainPrise);
}

async function chargerTelephones() {
  const r = await api("GET", "/appareils");
  const choix = $("#telephone-choix");
  if (!r.ok) {
    remplir($("#telephone-resultat"), messageErreurs(r));
    return;
  }
  const avant = choix.value;
  remplir(
    choix,
    r.donnees.map((t) => el("option", { value: t.identifiant }, `${t.nom}${t.en_ligne ? "" : " (hors ligne)"}`)),
  );
  if (avant && r.donnees.some((t) => t.identifiant === avant)) choix.value = avant;
  telephone.identifiant = choix.value || null;
  telephone.plateforme = r.donnees.length ? r.donnees[0].plateforme : null;
  remplir(
    $("#telephone-avertissement"),
    telephone.plateforme === "rejeu"
      ? message("succes", "Rejeu : écran synthétique, aucun téléphone touché, aucun crédit dépensé.")
      : message("alerte", "Ces téléphones portent des comptes Instagram réels. Le flux coûte 20 crédits par minute, une capture 10, une action 2. Chaque action passe au journal du serveur."),
  );
  if (telephone.identifiant) await decrireTelephone();
}

async function decrireTelephone() {
  if (!telephone.identifiant) return;
  const r = await api("GET", "/appareils/{identifiant}", { params: { identifiant: telephone.identifiant } });
  if (!r.ok) {
    remplir($("#telephone-detail"), messageErreurs(r));
    return;
  }
  const d = r.donnees;
  const tenu = { libre: "libre", nous: "tenu par ce serveur", personne: "tenu par une personne", automate: "tenu par une automatisation" };
  remplir(
    $("#telephone-puces"),
    el("span", { class: `puce ${d.en_ligne ? "succes" : "erreur"}` }, d.en_ligne ? "en ligne" : "hors ligne"),
    el("span", { class: `puce ${d.diffuse ? "succes" : "alerte"}` }, d.diffuse ? "écran diffusé" : "écran non diffusé"),
    el("span", { class: `puce ${d.controle === "personne" || d.controle === "automate" ? "alerte" : "info"}` }, tenu[d.controle] || d.controle),
  );
  telephone.mainPrise = d.session !== null;
  telephone.fluxMax = d.flux.duree_max_s;
  const credits = Object.values(d.consommation.compteurs || {}).reduce((a, b) => a + b, 0);
  const carte = (libelle, valeur) => el("div", { class: "carte" }, el("div", { class: "libelle" }, libelle), el("div", { class: "valeur" }, valeur));
  remplir(
    $("#telephone-detail"),
    carte("Capture", `${d.capacites.largeur} × ${d.capacites.hauteur}`),
    carte("Crédits du jour", formaterNombre(credits, 0)),
    carte("Session", d.session ? `${d.session.etiquette}, rendue dans ${Math.round(d.session.rendue_dans_s)} s sans action` : "aucune"),
    carte("Flux", d.flux.spectateurs ? `${d.flux.spectateurs} spectateur(s)` : "fermé"),
  );
  activerPilotage();
  chargerMedias();
}

// ---------------------------------------------------------------------------
// Medias deposes dans la galerie du telephone (2026-12-02, T1)
// ---------------------------------------------------------------------------

async function chargerMedias() {
  if (!telephone.identifiant) return;
  const r = await api("GET", "/appareils/{identifiant}/medias", { params: { identifiant: telephone.identifiant } });
  const zone = $("#medias");
  if (!r.ok) {
    remplir(zone, messageErreurs(r));
    return;
  }
  remplir(
    zone,
    r.donnees.length
      ? tableau(
          ["Référence", "Statut", "Dans la galerie", ""],
          r.donnees.map((m) =>
            el(
              "tr",
              {},
              el("td", {}, el("code", {}, m.reference)),
              el("td", {}, m.statut, m.erreur ? el("div", { class: "discret" }, m.erreur) : null),
              el("td", {}, m.present ? "oui" : "non"),
              el("td", {}, m.present ? el("button", { class: "petit", onclick: (e) => retirerMedia(m.reference, e.currentTarget) }, "Retirer") : null),
            ),
          ),
        )
      : el("p", { class: "discret" }, "Aucun média déposé par nous."),
  );
}

async function deposerMedia(bouton) {
  const fichier = $("#media-fichier").files[0];
  if (!fichier || !telephone.identifiant) {
    remplir($("#medias-resultat"), message("alerte", "Choisissez d'abord un fichier et un téléphone."));
    return;
  }
  if (!confirm(`Déposer ${fichier.name} dans la galerie de ${telephone.identifiant} ? 50 crédits, et des minutes d'attente.`)) return;
  remplir($("#medias-resultat"), message("info", `Dépôt de ${fichier.name} en cours, la livraison prend des minutes…`));
  await avecAttente(bouton, async () => {
    const r = await api("POST", "/appareils/{identifiant}/medias", { params: { identifiant: telephone.identifiant }, requete: { nom: fichier.name }, fichier });
    remplir($("#medias-resultat"), r.ok ? message("succes", `Déposé : référence ${r.donnees.reference}.`) : messageErreurs(r));
    await chargerMedias();
  });
}

async function retirerMedia(reference, bouton) {
  if (!confirm(`Retirer ${reference} de la galerie de ${telephone.identifiant} ?`)) return;
  await avecAttente(bouton, async () => {
    const r = await api("DELETE", "/appareils/{identifiant}/medias/{reference}", { params: { identifiant: telephone.identifiant, reference } });
    remplir($("#medias-resultat"), r.ok ? message("succes", `${reference} retiré.`) : messageErreurs(r));
    await chargerMedias();
  });
}

function afficherEcran(source) {
  const image = $("#telephone-ecran");
  image.src = source;
  image.hidden = false;
  $("#telephone-ecran-vide").hidden = true;
}

function arreterFlux() {
  const image = $("#telephone-ecran");
  if (telephone.minuterie) clearInterval(telephone.minuterie);
  telephone.minuterie = null;
  telephone.fluxDebut = null;
  $("#telephone-minuteur").textContent = "";
  if (image.src.includes("/flux")) image.src = "data:,";
}

async function regarderFlux() {
  if (!telephone.identifiant) return;
  arreterFlux();
  afficherEcran(await urlImage(`/appareils/${encodeURIComponent(telephone.identifiant)}/flux?t=${Date.now()}`));
  telephone.fluxDebut = Date.now();
  telephone.minuterie = setInterval(() => {
    const reste = Math.max(0, telephone.fluxMax - (Date.now() - telephone.fluxDebut) / 1000);
    $("#telephone-minuteur").textContent = `flux coupé dans ${Math.floor(reste / 60)} min ${String(Math.floor(reste % 60)).padStart(2, "0")} s`;
    if (reste <= 0) arreterFlux();
  }, 1000);
  setTimeout(decrireTelephone, 1500);
}

async function prendreCapture() {
  if (!telephone.identifiant) return;
  arreterFlux();
  afficherEcran(await urlImage(`/appareils/${encodeURIComponent(telephone.identifiant)}/capture?t=${Date.now()}`));
}

async function prendreMain(bouton) {
  if (!telephone.identifiant) return;
  const r = await avecAttente(bouton, () =>
    api("POST", "/appareils/{identifiant}/session", { params: { identifiant: telephone.identifiant }, corps: { etiquette: "insta-sender site" } }),
  );
  remplir($("#telephone-resultat"), r.ok ? message("succes", "Main prise : l'équipe voit « insta-sender site » sur ce téléphone.") : messageErreurs(r));
  await decrireTelephone();
}

async function rendreMain(bouton) {
  if (!telephone.identifiant) return;
  const r = await avecAttente(bouton, () => api("DELETE", "/appareils/{identifiant}/session", { params: { identifiant: telephone.identifiant } }));
  remplir($("#telephone-resultat"), r.ok ? message("succes", "Main rendue.") : messageErreurs(r));
  await decrireTelephone();
}

async function agir(action) {
  if (!telephone.identifiant) return;
  if (!telephone.mainPrise) {
    remplir($("#telephone-resultat"), message("alerte", "Prendre la main d'abord."));
    return;
  }
  const r = await api("POST", "/appareils/{identifiant}/actions", { params: { identifiant: telephone.identifiant }, corps: action });
  if (r.ok) {
    const accuse = r.donnees.confirme ? "accusée par l'appareil" : "envoyée, non confirmée";
    remplir($("#telephone-resultat"), message("succes", `${action.type} : ${accuse}. Seule l'image dit si l'écran a changé.`));
    return;
  }
  if (r.erreurs.some((e) => e.code === "appareil.session_requise" || e.code === "appareil.controle_repris")) {
    telephone.mainPrise = false;
    activerPilotage();
  }
  remplir($("#telephone-resultat"), messageErreurs(r));
}

// Coordonnees affichees vers pixels de la capture, d'apres la taille reelle de l'image.
function versCapture(evenement) {
  const image = $("#telephone-ecran");
  const cadre = image.getBoundingClientRect();
  const echelle = Math.min(cadre.width / image.naturalWidth, cadre.height / image.naturalHeight);
  const decalageX = (cadre.width - image.naturalWidth * echelle) / 2;
  const decalageY = (cadre.height - image.naturalHeight * echelle) / 2;
  const x = Math.round((evenement.clientX - cadre.left - decalageX) / echelle);
  const y = Math.round((evenement.clientY - cadre.top - decalageY) / echelle);
  return {
    x: Math.min(image.naturalWidth - 1, Math.max(0, x)),
    y: Math.min(image.naturalHeight - 1, Math.max(0, y)),
  };
}

function brancherEcran() {
  const image = $("#telephone-ecran");
  const pret = () => telephone.mainPrise && image.naturalWidth > 0;
  image.addEventListener("pointerdown", (e) => {
    if (!pret()) return;
    e.preventDefault();
    image.setPointerCapture(e.pointerId);
    telephone.appui = { ...versCapture(e), instant: performance.now(), clientX: e.clientX, clientY: e.clientY };
  });
  image.addEventListener("pointerup", (e) => {
    const appui = telephone.appui;
    telephone.appui = null;
    if (!appui || !pret()) return;
    const fin = versCapture(e);
    const distance = Math.hypot(e.clientX - appui.clientX, e.clientY - appui.clientY);
    const duree = performance.now() - appui.instant;
    if (distance < 8) {
      agir(duree > 500
        ? { type: "appui_long", x: appui.x, y: appui.y, appui_ms: Math.min(10000, Math.round(duree)) }
        : { type: "tap", x: appui.x, y: appui.y });
    } else {
      agir({ type: "balayage", x1: appui.x, y1: appui.y, x2: fin.x, y2: fin.y });
    }
  });
  image.addEventListener("pointercancel", () => (telephone.appui = null));
  image.addEventListener(
    "wheel",
    (e) => {
      if (!pret()) return;
      e.preventDefault();
      const maintenant = performance.now();
      if (maintenant - telephone.dernierDefilement < 800) return;
      telephone.dernierDefilement = maintenant;
      const point = versCapture(e);
      const dy = Math.max(-600, Math.min(600, Math.round(e.deltaY * 2))) || (e.deltaY > 0 ? 200 : -200);
      agir({ type: "defilement", x: point.x, y: point.y, dy });
    },
    { passive: false },
  );
  image.addEventListener("error", () => {
    if (!image.src.startsWith("data:")) {
      remplir($("#telephone-resultat"), message("alerte", "Image interrompue : flux coupé, durée maximale atteinte, ou téléphone indisponible."));
      decrireTelephone();
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[role=tab]").forEach((b) => b.addEventListener("click", () => ouvrirOnglet(b.dataset.onglet)));
  document.querySelectorAll(".sous-onglets button").forEach((b) => b.addEventListener("click", () => ouvrirVue(b.dataset.vue)));

  $("#etat-rafraichir").addEventListener("click", chargerEtat);
  $("#regles-relire").addEventListener("click", chargerDocument);
  $("#inspecteur").addEventListener("submit", (e) => {
    e.preventDefault();
    try {
      inspecter(texteVersChemin($("#inspecteur-chemin").value));
    } catch (erreur) {
      remplir($("#inspecteur-resultat"), message("erreur", String(erreur)));
    }
  });
  $("#operation-type").addEventListener("change", basculerValeur);
  $("#operation").addEventListener("submit", (e) => {
    e.preventDefault();
    try {
      const op = $("#operation-type").value;
      const operation = { op, chemin: texteVersChemin($("#operation-chemin").value) };
      if (op !== "supprimer") operation.valeur = lireValeur($("#operation-valeur").value);
      ajouterAuLot(operation);
    } catch (erreur) {
      remplir($("#lot-resultat"), message("erreur", `Chemin illisible : ${erreur.message}`));
    }
  });
  $("#lot-apercu").addEventListener("click", (e) => envoyerLot(true, e.currentTarget));
  $("#lot-appliquer").addEventListener("click", (e) => envoyerLot(false, e.currentTarget));
  $("#lot-vider").addEventListener("click", () => { etat.lot = []; rendreLot(); remplir($("#lot-resultat")); });
  $("#conflit").addEventListener("click", (e) => provoquerConflit(e.currentTarget));
  $("#texte-valider").addEventListener("click", (e) => validerTexte(e.currentTarget));
  $("#texte-apercu").addEventListener("click", (e) => remplacerTexte(true, e.currentTarget));
  $("#texte-remplacer").addEventListener("click", (e) => remplacerTexte(false, e.currentTarget));
  $("#rapport-formulaire").addEventListener("submit", lireRapport);
  $("#statuts-relire").addEventListener("click", chargerStatuts);
  $("#statuts-verifier").addEventListener("click", (e) => verifierStatuts(e.currentTarget));
  $("#organisateurs-relire").addEventListener("click", chargerOrganisateurs);
  $("#affectations-relire").addEventListener("click", chargerAffectations);
  $("#affectation").addEventListener("submit", affecter);
  $("#bibliotheque-relire").addEventListener("click", chargerBibliotheque);
  $("#stats-formulaire").addEventListener("submit", lireStats);
  $("#medias-relire").addEventListener("click", chargerMedias);
  $("#media-deposer").addEventListener("click", (e) => deposerMedia(e.currentTarget));
  $("#comptes-relire").addEventListener("click", chargerComptes);
  $("#comptes-inconnu").addEventListener("click", () => lireCompte("compte_qui_n_existe_pas", null));
  $("#parametres-relire").addEventListener("click", chargerParametres);
  $("#parametres-verifier").addEventListener("click", (e) => ecrireParametres(true, e.currentTarget));
  $("#parametres-ecrire").addEventListener("click", (e) => ecrireParametres(false, e.currentTarget));
  $("#simulation").addEventListener("submit", lancerSimulation);
  $("#simulations-relire").addEventListener("click", chargerSimulations);
  $("#journal-vider").addEventListener("click", () => { etat.journal = []; $("#compteur-journal").textContent = "0"; rendreJournal(); });
  $("#telephones-relire").addEventListener("click", chargerTelephones);
  $("#telephone-choix").addEventListener("change", (e) => { arreterFlux(); telephone.identifiant = e.currentTarget.value; decrireTelephone(); });
  $("#telephone-regarder").addEventListener("click", regarderFlux);
  $("#telephone-arreter").addEventListener("click", () => { arreterFlux(); setTimeout(decrireTelephone, 1000); });
  $("#telephone-capture").addEventListener("click", prendreCapture);
  $("#telephone-prendre").addEventListener("click", (e) => prendreMain(e.currentTarget));
  $("#telephone-rendre").addEventListener("click", (e) => rendreMain(e.currentTarget));
  $("#telephone-accueil").addEventListener("click", () => agir({ type: "touche", nom: "accueil" }));
  $("#telephone-multitache").addEventListener("click", () => agir({ type: "touche", nom: "multitache" }));
  $("#telephone-recentrer").addEventListener("click", () => agir({ type: "recentrer" }));
  $("#telephone-texte").addEventListener("submit", (e) => {
    e.preventDefault();
    const texte = $("#telephone-texte-valeur").value;
    if (texte) agir({ type: "texte", texte });
  });
  window.addEventListener("beforeunload", arreterFlux);
  brancherEcran();

  $("#connexion-bouton").addEventListener("click", (e) => connecterParPasskey(e.currentTarget));
  $("#deconnexion").addEventListener("click", () => { oublierSession(); demanderConnexion(); });

  rendreExemples();
  remplirDefautsSimulation();
  rendreLot();
  basculerValeur();
  lireSession();
  // Un lien d'invitation : https://<domaine>/demo/#invitation=<jeton>
  const invitation = new URLSearchParams(location.hash.slice(1)).get("invitation");
  if (invitation) preparerInvitation(invitation);
  else chargerEtat();
});
