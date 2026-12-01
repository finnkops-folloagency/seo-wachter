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

## De sheet van de klant

| Tabblad | Voor wie | Wat |
|-|-|-|
| Acties | klant | één rij per actie; de klant werkt **Status** en **Opmerking** bij |
| Te beoordelen | consultant | nieuwe acties en interne meldingen; kolom **Besluit**: Doorzetten of Negeren |
| Details | klant en consultant | alle URL's per actie |
| _Geheugen | tool (verborgen) | wat de tool onthoudt tussen runs |

Wat de statussen betekenen:

- **Nieuw** en **Open:** gezet door de tool.
- **In behandeling:** gezet door de klant.
- **Gereed voor controle:** gezet door de klant. De tool controleert dit de volgende nacht en zet het op *Opgelost (geverifieerd)* of op *Nog niet opgelost*.
- **Opnieuw open:** het probleem kwam terug.
- **Geaccepteerd (geen actie):** gezet door de consultant. De tool raakt deze rij nooit meer aan.

## Eenmalige installatie voor Follo

1. **Google Cloud-project** (van Follo, niet van een persoon):
   1. Zet daarin de **Google Search Console API**, de **Google Analytics Data API** en de **Google Sheets API** aan.
   2. Maak een **service account** aan en download een JSON-sleutel.
2. **GitHub:** zet de inhoud van die JSON als repository secret `GOOGLE_SERVICE_ACCOUNT_JSON`. Verwijder de sleutel daarna van je computer.
3. **Slack:** maak per kanaal een incoming webhook en zet die als secret met een naam die begint met `SLACK_`, bijvoorbeeld `SLACK_WEBHOOK_FOLLO_SEO`.

## Een klant toevoegen (circa 10 minuten)

1. Voeg het e-mailadres van het service account toe:
   - in **Search Console** als gebruiker met rechten *Beperkt*;
   - in **GA4** als *Viewer*.
2. Maak een lege Google Sheet, deel die als *Bewerker* met het service account, en deel hem met de klant.
3. Kopieer `clients/_voorbeeld.yml` naar `clients/<klant>.yml` en vul het in. Laat `mode: review` staan.
4. Open een pull request. De tests valideren de config automatisch.
5. Heeft de klant een firewall of botbescherming (Cloudflare e.d.)? Vraag dan om de user-agent `FolloSEOWachter` te whitelisten. Krijgt de wachter de site niet te zien, dan meldt hij dat intern en stuurt hij niets naar de klant.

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

1. **Laag 1 en 2 (dit is gebouwd):** de dagelijkse wachter plus de verificatielus.
2. **Paginatypes:** de tool herkent zelf de sjablonen (product, categorie, blog) en controleert er een steekproef van, zodat "het sjabloon is kapot" één actie wordt.
3. **Releases herkennen:** veranderingen in de HTML-structuur van sjablonen herkennen, en de staging-omgeving controleren vóór livegang.
4. **Impact in euro's:** per actie de klikken uit GSC en de omzet uit GA4 van de getroffen pagina's.
5. **Afwijkingen signaleren:** per paginatype, met Google-updates als annotatie.
6. **Gerenderd versus ruwe HTML:** voor toppagina's, met een headless browser.
7. **Koppelingen:** Notion (SEO-project van de klant), tickets bij de developer van de klant, en het blok "deze maand opgelost" in de maandrapportage van FolloEngine.
8. **Weekoverzicht per consultant:** voor zijn hele portfolio.
9. **Onboarding-artifact:** een wizard die de klantconfig maakt en een pull request opent.
