package se.energywizard.app.data

import kotlinx.serialization.Serializable
import java.net.URI
import java.net.URLDecoder
import java.nio.charset.StandardCharsets

data class PairingPayload(
    val token: String,
    val localUrl: String = "",
    val remoteUrl: String = "",
    val name: String = "EnergyWizard"
)

@Serializable
private data class JsonPairingDto(
    val token: String = "",
    val local: String = "",
    val remote: String = "",
    val name: String = "EnergyWizard"
)

object PairingParser {
    const val TOKEN_PREFIX = "ewt_"

    fun parse(rawInput: String): Result<PairingPayload> {
        val trimmed = rawInput.trim()
        if (trimmed.isEmpty()) return Result.failure(IllegalArgumentException("Tom parningskod"))
        return if (trimmed.startsWith("{")) parseJson(trimmed) else parseUri(trimmed)
    }

    fun validateManual(
        token: String,
        localUrl: String,
        remoteUrl: String,
        name: String = "EnergyWizard"
    ): Result<PairingPayload> {
        val cleanToken = token.trim()
        if (!cleanToken.startsWith(TOKEN_PREFIX) || cleanToken.length < 16 || cleanToken.length > 256) {
            return Result.failure(IllegalArgumentException("Ogiltig enhetstoken (måste börja med ewt_)"))
        }
        val cleanLocal = normalizeAndValidateUrl(localUrl, allowLocalHttp = true)
            .getOrElse { return Result.failure(it) }
        val cleanRemote = normalizeAndValidateUrl(remoteUrl, allowLocalHttp = false)
            .getOrElse { return Result.failure(it) }
        if (cleanLocal.isEmpty() && cleanRemote.isEmpty()) {
            return Result.failure(IllegalArgumentException("Ange minst en lokal adress eller fjärradress"))
        }
        val cleanName = name.trim().ifEmpty { "EnergyWizard" }.take(60)
        return Result.success(PairingPayload(cleanToken, cleanLocal, cleanRemote, cleanName))
    }

    fun normalizeAndValidateUrl(rawUrl: String, allowLocalHttp: Boolean): Result<String> {
        val cleaned = rawUrl.trim().trimEnd('/')
        if (cleaned.isEmpty()) return Result.success("")
        val uri = try { URI(cleaned) } catch (_: Exception) {
            return Result.failure(IllegalArgumentException("Ogiltig adress: $cleaned"))
        }
        val scheme = uri.scheme?.lowercase() ?: ""
        val host = uri.host?.lowercase() ?: ""
        if (host.isEmpty()) return Result.failure(IllegalArgumentException("Saknar värdnamn i adress: $cleaned"))
        return when (scheme) {
            "https" -> Result.success(cleaned)
            "http" -> if (allowLocalHttp && isPrivateLanHost(host)) {
                Result.success(cleaned)
            } else {
                Result.failure(IllegalArgumentException("HTTP tillåts bara på lokalt nätverk (.local eller privat IP); använd HTTPS för fjärradress"))
            }
            else -> Result.failure(IllegalArgumentException("Otillåtet URL-schema: $scheme"))
        }
    }

    fun isPrivateLanHost(host: String): Boolean {
        val h = host.trim().lowercase().removeSurrounding("[", "]")
        if (h == "localhost" || h.endsWith(".local")) return true
        val parts = h.split(".")
        if (parts.size != 4) return false
        val octets = parts.map { it.toIntOrNull() ?: return false }
        if (octets.any { it !in 0..255 }) return false
        return when (octets[0]) {
            10, 127 -> true
            192 -> octets[1] == 168
            172 -> octets[1] in 16..31
            else -> false
        }
    }

    fun originOf(url: String): String? {
        if (url.isBlank()) return null
        val uri = try { URI(url) } catch (_: Exception) { return null }
        val scheme = uri.scheme?.lowercase() ?: return null
        val host = uri.host?.lowercase() ?: return null
        if (scheme != "http" && scheme != "https") return null
        val port = when {
            uri.port > 0 -> uri.port
            scheme == "https" -> 443
            else -> 80
        }
        return "$scheme://$host:$port"
    }

    private fun parseUri(raw: String): Result<PairingPayload> {
        val uri = try { URI(raw) } catch (_: Exception) {
            return Result.failure(IllegalArgumentException("Ogiltig parningslänk"))
        }
        if (uri.scheme?.lowercase() != "ewpair" || uri.host?.lowercase() != "v1") {
            return Result.failure(IllegalArgumentException("Parningslänken måste börja med ewpair://v1?"))
        }
        val params = parseQuery(uri.rawQuery.orEmpty())
        return validateManual(
            token = params["token"].orEmpty(),
            localUrl = params["local"].orEmpty(),
            remoteUrl = params["remote"].orEmpty(),
            name = params["name"] ?: "EnergyWizard"
        )
    }

    private fun parseJson(raw: String): Result<PairingPayload> {
        val dto = try { EwJson.decodeFromString<JsonPairingDto>(raw) } catch (_: Exception) {
            return Result.failure(IllegalArgumentException("Ogiltig JSON-parningskod"))
        }
        return validateManual(dto.token, dto.local, dto.remote, dto.name)
    }

    private fun parseQuery(rawQuery: String): Map<String, String> {
        if (rawQuery.isBlank()) return emptyMap()
        val out = linkedMapOf<String, String>()
        for (pair in rawQuery.split("&")) {
            val idx = pair.indexOf('=')
            if (idx <= 0) continue
            val k = URLDecoder.decode(pair.substring(0, idx), StandardCharsets.UTF_8.name())
            val v = URLDecoder.decode(pair.substring(idx + 1), StandardCharsets.UTF_8.name())
            out[k] = v
        }
        return out
    }
}
