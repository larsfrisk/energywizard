package se.energywizard.app.ui.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

object EwColors {
    val Canvas = Color(0xFF090F1D)
    val Surface = Color(0xFF111A2E)
    val SurfaceElevated = Color(0xFF17233B)
    val Hairline = Color(0xFF1E2D4A)
    val Emerald = Color(0xFF22C55E)
    val EmeraldInk = Color(0xFF042110)
    val EmeraldTint = Color(0x1F22C55E)
    val Sky = Color(0xFF38BDF8)
    val Amber = Color(0xFFF59E0B)
    val Coral = Color(0xFFF87171)
    val CoralTint = Color(0x1FF87171)
    val TextPrimary = Color(0xFFF8FAFC)
    val TextSecondary = Color(0xFF94A3B8)
    val TextMuted = Color(0xFF64748B)
}

private val EwDarkColorScheme = darkColorScheme(
    primary = EwColors.Emerald,
    onPrimary = EwColors.EmeraldInk,
    primaryContainer = EwColors.EmeraldTint,
    onPrimaryContainer = Color(0xFF86EFAC),
    secondary = EwColors.Sky,
    onSecondary = Color(0xFF041C2C),
    secondaryContainer = EwColors.SurfaceElevated,
    onSecondaryContainer = EwColors.TextPrimary,
    background = EwColors.Canvas,
    onBackground = EwColors.TextPrimary,
    surface = EwColors.Surface,
    onSurface = EwColors.TextPrimary,
    surfaceVariant = EwColors.SurfaceElevated,
    onSurfaceVariant = EwColors.TextSecondary,
    outline = EwColors.Hairline,
    outlineVariant = EwColors.Hairline,
    error = EwColors.Coral,
    onError = Color(0xFF3B0A0A),
    errorContainer = EwColors.CoralTint,
    onErrorContainer = Color(0xFFFECACA),
)

private val EwTypography = Typography(
    headlineMedium = TextStyle(
        fontWeight = FontWeight.Bold,
        fontSize = 26.sp,
        lineHeight = 32.sp,
        letterSpacing = (-0.4).sp,
    ),
    headlineSmall = TextStyle(
        fontWeight = FontWeight.Bold,
        fontSize = 22.sp,
        lineHeight = 28.sp,
        letterSpacing = (-0.25).sp,
    ),
    titleLarge = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 18.sp,
        lineHeight = 24.sp,
        letterSpacing = (-0.1).sp,
    ),
    titleMedium = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 16.sp,
        lineHeight = 22.sp,
    ),
    titleSmall = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 14.sp,
        lineHeight = 20.sp,
    ),
    bodyLarge = TextStyle(
        fontWeight = FontWeight.Normal,
        fontSize = 15.sp,
        lineHeight = 22.sp,
        letterSpacing = 0.1.sp,
    ),
    bodyMedium = TextStyle(
        fontWeight = FontWeight.Normal,
        fontSize = 14.sp,
        lineHeight = 20.sp,
        letterSpacing = 0.1.sp,
    ),
    bodySmall = TextStyle(
        fontWeight = FontWeight.Normal,
        fontSize = 12.sp,
        lineHeight = 17.sp,
        letterSpacing = 0.15.sp,
    ),
    labelLarge = TextStyle(
        fontWeight = FontWeight.SemiBold,
        fontSize = 14.sp,
        lineHeight = 20.sp,
    ),
    labelMedium = TextStyle(
        fontWeight = FontWeight.Medium,
        fontSize = 12.sp,
        lineHeight = 16.sp,
    ),
)

private val EwShapes = Shapes(
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(14.dp),
    large = RoundedCornerShape(18.dp),
    extraLarge = RoundedCornerShape(24.dp),
)

@Composable
fun EnergyWizardTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = EwDarkColorScheme,
        typography = EwTypography,
        shapes = EwShapes,
        content = content,
    )
}
