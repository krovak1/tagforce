# TagForge

Jednoduchá aplikace pro Linux a Windows, která rozpozná hudbu a opraví její ID3 tagy.

1. Přidejte složku nebo soubory (tlačítkem, přetažením, nebo z nabídky v Dolphinu a Průzkumníku).
2. TagForge skladby rozpozná. Do souborů zatím nic nezapisuje, změny jsou v tabulce barevně.
3. Klikněte na **Opravit rozpoznané**, **Opravit vybrané**, **Opravit vše**, nebo jděte jednu po druhé přes **Opravit a další**.
   Rozpoznané jsou shody od 80 %.
4. Co databáze nenašly, ale má špatný text, je v **K vyčištění**. Tlačítko **Vyčistit a opravit** text spraví, skladbu znovu
   a důkladněji vyhledá a shodu od 80 % rovnou zapíše.

Každou opravu jde vrátit, i po restartu aplikace.

## Jak hledá

- **Podle zvuku:** otisk skladby a databáze [AcoustID](https://acoustid.org). Funguje i na „No Title / No Artist“.
- **Podle textu:** MusicBrainz a Deezer, i s překlepy nebo prohozeným interpretem a názvem. Bere tagy i název souboru.
- **Bez databáze:** spraví rozbitou češtinu („Pøíbìh“ → „Příběh“), vyhodí „Official Video“ a reklamy webů.

Když ve zvuku hraje něco jiného, než co je v tagu napsané, skladba čeká na vaši kontrolu.

## Klíč AcoustID

Od 1. ledna 2027 chce AcoustID osobní klíč každého uživatele, je zdarma. Klikněte na **AcoustID** nahoře a **Propojit účet**.
Klíč nastavený v AudioForge na stejném počítači se použije sám. Bez klíče se hledá jen podle textu.
MusicBrainz ani Deezer klíč nepotřebují.

## Instalace

- Fedora: `sudo dnf install ./tagforge-*.rpm`
- Debian, Ubuntu, Kubuntu: `sudo apt install ./tagforge_*.deb`
- Windows 10 (1809) a novější: `TagForge-*-setup.exe`, bez instalace `TagForge-*-portable.zip`

Sestavení: `./build.sh` (na Linuxu vznikne i EXE), ve Windows `build.bat`.

Licence GPL-3.0-or-later. Verze pro Windows obsahuje Python, PyQt6, mutagen a fpcalc (Chromaprint, LGPL).
