- **SAJ: batteriet syns även när BMS-blocket bara svarar nollor.** På vissa SAJ-växelriktare (sett på H2 och HS3)
  svarar batteriets BMS-register bara med nollor, så drivrutinen trodde att det inte fanns något batteri. Nu läses
  batterinivå, spänning och ström från växelriktarens egen batterimätning i stället. Anläggningar utan batteri
  påverkas inte. SAJ HS3 finns nu med bland de testade modellerna (läsning verifierad, styrning fortfarande av).
