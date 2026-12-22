# Changelog

Všechny podstatné změny integrace Acond Regulator (MaR).
Formát vychází z [Keep a Changelog](https://keepachangelog.com/cs/1.1.0/),
verze podle [sémantického verzování](https://semver.org/lang/cs/).

## [Nevydáno]

### Přidáno (0.18.0b50)
- **Průkaz domu** (okno Průkaz domu ve Statistice): změřená tepelná ztráta domu, tabulka ztráty podle venkovní teploty se sloupcem Rozdíl ΔT (platí pro jakoukoli teplotu v domě), sezóna s cenou a ohřevem vody a návrh topné křivky.
- **Návrh křivky jen z doby, kdy čerpadlo topí:** denní bod bilance nese teplo a rozdíl zpátečka − místnost jen za běhu kompresoru (bez ohřevu vody a odmrazu, den s aspoň 3 h běhu). Pauzy, kdy zpátečka chladne, návrh nesrážejí (u testera vycházel dřív o 1,5–2 K nízko).
- **Schéma: sezónní výzdoba** 24. 12. – 6. 1.

### Pozor (0.18.0b50)
- Body bilance z doby před touto verzí návrh křivky nepoužívá. Průkaz se plní znovu – návrh se ukáže po 3 dnech nových dat (do té doby „Ještě se učím…“).

### Opraveno (0.18.0b49)
- **Energoterma: čerpadlo už nemůže zůstat v útlumu bez pána.** Po krátkém výpadku spojení během pauzy se Energoterma uvolnila a po návratu brala svůj vlastní útlum (Netopit) za cizí – stála „čeká“ a sama by už nenastartovala, dokud někdo nezmáčkl Topit. Teď: krátký výpadek dat (do 5 min) Energotermu neuvolní; převzetí s jejím vlastním Netopit si pauzu vezme zpět; restart HA si pauzu i útlum pamatuje (a 40008 zabere dřív, než stihne zapsat Ekviterma).
- **Energoterma: vypnutí, jiná strategie nebo Bez MaR uprostřed její pauzy** útlum zruší a topení předá Ekvitermě (Režim VYP/Léto: Topit; pod Bez MaR jednou zapíše ekvitermní žádanou, ať v čerpadle nezůstane 20 °C).
- **Energoterma: pojistka** – dům dluží, návnada visí 30 min a kompresor nenaskočil → Topit (nejvýš 1× za hodinu).

### Přidáno (0.18.0b49)
- **Energoterma – max. výkon** (`number.mar_energo_strop`, okno Podlaha – Energoterma; jednotky slideru, u PRO W; 0 = bez omezení). Dřív byl strop poloha slideru ve chvíli převzetí – nebyl vidět, nešel změnit bez vypnutí (a vynulování bilance) a po převzetí v nevhodnou chvíli (po ohřevu vody) mohl tiše skočit na maximum. Teď je to normální nastavení, měnitelné kdykoli i souborem nastavení. Při přechodu převezme dosavadní zapamatovanou hodnotu. Slider uživatele se jen vrací při odchodu.
- **Energoterma: návnada zespodu na minimu.** Když je strop výkonu na minimu rozsahu a dům chce méně, žádaná zpátečka jde kousek pod skutečnou (jako strategie Minimum, pásmo −1,7 až −0,7 K). Čerpadlo se samo stáhne na své skutečné minimum (u testovacího PRO ~2,1 kW). S návnadou +2 K řada PRO slider pod svým minimem ignoruje a jede ~5 kW. Atribut `zespodu`, Stav regulace „na minimu“.

### Opraveno (0.18.0b48)
- **Energoterma × ohřev vody (řada PRO):** pauza Energotermy během ohřevu vody trvá a o startu se rozhodne až po něm. Dřív mohla Energoterma uprostřed ohřevu nastartovat a stáhnout uvolněný strop výkonu na minimum – zbytek bojleru se pak hřál na ~2 kW.
- **Energoterma: zapnutí nebo návrat ze zálohy během ohřevu vody** počká na konec ohřevu a jako strop výkonu vezme slider uživatele, ne strop uvolněný pro ohřev (dřív si zapamatovala maximum a jela bez stropu). Vypnutí během ohřevu nechá slider ohřevu a uživatelův strop se vrátí po jeho konci.
- **Energoterma: po ohřevu vody, který přerušil její pauzu** (probuzení čerpadla na ohřev, např. plánem při Režimu vypínání VYP), Energoterma řízení převezme zpět: když dům dluží, nastartuje, jinak pauzu obnoví. Dřív zůstala „čeká“ s vypnutým čerpadlem, dokud někdo nezmáčkl Topit. Uživatelův Netopit během pauzy dál platí.
- **Energoterma: Stav regulace u „čeká“ říká proč** (čerpadlo vypnuté, útlum, léto, zápis vypnutý, běží kámen).

### Změněno (0.18.0b47)
- **Energoterma: místnost bez blikání čidla.** Čidlo skáče po 0,1 °C a u podlahy to v bilanci dělá ±2,6 kWh. Změna o 0,1 °C se teď započte, až vydrží 10 minut (když se vrátí, nic se nestalo); změna o víc než 0,1 °C (větrání) platí hned.
- **Energoterma: strop výkonu se mění jen při rozdílu nad 0,3 kW** mezi chtěným a skutečným výkonem. U testera se strop měnil ~230× denně kvůli desetinám kW.
- **Statistika: COP topení je zase čisté topení**, bez odmrazu. Elektřina i záporné teplo odmrazu jsou v **COP celkem**, který proto vychází nižší – rozdíl ukáže, kolik odmrazování stojí.

### Opraveno (0.18.0b47)
- **Statistika: odmraz během ohřevu TUV** se nezapsal vůbec – teď se zapíše jako záporné teplo (bilance domu zůstává v TUV na nule, ten odmraz bere teplo z bojleru).
- **Energoterma: po odmrazu vyskočil strop výkonu** skoro na maximum na ~5 minut – do průměru výkonu se dostal zbytek záporného tepla odmrazu.
- **Okno Energie v domě:** oko Výkon je při odmrazu šedé („odm.“) i uvnitř TUV; stav oka se bere živě, takže po TUV a odmrazu už minuty nevisí „TUV“, a okno se překreslí i při změně stavu Energotermy; stupnice kWh se při velkém dluhu (po větrání) nezahustí do nečitelného sloupce.

### Přidáno (0.18.0b46)
- **Energoterma – pro podlahové vytápění** (`switch.mar_energoterma`, okno Ekviterma › Podlaha – Energoterma). Řídí podlahu podle **energetické bilance domu** místo křivky zpátečky: MaR počítá, kolik tepla dům ztrácí (TZ) a kolik dostal, a výkon nastaví na **P = TZ + 0,5 × (0 − energie)** stropem 40014 (nejvýš do tvého slideru otáček) (návnada 40008 = zpátečka + 2 °C, nejvýš Strop zpátečky). Když energie v domě stoupne nad práh **stop**, dá pauzu kamenem Netopit (podle Režimu vypínání) dřív, než se podlaha přetopí; pod práh **start** kamenem Topit znovu nastartuje. TUV ani odmraz bilanci nerozhodí – dluh po nich se dožene výkonem. Nastavují se jen prahy (`number.mar_energo_start` −0,5 kWh, `number.mar_energo_stop` +1,5 kWh); ztrátu domu nastaví AI (`number.mar_energo_ua`, W/K) nebo se změří sama. Vylučuje se s R-Ekvitermou; zapnutí vynuluje bilanci (např. po krbu). Bez TZ nebo bez čidla místnosti jede dočasně klasická Ekviterma (napíše to Stav regulace). Zebra pod ní funguje. Normální Ekviterma se nemění.
- **Bilance domu pod všemi strategiemi** (krok 0, nic neřídí): `sensor.mar_energo_energie` (energie v domě, kWh; v atributech dluh, ztráta domu a odkud je, denní body, ztráta odmrazů dnes), `sensor.mar_energo_tz` (tepelná ztráta, kW), `sensor.mar_energo_dodano` (výkon do domu, při odmrazu kalorimetricky). Dluh plynule zapomíná (4 h), kotví ho teplota místnosti. Ztráta domu se sama měří z denní spotřeby tepla (po 3 dnech).
- **Okno ve zdi „Energie v domě“** – se zapnutou Energotermou místo malých Teplot: graf energie za 6 h s pásmy stop/start, sloupec „magické oko“ se stupnicí v kWh, oko **Výkon** se středem na TZ (skutečný výkon, v závorce požadovaný) a pod tím teplota místnosti proti cíli.
- **Datový export a balík Topí AI**: sloupce Energotermy (`energoterma`, `e_stav`, `e_chce_kW`, `e_energie_kWh`, `e_dluh_kWh`, `e_tz_kW`, `e_dodano_kW`) a **poruchy a bivalence** (`porucha`, `chyba`, `chyba_driver`, `bivalence`) – na konci, ať nerozbijí čtení podle pořadí.

### Změněno (0.18.0b46)
- **Statistika: teplo odmrazování se počítá** (dřív vždy 0): kalorimetricky z rozdílu výstup − zpátečka a průtoku primáru změřeného v běhu před odmrazem – je záporné, odmraz teplo z vody bere. Patří do **COP topení** (teplo i elektřina odmrazu) i **COP celkem**, takže COP vyjde poctivě o kousek nižší. Než se průtok změří (asi hodina běhu), počítá se jako dřív 0.
- **Topí AI: přepnutí vypínače se potvrzuje** („Opravdu přepnout Topí AI?“) – ve Schématu, okně Topí AI i v Nastavení.

### Přidáno (0.18.0b45)
- **Topí AI: denní (opakovaný) plán.** Soubor změny od AI může vedle jednorázových `# plan:` založit jeden plán v Plánovači, který se opakuje **každý den**: řádky `# denne: HH:MM;<entity_id>;<hodnota>;<popis>` (nejvýš 30), název `# denni_plan: <název>` a volitelně `# podminka: ne_bez_mar` (každý krok se provede jen, když strategie není Bez MaR). Plán se jmenuje „MaR · <název>“, má štítek `mar` (okno Plánovač, karta Plánovač MaR) a jde ho tam prohlédnout, upravit i vypnout. Nový soubor se stejným názvem plán nahradí; **Vrátit** ho smaže a obnoví předchozí verzi. Jeden vadný krok (čas, rozsah, cizí entita) = plán se nezaloží vůbec, ať nevznikne půlka rampy. Vypnutí Topí AI denní plány vypne, zapnutí zase zapne. V okně Topí AI řádek „denně: <název> (22×)“.

### Změněno (0.18.0b45)
- Komentáře a CHANGELOG bez jmen testerů.

### Přidáno (0.18.0b44)
- **R-Ekviterma: posun křivky jako číslo** `number.mar_r_posun` (okno Ekviterma › Radiátory, −5 až +5 °C po 0,1). Jde nastavit rukou, souborem nastavení i přes Topí AI; R se pak dál učí od nastavené hodnoty, jen celé 3 h po nastavení neučí (ani nahoru, ani dolů). Je v souboru nastavení i v datovém exportu (`r_posun`). **Vypnutí volby Radiátory posun už nenuluje** – nulovat = napsat 0.
- **R-Ekviterma: přídavek k posunu** `number.mar_r_pridavek` (0 až +5 °C). Dočasné zvednutí stropu vody nad křivku + posun, hlavně pro časovač Topí AI před prudkým ochlazením (začátek +1, konec 0). **Po 24 h sám zmizí.** Posun se mezitím učí nahoru, dolů ne. Ve Stavu regulace „posun křivky +3,1 °C, dočasně +1,0 °C“; v exportu sloupec `r_pridavek` (na konci).

### Změněno (0.18.0b44)
- **R-Ekviterma: posun se nahoru učí jen z okna, kde brzdila křivka** (aspoň 15 % minut topení). V dotápění křivka nebrzdí – výpadek topení 28. 11. u testera vyhnal posun z 3,1 na 5,0 (95 % okna dotápění, brzda 0 %). Všech 17 oprávněných kroků 24. 11. – 4. 12. mělo brzdu 22–59 %, zůstanou.
- **R-Ekviterma: restart HA se nepočítá jako zastavení topení** – po aktualizaci se dřív 3 h nedrželo v cíli a brzda na cíli stáhla výkon na minimum (tester 1. 12.: 21,6 → 21,4).
- **FVE TUV s baterií: pokles se měří od nejvyššího SoC během ohřevu**, ne od SoC při startu. Start při 50 % a dobití na 100 % dřív znamenalo vypnutí až pod 45 % (tester 24. 11.).
- **Zebra po BOOST / Bez MaR**: přepnutí na ně Zebru dál vypne, ale po návratu k Ekvitermě, Stálé teplotě nebo Minimu se Zebra, kterou vypnula strategie, sama zapne. Plán „v noci Bez MaR, ráno Ekviterma“ ji tak nevypne natrvalo. Vypnutá uživatelem zůstane vypnutá. Potvrzení na tlačítkách strategie to říká.

### Opraveno (0.18.0b44)
- **Sekundární čerpadlo +1 °C se přičetlo dvakrát** při rychlém přepnutí strategie (Bez MaR → Ekviterma): MaR spočítal nový registr 40001 ze staré hodnoty, kterou Acond ještě nestihl obnovit (22,7 − 0 + 1 = 23,7 místo 22,7; zkouška 4. 12.). Po vlastním zápisu teď 3 min platí zapsaná hodnota a ozvěna staršího zápisu se nebere jako ruční změna.
- **R-Ekviterma: pauza pásma o desetinu později** – 21,6 + 0,3 je v počítači 21,900000000000002, takže pauza přišla až na 22,0. Prahy pásma a dotápění mají toleranci.

### Přidáno (0.18.0b43)
- **Topí AI: okamžité potvrzení zprávy.** Když uživatel pošle zprávu AI (nebo odpověď na její otázku), MaR hned pod ni do okna napíše „Zprávu má AI – odpoví nejpozději dnes večer.“ (po 18. hodině „…odpoví zítra.“). Uživatel ví, že zpráva neodešla do prázdna.

### Přidáno (0.18.0b42)
- **Topí AI: předpověď počasí v denním balíku.** Do `denni/RRRR-MM-DD/` přibyl `predpoved.csv` – venkovní teplota na 48 h dopředu po hodinách (open-meteo, met.no a jejich průměr). Žádný dotaz navíc: MaR předpověď stahuje kvůli T ekv, jen ji teď stahuje na 48 h. AI tak dopředu vidí mráz a může předtopit časovanou změnou. Když předpověď chybí, je to ve `stav.json` v seznamu `chybi`.

### Změněno (0.18.0b42)
- **Topí AI – „Otevřené karty“:** dialog Konfigurovat → Topí AI, okno Statistika a příručka nově říkají, že data jdou do **tvého** soukromého úložiště, které spravuje správce a do kterého vidíš i ty (data, rozbory, deník ladění).
- **Píšeš AI, ne správci:** v podokně Topí AI je místo „Napsat správci“ **Napsat AI**, úvod podokna i příručka mluví o AI jako o hlavním pomocníkovi (správce dohlíží na vážné věci). Ať se nikdo nebojí psát.

### Opraveno (0.18.0b42)
- V anglickém Home Assistantu ukazoval dialog Topí AI „Token: zatím žádný.“ česky – text o tokenu je nově podle jazyka HA.

### Opraveno (0.18.0b41)
- **Vrátit zpět po změně jen z plánů vracelo starší zálohu.** Když poslední změna od AI obsahovala jen časované plány (nic se hned nenastavilo), Vrátit zpět plány smazalo, ale pak načetlo zálohu z *předchozí* změny – třeba by zrušilo naplánovanou Dovolenou. Nově Vrátit zpět vrací jen poslední použitou změnu: zruší její plány a zálohu načte jen tehdy, když se při ní něco nastavovalo. Podruhé už nic staršího nevrací. Okno napíše, co přesně vrátilo.
- Plány ručně smazané v Plánovači zmizí i z „Naplánováno“ v okně Topí AI.

### Změněno (0.18.0b41)
- **Plány AI v Plánovači:** čitelný název podle obsahu („AI · TUV 50 °C (vnoučata) · so 5. 12.“ místo „AI 2026-12-01-z3 1“), v plánu jen skutečný den místo „denně“, nadpis karty „Naplánováno AI – po splnění se smažou samy“.

### Přidáno (0.18.0b40)
- **Hlavní přepínač Topí AI** (`switch.mar_topi_ai`) – dlaždice nad oknem Topí AI (Pohled i Schéma), v Nastavení a nahoře v podokně. Zapnuto = AI smí měnit nastavení a plánovat („topí“); vypnuto = jen čteme: data, zprávy a hlídač běží dál, ale příchozí změna se jen oznámí a odmítne, čekající návrh se zruší a AI plány se vypnou. **Výchozí vypnuto – po aktualizaci ho zapni.** Vypnout smí i AI povelem, zapnout jen uživatel.
- **Časované změny od AI:** řádky `# plan: <kdy>;<entity_id>;<hodnota>;<popis>` v `pro_mar/zmena.csv` → jednorázové plány v Scheduleru (štítek `ai`, po splnění se smažou). Nová karta **Naplánováno AI** nahoře v okně Plánovač, seznam v podokně a v okně Topí AI. **Vrátit zpět** zruší i plány poslední změny. Bez Scheduleru se plán nezaloží a správce dostane důvod.
- **Povely z úložiště** (`pro_mar/povel.json`): pošli data, vrátit zpět, vypnout Topí AI, zapnout/vypnout živé sledování. Každý povel jednou, výsledek v `od_mar/potvrzeni.json`.
- **Živé sledování** (`switch.mar_ai_sledovani`): á 30 s aktuální hodnoty do větve `live` úložiště; zapíná a vypíná uživatel (nebo povel), pojistka 60 min, po konci se větev smaže.
- **Denní data z 18:00 jako poslední export ve Statistice** – jdou rovnou otevřít prohlížečem dat (ukládá se i bez internetu).

### Změněno (0.18.0b40)
- **Dovolená:** hláška rozlišuje **naplánovaná** (zatím se nic nemění, s časem začátku) a **běží**.
- **Okno Topí AI:** lišta ukazuje „● topí / ○ jen čte“, režim, sledování a **Otevřít ›**; pod oknem řádek „Topí AI – zprávy, historie, napsat“.

### Přidáno (0.18.0b39)
- **Topí AI – rozhovor (etapa 3).** V podokně Topí AI pole **Zpráva** (`text.mar_ai_zprava_pro`, do 255 znaků) a **Poslat zprávu** (`button.mar_ai_poslat`). MaR ze zprávy založí v úložišti Issue (štítek `uzivatel`) se stavem topení a zmínkou správce; zpráva se hned ukáže v okně („Vy“). Když v okně visí otázka AI (do 48 h), další zpráva se k ní připojí jako odpověď (komentář). Otázky AI (`pro_mar/zprava.json` typu `otazka`) MaR zakládá jako Issue (`otazka`). Komentáře správce v Issue se do 2 minut ukážou v okně jako „Správce“; vlastní zápisy MaR nesou skrytou značku a do okna se nevrací. Bez spojení zprávy čekají ve frontě. Správce dostává upozornění e-mailem (GitHub „Include your own updates“ – MaR píše jeho tokenem).
- **Hlídač:** mimo denní kontrolu MaR upozorní správce (Issue `hlidac`, opakování nejvýš 1× za 6 h jako komentář) při poruše TČ (2 min), výpadku komunikace s Acondem (15 min), nedoběhnutém cyklu MaR (15 min), místnosti o 1,5 °C pod cílem 2 h bez růstu, kompresoru stojícím 2 h v mrazu při chladné místnosti (ne při Bez MaR, pauze Zebry, mimo okno Den/noc, útlumu ani VYP) a zpátečce 2 °C nad stropem 10 min (mimo TUV a odmraz). Uživatel to vidí v okně („MaR upozornil správce: …“). Jen se zapnutým Topí AI.

### Změněno (0.18.0b39)
- **Menší tlačítka:** Použít návrh / Zahodit pod oknem Topí AI a tlačítka v podokně jsou nízké dlaždice místo obřích čtverců; Průběh za 24 h pod Schématem je jeden řádek.

### Přidáno (0.18.0b38)
- **Okno Topí AI pod Schématem** (v Pohledu i v okně Schéma, `image.mar_topi_ai`): nahoře to nejdůležitější (čekající návrh, jinak nejnovější zpráva), dole předchozí zpráva. Ťuknutím podokno **Topí AI** (`mar_topi_ai`): celá zpráva, historie, přepínač, odeslání dat, Vrátit zpět.
- **Topí AI – zpětný směr (etapa 2).** MaR se každé 2 minuty podmíněně zeptá úložiště, jestli je něco nového (odpověď „beze změny“ GitHub do limitu nepočítá). Zprávu (`pro_mar/zprava.json`) ukáže v okně; soubor se změnou (`pro_mar/zmena.csv`, stejný formát jako Načtení nastavení + hlavička `# id`, `# platnost_do`, `# zprava`) podle přepínače **Použít hned** (`switch.mar_ai_hned`) rovnou načte, jinak ho nabídne jako **Návrh** s tlačítky **Použít** / **Zahodit** (`button.mar_ai_pouzit`, `button.mar_ai_zahodit`). Prošlý návrh se nepoužije („Návrh propadl“), každá změna se zpracuje jen jednou. Výsledek (čeká / použito / zahozeno / propadlo / vráceno) MaR zapíše do `od_mar/potvrzeni.json`. **Vrátit zpět** (`button.mar_ai_vratit`) načte zálohu před poslední změnou. Ve Stavu regulace 3 dny řádek „Nastaveno AI d. m.“. Zprávy v `sensor.mar_ai_zprava` (stav = typ, atributy aktuální, předchozí, historie). Stav okna přežije restart.
- **Oznámení všem:** jednou za hodinu `oznameni/oznameni.json` z veřejného repa MaR (bez tokenu, i bez zapnutého Topí AI); každé nové oznámení se jednou ukáže v okně s podpisem Správce.

### Přidáno (0.18.0b37)
- **Strop zpátečky jako nastavení** (`number.mar_strop_zpatecky`, okno Nastavení pod teplotami). Nejvyšší zpátečka, kterou MaR do Acondu zapíše — křivka Ekvitermy, R-Ekviterma (i její brzda „strop zpátečky“ 1 °C pod ním a zápis po TUV), BOOST i FVE topení. Rozsah 40–60 °C, **výchozí 40 °C**. Nahrazuje pevných 45 °C v kódu, které radiátorový tester v mrazu přepisoval ručně a každá aktualizace je vrátila. Body křivky jdou nově zadat až do 60 °C (zápis stejně ořízne strop). **Pozor: po aktualizaci je strop 40 °C, dřív platilo 45 °C — kdo topí radiátory, nastav si ho.** Příručka `#strop-zpatecky`.
- **Topí AI – odesílání dat (etapa 1).** Konfigurovat → **Topí AI – odesílání dat**: úložiště (soukromé GitHub repo správce), token a vypínač; při uložení MaR vyzkouší spojení a případnou chybu řekne srozumitelně. Každý den v **18:00** odešle jedním commitem do `denni/RRRR-MM-DD/` data za 24 h po minutách (sloupce jako Export statistiky), stav nastavení MaR a Aconda (formát Načtení nastavení), AI kontext „jen acond“ (vytvořený přímo, bez oznámení v HA), varování a chyby MaR a Aconda za 24 h a `stav.json`. **Odesílá se jen MaR.** Selhání neovlivní regulaci; z plánu nový pokus za 15 min (nejpozději do půlnoci). Nové entity `button.mar_ai_odeslat` (Odeslat data teď) a `sensor.mar_ai_stav` (stav posledního odeslání) ve Statistice → Export. Bez nových knihoven. Příručka `#topi-ai`.

### Přidáno (0.18.0b36)
- **Načtení nastavení ze souboru.** Nastavení → Zařízení a služby → MaR → **Konfigurovat** je teď nabídka: *Načíst nastavení ze souboru*, *Vrátit stav před posledním načtením* a *Poloha* (dřívější jediný krok). Soubor `.csv` se středníky (`entity_id;hodnota;popisek`) připravený z rozboru dat stačí nahrát – odpadá ruční opisování čísel. MaR nastaví **vše, co v souboru je**, ale jen položky MaR a Aconda (number, switch, select, time, datetime, text); tlačítka se ze souboru nikdy nemačkají. Zápis jde v pevném pořadí bez ohledu na pořadí řádků (čísla a slider → přepínače → strategie → programy a zápis), hodnoty, které už platí, se nepřepisují. Před zápisem se současný stav dotčených položek uloží jako záloha ve stejném formátu (`config/mar_nastaveni/`), návrat jedním krokem. Výsledek (nastaveno / beze změny / přeskočeno / odmítnuto / nepřevzato) ukáže dialog i oznámení HA a dialog nabídne rovnou **AI kontext ke kontrole**. Tlačítko *Načíst nastavení ze souboru* je dole v okně Nastavení a v okně Profily, kapitola v příručce `#nacteni`. Nová závislost na vestavěném `file_upload`.

### Opraveno (0.18.0b35)
- **Uvíznutí v Minimu (BOOSTu) hláškou „Hodnota 0 pro number.acond_40014_comp_capacity_max_set je mimo platný rozsah“.** Registr 40014, do kterého nikdo nikdy nezapsal, čte Acond jako 0. Minimum si tu nulu uložilo jako původní slider a při odchodu ji chtělo vrátit; Acond zápis odmítl a přepnutí strategie se zastavilo – nešlo odejít ani na Stálý, ani na Bez MaR (tester 27. 11.). Nově se uložená hodnota při vracení opraví: 0 u stropu výkonu = max (stroj bez limitu z Modbusu), jiná hodnota mimo rozsah se ořízne do rozsahu slideru. Když zápis přesto selže, jen se zaloguje a strategie se přepne. Platí pro Minimum/BOOST, R-Ekvitermu, FVE topení i TUV strop řady PRO (společný `slider.py`). Kdo už uvízl, nic neupravuje: po aktualizaci a plném restartu přepnutí projde a slider skončí na maximu.

### Změněno (0.18.0b34)
- **R-Ekviterma: po odmrazu a ohřevu vody nasadí průměrný výkon.** R dřív po odmrazu pokračovala ze stropu, na kterém byla před ním. Když odmraz přišel na dně pily brzdy křivky (strop na minimu), zpátečka se ke křivce vracela hodinu až hodinu a půl (tester 26. 11. při −2 °C: 16 odmrazů za den, místnost Ø 21,45 a posun šplhal 1,7 → 3,1). Nově R na konci odmrazu nastaví strop aspoň na průměr skutečného výkonu za posledních 90 minut běhu (bez odmrazů a TUV) + jeden krok rampy jako náhradu za teplo vzaté odmrazem; po TUV totéž po třech minutách dojezdu. Strop se tím nikdy nesnižuje, po pauze a startu (méně než 10 minut dat) se nic nemění. Ověřeno skutečným kódem R v uzavřené smyčce s modelem domu a odmrazováním: případ jako 26. 11. chybějící teplo −57 %, mráz −6 °C −14 %, −1 °C se sluncem −35 %, mírné počasí a těžký zateplený dům beze změny.

### Změněno (0.18.0b33)
- **R-Ekviterma: v cíli drží, brzdí až nad cílem.** Tvrdá brzda místnosti byla přímo na cíli a fungovala jako strop: jakmile čidlo ukázalo cíl, srazila výkon po 10 % až na minimum, dům sklouzl o desetinu pod cíl a rampa ho zvedala hodiny (tester 25. 11. v mrazu: 76 % času 21,5 při cíli 21,6, posun to nevyřeší, cíle se dotkne v každém okně). Nově v souvislém topení (3 h bez pauzy R a stopu kompresoru) na cíli strop **drží** („místnost v cíli – držím“) a tvrdě brzdí až od cíl + 0,1 („místnost nad cílem“). Na cíli se brzdí postaru v hysterezi (pauza/stop v posledních 3 h), když místnost roste rychleji než 0,15 K/h, když FVE vyrábí přes 300 W a při Pauza nad 0,1. Pauza, start i učení posunu beze změny. Ověřeno skutečným kódem R v uzavřené smyčce s modelem domu: v mrazu −6 °C čidlo na 21,5 a níž z 78 na 61 % času, slunné mrazy a dny kolem nuly lépe, pravidelná hystereze a těžký zateplený dům beze změny (starty stejné), elektřina do +0,5 %.

### Opraveno (0.18.0b32)
- **Profily při nové instalaci:** `text.mar_profil_nazev` se při prvním založení nepřidala (`AttributeError: 'ProfilNazevText' object has no attribute '_default'`), takže profily byly trvale mimo provoz. Do `ProfilNazevText` se v 0.18.0b14 omylem dostala větev pro předvyplnění zdrojů FVE; spadla jen bez uloženého stavu, proto se stávajících instalací netýkala. Větev odstraněna. Po aktualizaci a plném restartu se entita vytvoří.

### Přidáno (0.18.0b31)
- **Prohlížeč dat v repozitáři** (`prirucka/prohlizec.html`): stránka pro export dat po minutách — souhrn, průběhy se společnou časovou osou a tabulka po dnech. HA ji servíruje na `/mar-prirucka/prohlizec.html`, web příručky na `…/acond_regulator/prohlizec.html`. V okně exportu odkaz **Otevřít v prohlížeči dat** rovnou načte poslední export (`?csv=/local/mar_export/…`). V souhrnu nově **průměrný příkon a výkon** za období exportu.

### Změněno (0.18.0b31)
- **Výkon 24 h:** nula na pásku venkovní teploty tučně.
- **Statistika — texty:** okno Statistika i příručka ještě tvrdily, že součty jsou z denních čítačů jednotky. Opraveno: energie se od 0.18.0b28 počítá z okamžitého příkonu a výkonu; u řady PRO se proto liší od appky Acondac.

### Přidáno (0.18.0b30)
- **Ouško Výkon 24 h** — velký graf výkonu za 24 h přes celé schéma (`image.mar_vykon_24_h`, volba „Výkon 24 h“ v `select.mar_vrstva`), hned vedle ouška Výkon. Nahoře souhrn: teplo a elektřina za 24 h integrované z okamžitých hodnot (platí i pro řadu PRO; teplo z odmrazu a 3 min po něm se nepočítá), COP z nich, počet startů kompresoru, odmrazů a ohřevů TUV. Výkon, příkon a COP na společné mřížce, horní okraj = nejvyšší hodnota + 10 %. Pod grafem pásek venkovní teploty a T ekv. Svislé čáry po 3 h, půlnoc plnou čarou. Klepnutí vrátí schéma, po 5 min se vrátí samo. Ouško Stroj (prázdné) vypadlo, zůstává jedno připravené (Ekviterma).

### Změněno (0.18.0b30)
- **TUV žlutě, odmrazování šedě** ve všech grafech schématu (Teploty, okno ve zdi, Výkon, Výkon 24 h) — na první pohled se odliší.
- **Výkon (12 h) bez špiček v odmrazu:** výkon, příkon ani COP se během odmrazování a 5 min po něm nekreslí (Acond tam hlásí nesmyslný výkon až 12 kW a COP 12 — tok tepla se obrací), šedý pruh pokrývá i doběh.
- **Okno ve zdi:** ve středové dělicí čáře nápis „Teploty · 6 h“.

### Změněno (0.18.0b29)
- **R-Ekviterma: nové učení posunu křivky (pravidlo C).** Staré hodinové učení se v cyklování mýlilo jedním směrem (u testera +0,6 °C, vše omylem – z hodin po pauze, po výpadku, po vyvětrání). **Nahoru:** každou celou hodinu okno posledních 3 h (minuty TUV se nepočítají) – když v něm nebyla pauza ani stop kompresoru, místnost ani jednou nedosáhla cíle a průměr je pod cílem o víc než 0,1 °C, posun += k × (cíl − průměr); pak čeká celé nové okno. Krátký propad sníží průměr, ale ne maximum, takže se z něj neučí. **Dolů z hystereze:** vysoká křivka místnost nepřetopí (zastaví ji brzda na cíli, pak pauza), proto se dolů učí z pauzy pásma, před kterou R hodinu jela převážně nad minimem stropu (posun −= k × 0,2); pauza po běhu na minimu znamená silné čerpadlo, ne chybu křivky. Ne při výrobě FVE, 3 h po změně cíle se neučí. Zrušeno hodinové vyhodnocení, trend i „2 h souvislého běhu“. Ověřeno přehráním minutových dat testera 10.–21. 11. skutečným kódem (3 kroky ve studené noci 16. 11., žádný omyl, žádný krok dolů) a simulací uzavřené smyčky (cyklování, 3 týdny mrazu, mikroventilace, křivka vysoko, lehký i těžký dům). Posun naučený starým pravidlem se při aktualizaci jednou vynuluje.
- **R-Ekviterma: ohřev TUV během pauzy naváže topením.** Když Acond v pauze R ohřívá vodu a místnost je nejvýš 0,1 °C nad startem, R pauzu ukončí kamenem Topit už během ohřevu (strop nemění – u PRO je na TUV uvolněný a po TUV se vrátí na minimum). Po TUV se topí dál jako po TUV za běhu, bez zastavení a nového startu (tester 21. 11.: stop po TUV v 10:15 a nový start v 10:24).
- **Export dat:** nové sloupce `t_ekv` (ekvitermní/modelová teplota) a `fve_W` (výroba FVE; bez FVE prázdné), na konci řádku.

### Změněno (0.18.0b28)
- **Statistika počítá energii z okamžitých hodnot (Riemannův součet), ne z denních čítačů Acondu.** Okamžitý příkon (30027) a výkon (30028) × čas se připisují režimu, ve kterém stroj právě je – při každé změně hodnoty a každých 30 s, úsek delší než 5 min (výpadek) se nepočítá. Důvod: řada PRO má denní čítače `eed`/`ted` chybné (teplo až +65 %, COP 8,7), okamžité hodnoty dobré. Ověřeno na EVI 9.–17. 11. 2026 proti čítačům: teplo topení ±0,15 kWh, elektřina celkem ±0,1 kWh za den, motohodiny na minutu. Teplo během odmrazování = 0 (výkon tam hlásí kladné teplo, čítač ne). Chlazení beze změny (vlastní čítače). Čítače `eed`/`ted` zůstávají jako kontrolka – v patičce tabulky řádek „čítače Acondu včera". Dny spočítané dřív zůstávají; den instalace je kombinace.
- **R-Ekviterma: posun křivky se učí jen po 2 h souvislého běhu kompresoru.** Při cyklování se místnost houpe kvůli pauzám a chybu křivky z ní určit nelze (u testera 16. 11. 04:00 se naučil +0,3 °C z hodiny po pauze). Ověřeno přehráním dat testera: starý kód +0,31, nový 0; studená noc se souvislým chodem se dál doučí stejně (do cíle za ~10 h).

### Přidáno (R-Ekviterma, zkouška 15.–16. 11.)
- **Doučení křivky (hodinový posun).** Korekce na místnost (koeficient) sama vždy nechá dům kousek pod cílem – u testera celé noci na cíl − 0,3 °C, kde ho brzda „zpátečka na křivce" nepustila výš. R teď každou celou hodinu, kdy celou dobu vedla bez TUV a bez pauzy, porovná průměr místnosti s cílem: je-li odchylka větší než 0,1 °C a místnost se sama nevrací, posune křivku o k × (cíl − (průměr + trend za hodinu)). k = 1 + (střední voda − místnost) / (1,3 × (místnost − venku)) se počítá z měření (radiátory ~1,6, podlaha ~1,2; omezení 1,1–2,0), nic se nenastavuje. Dolů se neučí, když vyrábí FVE (přetopení je slunce); 3 h po změně cíle místnosti se neučí. Posun ±5 °C, přežije restart, vypnutí volby Radiátory ho vynuluje. Ve Stavu regulace „křivka +0,8 °C (doučeno)", atributy `posun`, `posun_k`, `posun_info`, sloupec `r_posun` v exportu dat.

### Opraveno (R-Ekviterma)
- **Konec TUV vypínal kompresor.** Po ohřevu teče zpátečkou zbytek z bojleru (~52 °C) a když byla voda v domě teplá, R zapsala požadovanou = křivka a Acond ve Standardu kompresor hned vypnul (zpátečka ≥ požadovaná + 2). R pak brala zastavení jako nový start a srazila strop na minimum – celou noc topila minimem (tester 15. 11. 23:49). Teď na konci TUV 3 min požadovaná na maximu, pak honička dolů za vodou. Zastavení kompresoru do 15 min po TUV je prodleva: strop zůstane z doby před TUV a nepočítá se do „Acond vypnul sám".

### Změněno
- **Řada PRO – ohřev TUV na plný výkon.** Acond PRO drží strop 40014 i při ohřevu TUV, takže s nízkým stropem (Minimum, R-Ekviterma, stažený slider) se bojler hřál 1,5–2 h a dům mezitím netopil. MaR teď na PRO po dobu TUV strop uvolní na maximum a hned po konci TUV (odmraz uprostřed se počítá do TUV) vrátí strop před ohřevem; když slider během TUV změní někdo jiný, nechá ho. Odchod z MaR (Bez MaR, čistý stůl) na PRO nastaví slider na maximum. Grandis/Economis beze změny (strop při TUV ignoruje sám). Nový `tuv_strop.py`.
- **R-Ekviterma bez podmínky „bez akumulační nádrže“.** Malá taktovací nádrž (200–300 l) nevadí; volba se jmenuje jen „Radiátory, silné čerpadlo“, příručka zmiňuje, že u velké nádrže nic nepřinese.
- Volba **Sekundární čerpadlo +1 °C** je nově i v okně Ekviterma nad volbou Radiátory (v Nastavení zůstává).
- Odchod z Typu regulace Standard (čistý stůl) přepne strategii na **Bez MaR** (dřív zůstala viset Ekviterma se zápisem vypnutým).
- FVE topení běží i nad strategií **Stálý výkon** (dřív jen Ekviterma). Uživatelův slider je přitom podlaha: program přidává nad něj, pod něj neubere; když přebytek nestačí, po prodlevě předá a slider vrátí. Předání vrací řízení aktivní strategii, ne natvrdo ekvitermě; hlídač restartu porovnává s cílem strategie.
- Při jakékoli změně strategie FVE topení nejdřív vrátí slider a zpátečku (dřív jen při odchodu z Ekvitermy).
- FVE topení běží i nad strategií **Minimum**. Po dobu převzetí smyčka Minima mlčí, po předání se slider vrátí na minimum a Minimum se hned chytí. Hlídač restartu se pod Minimem nenasazuje.

### Opraveno
- Instalace přes HACS z commitu selhávala (prázdný soubor `statistics/__init__.py` HACS nestáhl). Soubor má teď jednořádkový popis.
- FVE topení bez baterie: pod ~1000 ot. se slider nikdy nezvedl (krok ±10 % byl menší než pásmo necitlivosti zápisu 100 ot.). Krok je teď aspoň 100 ot.
- Stav MaR: když FVE topení čeká kvůli blokaci (strategie, Den/noc, pauza Zebry, útlum, TUV, odmraz, letní režim, strop místnosti, chybějící čidlo), věta píše skutečný důvod („FVE Topení: čekám – …“). Dřív vždy tvrdila „čekám na přebytek“, i když přebytek byl.
- FVE topení bez baterie: bilance (palivo) se počítá ze samotného přetoku do sítě. Dřív vyžadovala i výkon baterie, takže bez baterie byla trvale N/A a topení se nikdy nerozjelo.

### Opraveno (R-Ekviterma, první den na železe)
- Požadovaná zpátečka už neskáče o celý stupeň s kmitáním čidla: brzda „zpátečka na křivce“ má hysterezi 0,3 °C, návnada se mění jen při kroku stropu (po 10 min) a honička zasáhne až těsně před vypnutím.
- Po **odmrazování** výkon nepadá na minimum: pokračuje se dál, jen 3 min po odmrazu se nebrzdí zpátečkou (voda ohřátá odmrazem).
- Po **ohřevu TUV** se pokračuje ze stropu před ohřevem (ne z minima); když místnost mezitím vychladla pod cíl − 0,3, přidává se dvojnásobným krokem.
- „Růst místnosti“ ukazuje „—“ místo „NeznámýK/h“.

### Změněno
- Tlačítko v okně Statistika se jmenuje **Export snímku a dat**.
- Export dat má navíc sloupce `sek_cerpadlo` a `prim_cerpadlo`.

### Přidáno
- **Export dat po minutách** (Statistika → Export statistiky): výběr délky 1 / 3 / 7 / 10 dní (`select.mar_export_delka`), tlačítko `button.mar_export`, stav a odkaz ke stažení v `sensor.mar_export`. CSV pro Excel (středník, desetinná čárka) s teplotami, zpátečkou, otáčkami a stropem, příkonem, výkonem, TUV, odmrazem, strategií a stavem R-Ekvitermy; ukládá se do `config/www/mar_export/` (posledních pět souborů).
- Volba **Sekundární čerpadlo +1 °C** (Nastavení, `switch.mar_sekundar_plus1`): MaR zapíše do Acondu jednou o 1 °C vyšší požadovanou místnost, ať termostat Acondu nevypíná oběhové čerpadlo; v MaR se všude počítá a ukazuje skutečná hodnota. Mimo Bez MaR a Standard se posun vrátí, restart ho nezdvojí. Nová entita `number.mar_pozadovana_mistnost` (skutečná požadovaná; zápis přidá posun) nahradila 40001 v dlaždici Nastavení, schématu, grafech, řádku Zebry a v kartě Plánovač MaR.
- **R-Ekviterma** – volba „Radiátory, silné čerpadlo — bez akumulační nádrže“ v okně Ekviterma (`switch.mar_ekviterma_radiatory`, `number.mar_r_pauza_nad`, `number.mar_r_start_pod`, výchozí pásmo ±0,3 °C). Pod Ekvitermou vede výkon stropem 40014: start z minima, +5 % rozsahu / 10 min, když nic nebrzdí; brzda zpátečka/místnost −10 %, rychlý růst místnosti strop drží; dotápění pod cílem − 0,3; pauza nad pásmem kamenem Netopit podle Režimu vypínání, start pod pásmem kamenem Topit z minima (pauzu přebitou jiným kamenem MaR neukončí); honička proti vypnutí na +2 °C; po TUV/odmrazu z minima. Odchod vrátí slider. R-diagnostika (atributy, graf) a příručka.
- Okno **Plánovač** (změny nastavení podle času): karta Plánovač MaR (strategie, Zebra a její délky, Den/noc, Okna ±, Dovolená, FVE TUV, FVE topení, kameny, okruh 1, TUV, otáčky) a karta Plánovač Acond (vše zapisovatelné v čerpadle kromě Potvrzení poruchy a Resetu PLC). Každá karta drží své plány pod vlastním štítkem (`mar`, `acond`). Vstup tlačítkem v řádku Režimů a dole v Nastavení, šipka zpět vrací odkud uživatel přišel. Vyžaduje nepovinný doplněk Scheduler z HACS; bez něj okno ukáže, co chybí.
- Okno Plánovač: třetí karta **Plánovač – vše ostatní** pro celý HA (všechny běžné domény včetně MaR a Acondu); plány z karet MaR a Acond v ní nejsou (`exclude_tags`).
- Příručka: kapitola Plánování časem (instalace Scheduleru v pěti krocích, dvě karty, jak založit plán, příklady, na co dát pozor). README: Scheduler jako nepovinný doplněk.
- Příručka: kapitola 0 · Začínáme (než začneš, instalace, pět kroků k prvnímu topení, jak poznat, že to funguje, jak z toho ven) s cestou ke každému nastavení.
- Výkon baterie a přepínač znaménka přesunuty do FVE TUV → Nastavení zdrojů k ostatním zdrojům (dřív schované ve FVE topení); ve FVE topení tlačítko Nastavení zdrojů.
- Čerstvá instalace začíná strategií Bez MaR (MaR jen sleduje a nezapisuje), dokud uživatel neklepne na Ekvitermu. Uložená strategie se obnovuje jako dosud.
- Příručka: opraven dvojitý řádek „Ouška“ v celkovém obsahu.
- Graf 24 h přesunut ze Schématu do samostatného okna „Průběh 24 h“ (šipka zpět na Schéma); pod schématem je jen tlačítko. Schéma se tak načítá bez čekání na graf. V Pohledu Aconda tlačítko není.
- Okno Schéma: pod schématem velký graf za 24 h (ApexCharts) — teploty (venku, uvnitř, výstup, zpátečka a požadovaná, TUV), výkony v kW (výkon a příkon TČ, FV, síť, baterie, dům), COP, baterie %, otáčky a proužky chodu kompresoru, TUV a odmrazování. Řady jdou skrýt ťuknutím v legendě, některé jsou na začátku skryté. Jen v samostatném okně, do Pohledu Aconda se nevkládá. Výkony mají v legendě jednotku kW. Po otevření jsou vidět teploty a stavy, výkony, COP, baterie a otáčky jsou skryté; chod kompresoru je červený proužek. Pokusně zoom obdélníkem (čas i hodnoty) s tlačítky přiblížit/oddálit/posun/zpět nahoře vpravo.
- Teploty (ouško): osa T ekv dál vpravo, mezi grafem a osou sloupec hodnot „teď“ (požadovaná, skutečná, výstup, ekviterma bez přídavku); výstup v rozsahu plnou čarou, mimo něj čárkovaně po okraji, hodnota vždy, bez šipky.
- Logo integrace (složka `brand/`, převzaté beze změny z integrace Acond).
- Upozornění v README a příručce: neoficiální doplněk (název a logo Acond jen k označení čerpadel) a bez záruky.
- Zdroje FVE se předvyplní hodnotami GoodWe jen tehdy, když ta entita v HA existuje; jinak zůstanou prázdné (dřív MaR u cizího měniče nebo bez FVE/baterie usoudil, že je má).
- Zrcadlové FVE senzory pro schéma: `sensor.mar_fve_pretok`, `…_baterie_vykon` (+ vybíjí), `…_dum` (dopočet výroba − přetok − nabíjení) a denní čítače `…_import_dnes`, `…_export_dnes`, `…_vyroba_dnes` (MaR sčítá výkon sám, o půlnoci nuluje, restart přežije; nepovinně vlastní denní senzory v `text.mar_fve_zdroj_*_dnes`, výchozí prázdné). Dashboard MaR už nejmenuje žádnou entitu střídače — schéma funguje s jakýmkoli měničem.
- FVE TUV: práh „Vypnout, až baterie klesne pod … %“ jde nastavit po 1 % (dřív po 5 %).
- Příručka po celkové kontrole: Topit (zruší útlum, přepne do zimy; běžící kompresor = typicky TUV), kde se volí provozní režim TČ, kdy svítí kameny, měkký × tvrdý strop u návnady zpátečky, počet obrázků schématu, úvod Režimů, jednotně pomlčka u startů.
- Teploty (ouško): výstup topné vody čárkovaně červeně, bez výplně; rozsah osy nezvětšuje, hodnota mimo graf se ukáže u kraje se šipkou.
- Příručka: přesnější popis Netopit ve VYP, snímky v kapitole Trendy (Souhrn, Energie celkem, grafy po dnech), odrážka o výstupu v oušku Teploty; „pravidlo palce“ → „orientačně platí“, zrušena poslední značka XXX.
- Příručka: oddíl „Ouška — grafy přes schéma“ v kapitole Schéma (Výkon, Teploty, Počasí) se snímky z provozu.
- Výkon: když kompresor stojí, ukáže se u COP hodnota „0,0“ (dřív tam nebylo nic).
- Ouška: funkční vlevo (Schéma, Teploty, Výkon, Počasí), dvě připravovaná vpravo jen jako prázdný ztlumený tvar bez nápisu.
- Okno ve zdi: hodnoty „teď“ u všech pěti čar (přibyl výstup a cíl místnosti); překreslí se do minuty po rozjezdu či zastavení kompresoru, začátku či konci TUV a odmrazování (jinak à 5 min), mřížka končí přesně v „teď“.
- Výkon: hodnoty na konci čar (výkon, příkon v kW, COP) před osou COP; nahoře jen malé „kW“ a „COP“ nad osami místo velkého čísla; šedý pruh ohřevu TUV a odmrazování s popiskem nad ním.
- Teploty: popisek pásu říká, co v něm bylo — „TUV“, „odmraz.“ (nebo obojí) — u každého pásu, kam se vejde.
- Okno ve zdi: malé teploty přímo ve schématu mezi tepelným čerpadlem a bojlerem (`image.mar_teploty_mini`), vidět pořád, bez vypínače. 6 h bez os: místnost proti cíli, výstup, skutečná a požadovaná zpátečka; růžová mezera výstup–zpátečka ukazuje chod stroje; TUV a odmrazování šedým pruhem; hodnoty „teď“ u pravé hrany. Klepnutí otevře ouško Teploty. Obnova po 5 minutách.
- Ouško Výkon (místo Energie): malý graf vložený přes topnou soustavu ve schématu (od trubky z AKU po tlačítko FVE topení, výška AKU) — tepelný výkon a příkon jako plochy, COP na pravé ose, 12 h, velké COP nahoře. Zapíná a vypíná se klepnutím na ouško (`switch.mar_vrstva_vykon`, pamatuje si stav), nezávisle na Teplotách a Počasí.
- Počasí: min a max i v historii venkovní teploty (jen skutečné vrcholy, ne useknutý kraj okna).
- Ouško Počasí: noci jako jemně šedé pozadí (západ → východ slunce z HA), T ekv tečkovaně dopředu stejným vzorcem jako MaR — končí, kam ještě sahá okno předpovědi (konec předpovědi minus hodiny předpovědi z nastavení), blok „venku teď / T ekv teď / T ekv za 12 h“, minimum a maximum předpovědi.
- Ouško Počasí (`image.mar_pocasi`): 24 h zpět a 24 h dopředu — venkovní teplota, T ekv, průměrná předpověď a oba zdroje, okno průměrování, ryska „teď“ a nahoře ikonky počasí po 3 h se srážkami (značky met.no, žádný dotaz navíc). Koordinátor si pro graf ponechá celou staženou předpověď; výpočet regulace beze změny.
- Ouška pod schématem: Schéma, Teploty, Energie, Ekviterma, Počasí, Stroj. Funkční je zatím Teploty, ostatní jsou ztlumená. Volba `select.mar_vrstva` se po 5 minutách sama vrátí na Schéma (je společná pro všechna zařízení).
- Graf Teploty (`image.mar_teploty`) přes celé schéma: místnost proti cíli, požadovaná a skutečná zpátečka, ekviterma bez přídavku s pravou osou T ekv, přídavek na místnost, pásy TUV a odmrazování. 12 h z recorderu, kreslí se jen při otevřeném oušku, obnova po 5 minutách. Klepnutím na graf zpět na schéma.
- Dashboard pro skládání s integrací Acond (od Acond 0.3.0): okna MaR odpovídají pracovnímu dashboardu `pokus2` (Režimy, FVE TUV, Statistika a jejich podokna včetně Profilů a Nastavení), adresy `/acond-dashboard/mar_…`.
- Vsuvka `dashboard/pohled_schema.yaml`: Schéma soustavy nahoře v okně Pohled integrace Acond (tlačítka režimů Acondu zůstávají). Schéma je dál i jako samostatné podokno `/acond-dashboard/mar_schema`.
- Oba soubory generuje `dashboard_src/gen_views.py` z jediného zdroje `dashboard_src/mar_dashboard.yaml`.

### Opraveno
- Krátké odmrazování a ohřev TUV v grafech nepropadnou: krok mřížky (5 min) se označí, když děj proběhl kdykoli během něj, ne jen v jeho okamžiku (Teploty, okno ve zdi, Výkon).
- Schéma na tabletu ve velkém zobrazení blikalo a spodek (tlačítka, ouška) se rozpadal do vodorovných pruhů: pohyblivé vrstvy (kuličky, vrtulky, větrák, ventil, bivalence) byly obrázky přes celé schéma a s každým pohybem se překreslovalo všechno. Teď má každá jen svůj výřez; vzhled beze změny (ověřeno porovnáním pixelů).

### Změněno
- Schéma: zeď je mezi trubkami přerušená (okno s malými teplotami); místo nápisu „Tepelné čerpadlo“ jsou pod strojem otáčky (v závorce strop) na jednom řádku, zpátečka se přesunula pod modrou trubku, výstupní teplota nad ohyb červené. Příručka: obrázek schématu a popis (nová položka 15).
- Manifest: `http` uveden v závislostech (používá se pro `/mar-schema/`). Chování beze změny.
- Počasí: výhled T ekv tence čárkovaně až na konec grafu (+24 h) — koordinátor drží 24 h + hodiny předpovědi z nastavení; venkovní teplota tyrkysově (modrá splývala s fialovou T ekv); rezerva nad a pod křivkami, aby se popisky min/max vešly.
- Ouška bez probliknutí: graf se kreslí na pozadí a do aplikace jde až hotový; s otevřeným ouškem se předkreslují všechny grafy (přepnutí mezi nimi je okamžité); úplně první kreslení po startu kryje plocha „Kreslím graf…“ místo prosvítajícího schématu.
- Graf Teploty: čára a výplň místnosti pokračují pásem TUV (ohřev vody místnost neovlivní), pás je v panelu místnosti jen slabě podbarvený.
- Graf Teploty: osa zpátečky začíná na 19,5 °C, nižší hodnoty se kreslí tečkovaně po spodním okraji; požadovaná 60 °C se bere jako ohřev TUV (šedý pás, mimo osu); nejvýš 7 popisků; cíl místnosti v záhlaví (nepřekrývá se s hodnotou).
- Schéma v okně Pohled integrace Acond přes celou šířku (`grid_options: columns: full`).
- Příručka se posílá bez dlouhé mezipaměti, aplikace po aktualizaci hned ukáže novou.
- Generátor schématu zapisuje SVG vedle sebe (dřív do neexistující podsložky).
- Nastavení: šipka zpět vrací tam, odkud jsi přišel (Schéma v okně Pohled nebo podokno Schéma), místo pevně na podokno Schéma.
- Příručka: nové oddíly ve Statistice (tabulka dnes/včera/7 dnů, co znamenají řádky, statistika po dnech), FVE TUV „Jak číst grafy“, další obrázky.

## [0.17.5] - 2026-09-30

První verze v tomto repozitáři. Kód odpovídá instalaci ověřené na železe.

### Obsah
- Ekviterma s modelovou teplotou (minulost + předpověď) a korekcí na místnost.
- Strategie Ekviterma, Minimum, Stálá teplota, Boost, Bez MaR; kameny Topit / Netopit.
- Programy Zebra, Den/noc, Okna ± teploty, Dovolená; režim vypínání Útlum.
- FVE TUV a FVE topení (s baterií i bez ní), Badget.
- Schéma soustavy jako první okno, stav regulace jako obrázek, okno Nastavení.
- Profily nastavení, statistika, trendy, příručka.
