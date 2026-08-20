# Objavljivanje na GitHub Pages

Projekat je pripremljen za automatsko objavljivanje bez Node paketa, Jekylla ili
drugih build zavisnosti.

## Prvo objavljivanje

1. Napravite GitHub repozitorijum i pošaljite ovaj projekat na granu `main`.
2. U repozitorijumu otvorite **Settings → Pages**.
3. Pod **Build and deployment → Source** izaberite **GitHub Actions**.
4. Otvorite **Actions** i sačekajte workflow **Objavi na GitHub Pages**. Možete
   ga pokrenuti i ručno preko **Run workflow**.

Javni sajt ovog repozitorijuma dostupan je na adresi:

```text
https://atomoutput.github.io/Svinjoland/
```

Root stranica automatski otvara igru. Direktan izbor igre radi i preko upita,
na primer `?game=svinja3`.

Ako podrazumevana grana nema ime `main`, promenite `branches` u
`.github/workflows/pages.yml`.

## Provera deployment paketa lokalno

```sh
sh scripts/build-pages.sh
node scripts/verify-pages.mjs dist-pages
python3 -m http.server 8080
```

Otvorite <http://localhost:8080/dist-pages/>. Direktorijum `dist-pages/` je
generisan i ignorisan u Gitu.

## Šta se objavljuje

Skripta kopira samo:

- statički HTML, CSS i JavaScript engine;
- tri generisana JSON modela igre;
- PNG/GIF grafiku i ikonice potrebne tokom igranja;
- root ulaznu stranicu i prilagođenu 404 stranicu.

Originalni EXE fajlovi, raspakovani binarni fajlovi, disassemblies, izvorni
DAT/ANSI fajlovi i razvojni materijal nisu deo Pages artefakta. `.gitignore`
takođe sprečava njihovo slučajno dodavanje u nov javni repozitorijum. Ako su ti
fajlovi već bili praćeni u postojećem repozitorijumu, proverite listu praćenih
fajlova pre nego što repozitorijum učinite javnim.
