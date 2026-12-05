"""Ce que toute surface recoit : le pilote, la navigation, le regard et les catalogues."""

from __future__ import annotations

from insta_sender.action.reel.catalogues import Catalogues
from insta_sender.action.reel.navigation import Navigation
from insta_sender.action.reel.pilote import Pilote
from insta_sender.action.reel.regard import Regard


class Surface:
    """Une surface d'Instagram : ses actions, jouees par le pilote et verifiees a l'image."""

    def __init__(
        self, pilote: Pilote, navigation: Navigation, regard: Regard, catalogues: Catalogues
    ) -> None:
        self._p = pilote
        self._n = navigation
        self._r = regard
        self._c = catalogues
