package se.energywizard.app.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import kotlinx.serialization.encodeToString

data class AppConfig(
    val token: String = "",
    val localUrl: String = "",
    val remoteUrl: String = "",
    val appName: String = "EnergyWizard",
    val activeUrl: String = "",
    val role: String = "guest",
    val biometricEnabled: Boolean = true,
    val selectedCarId: String = ""
) {
    val isPaired: Boolean
        get() = token.startsWith(PairingParser.TOKEN_PREFIX) && (localUrl.isNotBlank() || remoteUrl.isNotBlank())

    fun allowedOrigins(): Set<String> =
        listOf(localUrl, remoteUrl, activeUrl).mapNotNull { PairingParser.originOf(it) }.toSet()
}

class AppConfigStore(context: Context) {
    private val prefs: SharedPreferences = createEncryptedPrefs(context.applicationContext)

    fun load(): AppConfig = AppConfig(
        token = prefs.getString(KEY_TOKEN, "").orEmpty(),
        localUrl = prefs.getString(KEY_LOCAL_URL, "").orEmpty(),
        remoteUrl = prefs.getString(KEY_REMOTE_URL, "").orEmpty(),
        appName = prefs.getString(KEY_APP_NAME, "EnergyWizard").orEmpty().ifBlank { "EnergyWizard" },
        activeUrl = prefs.getString(KEY_ACTIVE_URL, "").orEmpty(),
        role = prefs.getString(KEY_ROLE, "guest").orEmpty(),
        biometricEnabled = prefs.getBoolean(KEY_BIOMETRIC, true),
        selectedCarId = prefs.getString(KEY_CAR_ID, "").orEmpty()
    )

    fun savePairing(payload: PairingPayload, activeUrl: String, role: String) {
        prefs.edit()
            .putString(KEY_TOKEN, payload.token)
            .putString(KEY_LOCAL_URL, payload.localUrl)
            .putString(KEY_REMOTE_URL, payload.remoteUrl)
            .putString(KEY_APP_NAME, payload.name)
            .putString(KEY_ACTIVE_URL, activeUrl)
            .putString(KEY_ROLE, role)
            .apply()
    }

    fun updateActiveUrl(url: String, role: String? = null) {
        prefs.edit().apply {
            putString(KEY_ACTIVE_URL, url)
            if (role != null) putString(KEY_ROLE, role)
        }.apply()
    }

    fun setBiometricEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_BIOMETRIC, enabled).apply()
    }

    fun saveSummary(summary: WidgetSummary) {
        prefs.edit()
            .putString(KEY_LAST_SUMMARY, EwJson.encodeToString(summary))
            .putString(KEY_ROLE, summary.role)
            .apply()
    }

    fun loadSummary(): WidgetSummary? {
        val raw = prefs.getString(KEY_LAST_SUMMARY, null) ?: return null
        return try { EwJson.decodeFromString<WidgetSummary>(raw) } catch (_: Exception) { null }
    }

    fun clearAll() {
        prefs.edit().clear().apply()
    }

    companion object {
        private const val FILE_NAME = "ew_secure_prefs"
        private const val KEY_TOKEN = "token"
        private const val KEY_LOCAL_URL = "local_url"
        private const val KEY_REMOTE_URL = "remote_url"
        private const val KEY_APP_NAME = "app_name"
        private const val KEY_ACTIVE_URL = "active_url"
        private const val KEY_ROLE = "role"
        private const val KEY_BIOMETRIC = "biometric_enabled"
        private const val KEY_CAR_ID = "selected_car_id"
        private const val KEY_LAST_SUMMARY = "last_summary"

        private fun createEncryptedPrefs(context: Context): SharedPreferences {
            val masterKey = MasterKey.Builder(context)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            return EncryptedSharedPreferences.create(
                context,
                FILE_NAME,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
            )
        }
    }
}
