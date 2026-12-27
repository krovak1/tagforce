Name:           tagforge
Version:        1.1.0
Release:        1%{?dist}
Summary:        TagForge – oprava ID3 tagů podle zvuku i textu
License:        GPL-3.0-or-later
URL:            https://github.com/krovak1/tagforce
Source0:        tagforge-%{version}.tar.gz
BuildArch:      noarch
Requires:       python3 python3-pyqt6 qt6-qtsvg python3-mutagen /usr/bin/fpcalc

%description
Rozpozná skladby podle zvuku (AcoustID) i podle textu s překlepy (MusicBrainz, Deezer),
opraví a doplní tagy, obaly a rozbitou češtinu.

%prep
%autosetup

%build

%install
bash packaging/install-files.sh %{buildroot}

%files
%{_bindir}/tagforge
%{_datadir}/tagforge
%{_datadir}/applications/tagforge.desktop
%{_datadir}/kio/servicemenus/tagforge.desktop
%{_datadir}/icons/hicolor/scalable/apps/tagforge.svg

%post
gtk-update-icon-cache -q %{_datadir}/icons/hicolor 2>/dev/null || :
update-desktop-database -q 2>/dev/null || :

%changelog
* Sun Dec 27 2026 Marek Chromý <marekchromy@seznam.cz> - 1.1.0-1
- Vyčistit a opravit: po vyčištění textu se skladba znovu a důkladněji vyhledá
- Mezi rozpoznané patří shody od 80 %

* Sat Dec 26 2026 Marek Chromý <marekchromy@seznam.cz> - 1.0.1-1
- Tlačítko AcoustID ukazuje, jestli je nastavený osobní klíč

* Sat Dec 26 2026 Marek Chromý <marekchromy@seznam.cz> - 1.0.0-1
- První vydání
