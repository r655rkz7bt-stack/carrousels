https://r655rkz7bt-stack.github.io/carrousels/


# Robot carrousels

Chaque jour, le robot pioche un tigre, une phrase et des photos dans tes dossiers, crée les carrousels, les publie sur Instagram et relève les chiffres. Il n'appelle aucune IA et ne coûte rien tant que le dépôt est public.

## Installation, depuis l'iPad

**1. La page de contrôle**

Dans ce dépôt : Settings, puis Pages. Source : « Deploy from a branch », branche `main`, dossier `/docs`, puis Save. Après une ou deux minutes, la page est à l'adresse `https://TON-COMPTE.github.io/NOM-DU-DEPOT/`. Ajoute-la à l'écran d'accueil.

**2. Ta clé GitHub**

Sur GitHub : ta photo, Settings, Developer settings, Personal access tokens, Fine-grained tokens, Generate new token.

- Repository access : Only select repositories, puis ce dépôt seulement
- Permissions, Repository : **Contents** en Read and write, **Secrets** en Read and write
- Expiration : un an au plus, à refaire ensuite

Colle la clé à deux endroits : dans la page de contrôle (« Ajouter ma clé GitHub »), et dans Settings, Secrets and variables, Actions, New repository secret, sous le nom `JETON_GITHUB`. Ce deuxième endroit permet au robot de renouveler seul la clé Instagram. Ne la colle nulle part ailleurs.

**3. Les images**

Dans la page, onglet Images : ajoute tes tigres, puis tes photos par thème. Le robot se lance tout seul et les premiers carrousels arrivent dans l'onglet File.

**4. Instagram**

Ton compte doit être public et professionnel (Créateur ou Entreprise).

1. Sur developers.facebook.com/apps, crée une app avec le cas d'usage « Manage messaging & content on Instagram » et rattache-la à un portefeuille business (gratuit).
2. Sur business.facebook.com, ajoute ton compte Instagram à ce portefeuille.
3. Dans l'app : Use cases, Customize, « API setup with Unified login ». Crée la configuration proposée et vérifie qu'elle contient `instagram_basic`, `instagram_content_publish` et `instagram_manage_insights`.
4. Ajoute ton compte comme Instagram Tester, puis accepte l'invitation sur instagram.com dans Safari : Settings, Website permissions, Apps and websites, Tester invites.
5. Touche « Generate token », puis copie la clé dans Settings, Secrets and variables, Actions, sous le nom `INSTAGRAM_TOKEN`.

**Si l'ajout du compte ou « Generate token » ne marche pas chez Meta :** ajoute les secrets `META_APP_ID` et `META_APP_SECRET` (App settings, Basic), mets l'adresse de ta page de contrôle dans « Redirect URL », puis ouvre la « Login URL » dans Safari. Le robot récupère et range la clé tout seul.

Tant que cette étape n'est pas faite, rien n'est publié : tu peux enregistrer les images depuis l'onglet File et les poster à la main.

## À savoir

- Le robot passe deux fois par heure, ou tout de suite avec « Lancer le robot maintenant » dans la page. GitHub peut avoir du retard, donc l'heure de publication est approximative.
- Tout ce qui est ici est public : images, phrases et chiffres. Les clés rangées dans Secrets ne le sont pas.
- Tu restes responsable des droits sur les images du dossier. Retire vite une photo si son auteur le demande.
- GitHub recommande de garder un dépôt sous 1 Go, soit environ 2 000 images allégées par la page.

## Où sont les choses

| Fichier | Rôle |
|---|---|
| `images/tigres`, `images/photos/Thème` | La réserve d'images |
| `phrases.txt`, `reglages.json`, `decisions.json` | Écrits par la page |
| `donnees/` | Écrit par le robot : carrousels, chiffres, état |
| `robot/rendu.py` | Le traitement du studio : couleurs, grain, écriture |
| branche `publication` | Les images finies, gardées quelques jours |
