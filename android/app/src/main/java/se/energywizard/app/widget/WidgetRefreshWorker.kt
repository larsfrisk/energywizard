package se.energywizard.app.widget

import android.content.Context
import androidx.glance.appwidget.updateAll
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import se.energywizard.app.data.ApiResult
import se.energywizard.app.data.AppConfigStore
import se.energywizard.app.data.EnergyWizardApi
import java.util.concurrent.TimeUnit

class WidgetRefreshWorker(
    appContext: Context,
    params: WorkerParameters
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val store = AppConfigStore(applicationContext)
        val cfg = store.load()
        if (!cfg.isPaired) return Result.success()

        val api = EnergyWizardApi()
        return when (val res = api.fetchWidgetSummary(cfg)) {
            is ApiResult.Success -> {
                store.updateActiveUrl(res.baseUrl, res.data.role)
                store.saveSummary(res.data)
                EnergyPriceWidget().updateAll(applicationContext)
                CarChargeWidget().updateAll(applicationContext)
                Result.success()
            }
            is ApiResult.Unauthorized -> Result.failure()
            is ApiResult.Error -> Result.retry()
        }
    }

    companion object {
        private const val PERIODIC_WORK_NAME = "ew_widget_periodic_refresh"
        private const val IMMEDIATE_WORK_NAME = "ew_widget_immediate_refresh"

        fun schedulePeriodic(context: Context) {
            val constraints = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
            val req = PeriodicWorkRequestBuilder<WidgetRefreshWorker>(15, TimeUnit.MINUTES)
                .setConstraints(constraints)
                .build()
            WorkManager.getInstance(context.applicationContext)
                .enqueueUniquePeriodicWork(PERIODIC_WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, req)
        }

        fun enqueueImmediate(context: Context) {
            val constraints = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
            val req = OneTimeWorkRequestBuilder<WidgetRefreshWorker>().setConstraints(constraints).build()
            WorkManager.getInstance(context.applicationContext)
                .enqueueUniqueWork(IMMEDIATE_WORK_NAME, ExistingWorkPolicy.REPLACE, req)
        }
    }
}
