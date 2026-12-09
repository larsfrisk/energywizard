package se.energywizard.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WidgetModelsTest {
    @Test
    fun decodesOwnerAndGuestSummaries() {
        val ownerJson = """{"ok":true,"v":1,"ts":"2026-12-09T12:00:00+01:00","currency":"SEK","unit":"kr","role":"owner","price":{"now":0.45,"spot":0.15,"mode":"C","level":"cheap"},"flow":{"solar_w":3200,"grid_w":-450,"house_w":1850,"battery_w":-900,"battery_soc":74,"ev_w":0},"savings":{"today_kr":42.4,"month_kr":815.6,"pct":28.4},"cars":[{"id":"tesla","name":"Tesla Model Y","soc":62,"charging":false,"plugged":true,"power_kw":0.0,"mode":"auto","next_start":1796818500,"next_end":1796820300}],"summary":"Billig el"}"""
        val owner = EwJson.decodeFromString<WidgetSummary>(ownerJson)
        assertTrue(owner.ok && owner.canControlCar)
        assertEquals(74, owner.flow.batterySoc)

        val guestJson = """{"ok":true,"v":1,"ts":"2026-12-09T12:00:00+01:00","currency":"SEK","unit":"kr","role":"guest","price":{"now":null,"spot":null,"mode":"","level":"unknown"},"flow":{"solar_w":null,"grid_w":null,"house_w":null,"battery_w":null,"battery_soc":null,"ev_w":null},"savings":null,"cars":[],"summary":null}"""
        val guest = EwJson.decodeFromString<WidgetSummary>(guestJson)
        assertFalse(guest.canControlCar)
        assertNull(guest.savings)
    }
}
