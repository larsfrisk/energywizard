package se.energywizard.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PairingParserTest {
    @Test
    fun parsesValidEwpairUri() {
        val uri = "ewpair://v1?token=ewt_0123456789abcdef0123456789&local=http%3A%2F%2F192.168.1.50%3A8088%2F&remote=https%3A%2F%2Few.example.se%2Fm%2F&name=Hemma"
        val res = PairingParser.parse(uri)
        assertTrue(res.isSuccess)
        val payload = res.getOrThrow()
        assertEquals("ewt_0123456789abcdef0123456789", payload.token)
        assertEquals("http://192.168.1.50:8088", payload.localUrl)
        assertEquals("https://ew.example.se/m", payload.remoteUrl)
    }

    @Test
    fun rejectsInsecureRemoteHttpAndDangerousSchemes() {
        val token = "ewt_0123456789abcdef0123456789"
        assertTrue(PairingParser.validateManual(token, "", "http://public.example.se/m").isFailure)
        assertTrue(PairingParser.validateManual(token, "javascript:alert(1)", "").isFailure)
        assertTrue(PairingParser.validateManual(token, "file:///etc/passwd", "").isFailure)
        assertFalse(PairingParser.isPrivateLanHost("example.com"))
    }
}
