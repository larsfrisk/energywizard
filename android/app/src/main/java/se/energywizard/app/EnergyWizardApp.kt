package se.energywizard.app

import android.app.Application
import se.energywizard.app.widget.WidgetRefreshWorker

class EnergyWizardApp : Application() {
    override fun onCreate() {
        super.onCreate()
        WidgetRefreshWorker.schedulePeriodic(this)
    }
}
