# Follo SEO-wachter

Dagelijkse technische SEO-controle per klant. De wachter vervangt geen Ahrefs of Screaming Frog. Hij controleert elke nacht automatisch wat er veranderd is, verifieert wat de klant heeft opgelost, en zet alles als concrete actie in klanttaal in de Google Sheet van de klant. De consultant krijgt alleen een melding als er echt iets is.

## Ontwerpprincipes

1. **Geen taalmodel in de dagelijkse run.** De vertaling van bevinding naar actie gebeurt met vaste actiekaarten (`src/seowachter/catalog/acties.yml`). Dat kost 0 tokens, is elke dag hetzelfde en is de kennisbank van Follo.
2. **Alleen gratis bronnen.** De wachter gebruikt de Search Console API (inclusief URL Inspection), de GA4 Data API en de Sheets API, plus lichte eigen HTTP-checks. Er is geen betaalde crawler nodig.
3. **Eén rij per probleem, nooit per dag.** Elke actie heeft een vaste ID (`SW-XXXXXXXX`) en één actie per type, met de URL's gebundeld.
4. **Nooit onterecht "opgelost".** Een actie gaat pas op *Opgelost (geverifieerd)* als de check die hem controleert vandaag betrouwbaar heeft gedraaid. Bij een blokkade door een firewall, een API-fout of een volle quota wordt niets afgesloten.
5. **Niets ongefilterd naar de klant.** Een nieuwe klant start in `review`-modus: acties komen eerst in *Te beoordelen*. Pas als de consultant de uitkomst vertrouwt, zet hij per type `auto` aan.
6. **Maatwerk zonder code.** Per klant kun je checks negeren, URL-patronen uitsluiten, de prioriteit aanpassen en drempels zetten in `clients/<klant>.yml`.

## Wat er elke nacht gecontroleerd wordt

- **Homepage:** bereikbaar en zonder noindex.
- **robots.txt:**
  - bereikbaar;
  - blokkeert niet alles;
  - wijzigingen gaan naar de consultant;
  - AI-crawlers geblokkeerd?
- **XML-sitemaps:**
  - bereikbaar en geldig;
  - plotselinge daling van het aantal URL's;
  - een roterende steekproef op foutcodes, noindex en een canonical naar elders. URL's die eerder fout waren, worden altijd opnieuw gecontroleerd.
- **Belangrijke pagina's** (vaste lijst plus de toppagina's uit Search Console):
  - foutcode of redirect;
  - noindex;
  - canonical naar elders of gewijzigd;
  - title ontbreekt;
  - traag.
- **Search Console:**
  - wat Google écht geïndexeerd heeft (URL Inspection);
  - welke canonical Google kiest;
  - sitemapfouten;
  - sitemaps die niet meer gelezen worden.
- **GA4:** tracking-uitval. Pas alarm als twee dagen op rij ver onder het normale niveau van dezelfde weekdag liggen, om valse alarmen door verwerkingsvertraging te voorkomen.

## Hoe consultants ermee werken

Consultants komen nooit in GitHub. Ze gebruiken alleen de wizard **SEO-wachter instellen** (een Claude-artifact, map `wizard/`).

1. **Klant aanmelden (eenmalig, circa 5 minuten).** De wizard gebruikt de Google- en Slack-koppelingen van de consultant om:
   - de Search Console- en GA4-properties te tonen waar hij al toegang toe heeft;
   - het tabblad in de klantsheet te controleren, of een nieuw tabblad aan te maken;
   - een intern werkbestand aan te maken en beide bestanden te delen met de wachter;
   - de klant in het register te zetten.

   Eén stap blijft handwerk: het service account toevoegen in Search Console en GA4. Google biedt daar geen API voor. De wizard geeft het adres met een kopieerknop en een directe link.
2. **Daarna niets meer.** Elk uur test de wachter de koppelingen van nieuwe klanten. Elke nacht draait de controle. Onder **Mijn klanten** ziet de consultant per klant de koppelstatus, het aantal open acties en wat er te beoordelen is.

De nachtelijke controle gebruikt nooit het account van de consultant. De klant geeft één keer toegang aan het Follo service account, dus alles blijft werken als een consultant vertrekt of de klant overdraagt.

## Waar alles staat

| Bestand | Voor wie | Wat |
|-|-|-|
| Klantsheet, tabblad naar keuze | klant | één rij per actie; de klant werkt **Status** en **Opmerking** bij |
| Klantsheet, tabblad `SEO-wachter details` | klant | alle URL's per actie |
| Intern werkbestand, `Te beoordelen` | consultant | nieuwe acties en interne meldingen; kolom **Besluit**: Doorzetten of Negeren |
| Intern werkbestand, `_Geheugen` | tool | wat de tool onthoudt tussen runs |
| SEO-wachter register | wizard en tool | één rij per klant met instellingen en koppelstatus |

Interne zaken staan bewust in een apart bestand. Een verborgen tabblad in de klantsheet kan de klant gewoon zichtbaar maken. De wachter overschrijft ook nooit een tabblad dat al andere gegevens bevat.

Wat de statussen betekenen:

- **Nieuw** en **Open:** gezet door de tool.
- **In behandeling:** gezet door de klant.
- **Gereed voor controle:** gezet door de klant. De tool controleert dit de volgende nacht en zet het op *Opgelost (geverifieerd)* of op *Nog niet opgelost*.
- **Opnieuw open:** het probleem kwam terug.
- **Geaccepteerd (geen actie):** gezet door de consultant. De tool raakt deze rij nooit meer aan.

## Eenmalige installatie (beheerder)

Niemand hoeft in GitHub secrets of variables in te stellen. Alles staat in `installatie.yml`, en daar staan geen geheimen in.

1. **Google Cloud** (één commando, in de gratis Google Cloud Shell):
   ```bash
   bash setup/installeer.sh <gcp-project-id> <github-eigenaar/repo> [bestaand-service-account]
   ```
   Het script zet de API's aan en laat GitHub zonder opgeslagen sleutel inloggen (Workload Identity Federation). Geef het bestaande service account mee als klanten dat adres al hebben toegevoegd.
2. **`installatie.yml`:** plak de twee regels die het script toont en commit. Het register-ID staat er al in.
3. **Register:** deel `SEO-wachter register` als *Bewerker* met het service account en vul het adres in op het tabblad `Instellingen`. Deel de map `Follo SEO-wachter` als *Bewerker* met de consultants.
4. **Slack (optioneel):** maak een beheersheet met tabblad `Geheimen` (kolommen *Sleutel* en *Waarde*), regel `slack_bot_token`. Deel hem **alleen** met het service account en jezelf, en zet het ID bij `beheer_sheet_id` in `installatie.yml`.
5. **Wizard:** deel het artifact *SEO-wachter instellen* met de organisatie. Consultants moeten de Google Sheets-, Google Drive-, Search Console-, Google Analytics- en Slack-connectoren aan hebben staan in Claude.

Is de installatie niet af, dan faalt de run met een melding die zegt wat er ontbreekt. Hij slaat zichzelf nooit meer stil over.

## Lokaal proefdraaien

```bash
pip install -e ".[dev]"
seowachter check clients
seowachter run clients/<klant>.yml --local out/      # CSV in out/<klant>/, geen Google nodig
pytest -q
```

## Kosten

- **Google-API's:** gratis binnen de quota.
- **GitHub Actions:** voldoende voor de eerste tientallen klanten.
- **Taalmodellen:** niet in gebruik in de dagelijkse run.

Bij circa 200 klanten wordt de runner verplaatst naar Cloud Run Jobs. Alleen `.github/workflows/dagelijks.yml` verandert dan.

## Roadmap

1. **Laag 1 en 2 (dit is gebouwd):** de dagelijkse wachter, de verificatielus, het register en de onboarding-wizard.
2. **Paginatypes:** de tool herkent zelf de sjablonen (product, categorie, blog) en controleert er een steekproef van, zodat "het sjabloon is kapot" één actie wordt.
3. **Releases herkennen:** veranderingen in de HTML-structuur van sjablonen herkennen, en de staging-omgeving controleren vóór livegang.
4. **Impact in euro's:** per actie de klikken uit GSC en de omzet uit GA4 van de getroffen pagina's.
5. **Afwijkingen signaleren:** per paginatype, met Google-updates als annotatie.
6. **Gerenderd versus ruwe HTML:** voor toppagina's, met een headless browser.
7. **Koppelingen:** Notion (SEO-project van de klant), tickets bij de developer van de klant, en het blok "deze maand opgelost" in de maandrapportage van FolloEngine.
8. **Weekoverzicht per consultant:** voor zijn hele portfolio.
9. **Wizard uitbreiden:** klantinstellingen bewerken (vaste pagina's, uitsluitingen) en acties beoordelen vanuit de wizard.
