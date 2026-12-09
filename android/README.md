# EnergyWizard Android (`#786`)

Tunn, fristående Android-klient (Kotlin + Jetpack Compose + Glance) som återanvänder `ewapp` i en värdlåst WebView för alla fem huvudflikar och lägger till:

- **QR-parning (`ewpair://v1`)** och manuell koppling mot `Authorization: Bearer`-enhetstokens (`#785`).
- **Krypterad lagring** via `EncryptedSharedPreferences` (AES-256-GCM).
- **Automatisk LAN ↔ fjärr-växling** med mDNS-sökning och snabb hälsokoll mot `/api/mobile/ping`.
- **Två hemskärms-widgets (Jetpack Glance + WorkManager):**
  1. **Elpris & flöde** – aktuellt elpris, live-effekt och besparing (döljs i gästläge).
  2. **Elbil & snabbladdning** – SoC %, nästa laddfönster samt **Ladda nu** och **Auto** (döljs i gästläge).
- **Biometrisk bekräftelse (`BiometricPrompt`)** som extra steg vid känsliga åtgärder.

## Ladda upp till `murre87/energywizard-android` och bygg APK automatiskt

1. Packa upp zip-filen i en mapp på din dator och kör:
   ```bash
   git init
   git add .
   git commit -m "Initial EnergyWizard Android app (#786)"
   git branch -M main
   git remote add origin https://github.com/murre87/energywizard-android.git
   git push -u origin main
   ```
   *(Vill du lägga koden i en egen gren i stället för `main`, byt `git branch -M main` och `git push -u origin main` mot `git checkout -b feat/android-v1` och `git push -u origin feat/android-v1`.)*
2. Gå till **Actions** på GitHub → klicka på körningen **Android CI & APK** → ladda ner **`energywizard-android-debug-apk`** under **Artifacts**!
