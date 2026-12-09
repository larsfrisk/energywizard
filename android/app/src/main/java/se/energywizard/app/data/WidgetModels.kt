package se.energywizard.app.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

val EwJson = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
}

@Serializable
data class MobilePingResponse(
    val ok: Boolean = false,
    val role: String = "guest",
    val user: String = "",
    val version: String = ""
)

@Serializable
data class PriceSummary(
    val now: Double? = null,
    val spot: Double? = null,
    val mode: String = "",
    val level: String = "unknown"
)

@Serializable
data class FlowSummary(
    @SerialName("solar_w") val solarW: Int? = null,
    @SerialName("grid_w") val gridW: Int? = null,
    @SerialName("house_w") val houseW: Int? = null,
    @SerialName("battery_w") val batteryW: Int? = null,
    @SerialName("battery_soc") val batterySoc: Int? = null,
    @SerialName("ev_w") val evW: Int? = null
)

@Serializable
data class SavingsSummary(
    @SerialName("today_kr") val todayKr: Double? = null,
    @SerialName("month_kr") val monthKr: Double? = null,
    val pct: Double? = null
)

@Serializable
data class CarWidgetSummary(
    val id: String,
    val name: String,
    val soc: Int? = null,
    val charging: Boolean = false,
    val plugged: Boolean = false,
    @SerialName("power_kw") val powerKw: Double? = null,
    val mode: String = "auto",
    @SerialName("next_start") val nextStart: Long? = null,
    @SerialName("next_end") val nextEnd: Long? = null
)

@Serializable
data class WidgetSummary(
    val ok: Boolean = false,
    val v: Int = 1,
    val ts: String = "",
    val currency: String = "SEK",
    val unit: String = "kr",
    val role: String = "guest",
    val price: PriceSummary = PriceSummary(),
    val flow: FlowSummary = FlowSummary(),
    val savings: SavingsSummary? = null,
    val cars: List<CarWidgetSummary> = emptyList(),
    val summary: String? = null
) {
    val canControlCar: Boolean
        get() = role == "owner" || role == "family"
}
