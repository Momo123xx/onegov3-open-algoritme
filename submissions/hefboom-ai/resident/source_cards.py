"""Resident-facing source labels; source IDs and URLs stay in the explanation."""

ROW_ONE = 'Bekijk de bron'
ROW_MANY = 'Bekijk de [n] bronnen'
QA_ONLY_HEADING = 'Bronnen bij uw vragen'

COMMON = {
    'rule': {
        'name': 'Openbare regel over gezag',
        'where': 'Dit is de regel van het programma in de versie die we voor dit voorbeeld gebruiken.',
        'link': 'Lees de regel over gezag',
    },
    'authority-definition': {
        'name': 'Uitleg bij het programma: wat is gezag?',
        'where': 'De Rijksdienst voor Identiteitsgegevens legt hier uit wat gezag betekent.',
        'link': 'Lees wat gezag betekent',
    },
    'passport-law': {
        'name': 'Paspoortwet, artikel 34',
        'where': 'In artikel 34 staan de regels over toestemming voor een paspoort voor een kind.',
        'link': 'Lees de Paspoortwet',
    },
    'registration': {
        'name': 'Het programma in het Algoritmeregister',
        'where': 'De overheid beschrijft hier het programma en welke gegevens het gebruikt.',
        'link': 'Bekijk het programma in het Algoritmeregister',
    },
}

BEFORE_DECISION = {
    'status': {
        'name': 'Fictief dossier: stand van de aanvraag',
        'where': 'In het dossier van dit voorbeeld staat dat de gemeente nog geen besluit heeft genomen.',
    },
    'manual-check': {
        'name': 'Fictief dossier: controle van toestemming',
        'where': 'In het dossier van dit voorbeeld staat dat de gemeente nog moet nagaan wie toestemming moet geven.',
    },
    'not-yet-objection': {
        'name': 'Fictief dossier: wanneer bezwaar kan',
        'where': 'In het dossier staat dat er nog geen besluit is en dat u pas na een besluit bezwaar kunt maken.',
    },
    'minor': {
        'name': 'Testgegevens van het programma: leeftijd',
        'where': 'In de test staat dat het kind jonger is dan 18 jaar.',
        'link': 'Bekijk de leeftijd in de test',
    },
    'resident-register': {
        'name': 'Testgegevens van het programma: inschrijving',
        'where': 'De test zegt in welk register het kind staat ingeschreven.',
        'link': 'Bekijk de inschrijving in de test',
    },
    'outcome': {
        'name': 'Uitkomst in de test van het programma',
        'where': 'De test laat zien dat het programma niet kon bepalen wie gezag heeft. Dat betekent niet dat niemand gezag heeft.',
        'link': 'Bekijk de uitkomst in de test',
    },
    'extract-policy': {
        'name': 'Voorbeeldprocedure voor een paspoort: uittreksel',
        'where': 'Bij deze uitkomst vraagt de gemeente in dit voorbeeld om een uittreksel uit het gezagsregister.',
    },
    'extract': {
        'name': 'Rechtspraak: uittreksel uit het gezagsregister',
        'where': 'Op de website van de Rechtspraak staat hoe u een uittreksel opvraagt.',
        'link': 'Lees hoe u een uittreksel opvraagt',
    },
    'correction': {
        'name': 'NederlandWereldwijd: inschrijving aanpassen',
        'where': 'Hier staat hoe u gegevens laat aanpassen in het register voor niet-inwoners.',
        'link': 'Lees hoe u uw inschrijving laat aanpassen',
    },
    'qa-decision-authority': {
        'name': 'Fictief dossier: wie beslist over het paspoort',
        'where': 'In het dossier van dit voorbeeld staat dat de gemeente over de paspoortaanvraag beslist.',
    },
}

AFTER_DECISION = {
    'decision': {
        'name': 'Fictieve besluitbrief: afwijzing',
        'where': 'In de besluitbrief van dit voorbeeld staat dat de gemeente de paspoortaanvraag heeft afgewezen.',
    },
    'missing-consent': {
        'name': 'Fictieve besluitbrief: toestemming van een ouder',
        'where': 'Volgens de voorbeeldbrief had de gemeente de toestemming niet ontvangen. Dat betekent niet dat die ouder toestemming weigerde.',
    },
    'court-consent': {
        'name': 'Fictieve besluitbrief: toestemming van de rechter',
        'where': 'Volgens de voorbeeldbrief had de gemeente geen toestemming van de rechter in plaats van een ouder ontvangen.',
    },
    'objection': {
        'name': 'Fictieve besluitbrief en de wet: bezwaar maken',
        'where': 'In de voorbeeldbrief staat waar u bezwaar maakt en hoeveel tijd u daarvoor hebt. De regels staan in artikel 3:45 en artikel 6:7 van de Algemene wet bestuursrecht.',
        'link': 'Lees de Algemene wet bestuursrecht',
    },
    'minor': {
        'name': 'Testgegevens van het programma: leeftijd',
        'where': 'In de test staat dat het kind jonger is dan 18 jaar.',
        'link': 'Bekijk de leeftijd in de test',
    },
    'parents': {
        'name': 'Testgegevens van het programma: ouders',
        'where': 'De test noemt de twee ouders van het kind.',
        'link': 'Bekijk de ouders in de test',
    },
    'marriage': {
        'name': 'Testgegevens van het programma: huwelijk',
        'where': 'In de test staat dat de ouders na de geboorte van hun kind een tijd getrouwd waren.',
        'link': 'Bekijk het huwelijk in de test',
    },
    'outcome': {
        'name': 'Uitkomst in de test van het programma',
        'where': 'In deze test is de uitkomst dat de ouders samen gezag hebben.',
        'link': 'Bekijk de uitkomst in de test',
    },
    'correction': {
        'name': 'Voorbeeldprocedure en de wet: gegevens aanpassen',
        'where': 'De voorbeeldprocedure verwijst naar de gemeente waar het kind staat ingeschreven. De Wet basisregistratie personen gaat over dit register.',
        'link': 'Lees de Wet basisregistratie personen',
    },
    'court-route': {
        'name': 'Rechtspraak: toestemming vragen aan de rechter',
        'where': 'De Rechtspraak legt uit hoe u de rechter om toestemming vraagt in plaats van een ouder.',
        'link': 'Lees hoe u toestemming vraagt aan de rechter',
    },
}

CARDS = {
    'common': COMMON,
    'before_decision': BEFORE_DECISION,
    'after_decision': AFTER_DECISION,
}
