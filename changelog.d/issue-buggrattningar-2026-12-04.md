- **Inga falsklarm om att huvudloopen står still (#643, #716-#720).** Frös containern, sov datorn eller hoppade klockan
  (NTP) rapporterades det som ett stillestånd på en slumpmässig rad. Vakttråden mäter nu sitt eget varv med den monotona
  klockan och hoppar över kontrollen efter en paus eller ett klockhopp. Databasanslutningen får också en tidsgräns på
  10 s i stället för operativsystemets flera minuter.
- **Home Assistant: 502/503 vid omstart är inte längre ett programfel (#629).** Ett 4xx-svar visar nu HA:s eget
  felmeddelande, så att det syns vilken entitet eller vilket värde HA avvisade.
- **Elbil: kostnad även utan effektgivare (#578).** Har laddboxen bara en sessionsmätare räknas energin och kostnaden ur
  den, i stället för 0 kWh och 0 kr.
- **Konfiguration → Bilar: den sparade skanningen ser inte längre ut som gällande inställning (#604).** Bilarna från
  en gammal skanning fälls ihop; det som gäller står under Bilar i house_config.yaml.
- **Batteri i samarbete: förklarar hur man låter EnergyWizard styra (#714).** Beslutstexten säger nu att man sätter
  `control: styr` under `battery` i house_config.yaml.
