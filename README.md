# AI Szinkron Fordító

Windows projekt, fejlesztési előnézet. A cél angol és japán filmek magyar szinkronizálása helyi feldolgozással, kis tárhelyigénnyel. A filmek és hangprofilok nem kerülnek GitHubra.

Első prototípus: beszédfelismerés, magyar fordítás, időzített magyar hangsáv. Az eredeti hangszín klónozása, automatikus szereplőpárosítás és háttérhang-elválasztás külön fejlesztési feladat; a kész magyar felolvasóhang nem azonos a színész hangjával.

A hangminták felhasználása csak megfelelő engedéllyel történhet. A modellek licence külön ellenőrizendő.

## v0.4.0 – kísérleti hangtár
A Videó hangelemzése / Szinkronhang-adatbázis / Tesztelő gomb alatt a Whisper beszédszakaszai és a Resemblyzer hangvektorai alapján közelítő beszélőcsoportok készülnek. Meghallgathatók és kézzel párosíthatók névvel ellátott, engedélyezett magyar hangmintákkal. A kiválasztott alapértelmezett magyar minta szolgál az ismeretlen hangokhoz. A felolvasó tetszőleges magyar szöveget generál és WAV-ba menthet. A felismerés nem megbízható minden jelenetben; átfedő beszéd és zene hibás csoportokat okozhat. A hanggenerálás, telepítő és Windows futás még nincs végponttól végpontig igazolva. A hangtár helyi Profiles/library.json fájlban marad.
