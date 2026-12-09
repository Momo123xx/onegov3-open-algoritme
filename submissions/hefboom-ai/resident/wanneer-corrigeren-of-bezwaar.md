# Een fout verbeteren of bezwaar maken?

Twee voorbeelden met verzonnen gegevens. Dit zijn geen echte brieven van een gemeente.

## Mees — de gemeente heeft nog niet beslist

**Wanneer krijgt u uitleg?** In dit voorbeeld krijgt u de uitleg terwijl de gemeente uw aanvraag nog bekijkt. Zo kunt u de gegevens controleren vóór het besluit.

**Wat kijkt u na?** De uitleg zegt dat Mees jonger is dan 18 jaar en in het register voor niet-inwoners staat. Door die twee gegevens weet het programma niet wie gezag heeft over Mees. Het zegt niet dat niemand gezag heeft.

- **Klopt een gegeven in het register niet?** [Bekijk hoe u het laat aanpassen](https://www.nederlandwereldwijd.nl/rni/gegevens-wijzigen).
- **Kloppen de gegevens?** [Vraag bij de rechtbank een overzicht uit het gezagsregister op](https://rechtspraak.nl/zelf-regelen/uittreksel-gezagsregister). De gemeente moet nog controleren wie toestemming moet geven voor het paspoort.
- **Bezwaar maken?** Er is nog geen besluit over het paspoort. U kunt daarom nu nog geen bezwaar maken. De termijn is nog niet begonnen.

## Bert — de gemeente heeft de aanvraag afgewezen

**Wanneer krijgt u uitleg?** In dit voorbeeld krijgt u de uitleg bij het besluit. Zo kunt u meteen kijken of de reden klopt.

**Wat kijkt u na?** Had de gemeente toestemming van Aart ontvangen toen zij het besluit nam? Of had zij toestemming van de rechter ontvangen in plaats van Aart? In dit voorbeeld had zij geen van beide ontvangen. Dat betekent niet dat Aart heeft geweigerd. Controleer ook de leeftijd van Bert en wie zijn ouders zijn. Waren zijn ouders na zijn geboorte een tijd met elkaar getrouwd?

- **Klopt een gegeven in het persoonsregister niet?** Vraag de gemeente waar Bert staat ingeschreven om het gegeven aan te passen. Daarmee maakt u geen bezwaar tegen de afwijzing.
- **Klopt de reden voor de afwijzing volgens u niet?** U kunt bezwaar maken bij de gemeente die het besluit nam. Leg uit wat volgens u niet klopt. Bijvoorbeeld: de toestemming was al binnen toen de gemeente het besluit nam.
- **Hoeveel tijd heeft u?** U heeft zes weken. Die termijn begint op de dag nadat de gemeente het besluit bekendmaakt. Kijk in de brief met het besluit hoe u bezwaar maakt. Wilt u ook een gegeven laten aanpassen? Wacht met bezwaar maken niet tot het gegeven is aangepast.

---

## Bronnen en test voor de demo

- **Mees:** Start bij `/letter/mees` en volg de QR of link naar `/case/mees`. Het [dossier](../examples/mees.case.json) onderbouwt de stand van de aanvraag, de twee gebruikte gegevens, de vervolgstap en de correctieroute. De [vaste RvIG-regel](https://github.com/BRP-API/brp-api-gezag/blob/1d736060ff14bb912c5e970ef6de4f07db2c1597/features/specs/gezag-meerderjarige/meerderjarige-rni.feature#L14) en [testuitkomst](https://github.com/BRP-API/brp-api-gezag/blob/1d736060ff14bb912c5e970ef6de4f07db2c1597/features/specs/gezag-meerderjarige/meerderjarige-rni.feature#L27) onderbouwen alleen wat het programma niet kon bepalen. Uitleg aanbieden vóór het besluit is een keuze voor deze demo, geen claim over echte verzending.
- **Bert:** Start bij `/letter/bert` en volg de QR of link naar `/case/bert`. Het [dossier](../examples/bert-besluit.case.json) koppelt de drie gebruikte gegevens aan de [vaste RvIG-regel](https://github.com/BRP-API/brp-api-gezag/blob/1d736060ff14bb912c5e970ef6de4f07db2c1597/features/specs/twee-ouders-met-relatie.feature#L17). De [fictieve beslissing](../examples/input/bert-gemeentelijk-besluit.json) onderbouwt de afwijzing, de niet-ontvangen toestemmingen en de bezwaartermijn. Er is geen echte einddatum. Voor uitleg bij het besluit, de termijn, de start en waar u bezwaar maakt: [Algemene wet bestuursrecht](https://wetten.overheid.nl/BWBR0005537), artikelen 3:45, 3:47, 6:4, 6:7 en 6:8.
- **Bewonertaak:** Geef de lezer beide voorbeelden. Vraag: “Bij Mees klopt de inschrijving niet. Bij Bert denkt u dat de toestemming al binnen was toen de gemeente besloot. Wat doet u in elk geval, bij wie, en wanneer?” Laat de lezer eerst zelf antwoorden. Geslaagd als de lezer bij Mees het loket voor correctie vindt en nog geen bezwaar maakt, en bij Bert bezwaar maakt bij de beslissende gemeente binnen zes weken vanaf de dag na bekendmaking, zonder op een eventuele correctie te wachten.
