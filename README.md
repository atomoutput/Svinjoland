# Svinjoland — kompletna trilogija

Igriva, statička veb-rekonstrukcija tri originalne DOS avanture, sa srpskim
tekstom i interfejsom u stilu kasnih devedesetih i ranih dvehiljaditih.

**Igrajte u browseru:** <https://atomoutput.github.io/Svinjoland/>

## Pokretanje lokalno

Iz korena projekta pokrenite:

```sh
python3 -m http.server 8080
```

Zatim otvorite <http://localhost:8080/rewrite/web/>.

Automatske provere:

```sh
node --test rewrite/web/engine.test.mjs
sh scripts/build-pages.sh
node scripts/verify-pages.mjs dist-pages
```

## GitHub Pages

Repozitorijum sadrži gotov workflow u `.github/workflows/pages.yml`. Detaljno
uputstvo je u [PAGES.md](PAGES.md).

Deployment paket namerno ne sadrži originalne EXE fajlove, disassemblies,
izvorne DAT/ANSI fajlove ni razvojne kontakt-table. Objavljuje samo veb-engine,
JSON podatke igre i rasterizovanu grafiku potrebnu tokom igranja.

Više o rekonstrukciji i poreklu podataka: [rewrite/README.md](rewrite/README.md)
i [analysis/REVERSE_ENGINEERING.md](analysis/REVERSE_ENGINEERING.md).
