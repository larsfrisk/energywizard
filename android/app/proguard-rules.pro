-keepattributes *Annotation*, InnerClasses
-dontnote kotlinx.serialization.AnnotationsKt
-keepclassmembers class se.energywizard.app.data.** {
    *** Companion;
}
-keepclasseswithmembers class se.energywizard.app.data.** {
    kotlinx.serialization.KSerializer serializer(...);
}
-keepclassmembers class se.energywizard.app.ui.EwNativeBridge {
    @android.webkit.JavascriptInterface <methods>;
}
