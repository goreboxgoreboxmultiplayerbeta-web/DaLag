#!/usr/bin/env python3
"""Apply DaLag UI and live settings to upstream GPL-3.0 App Throttler."""
from pathlib import Path
import sys
root = Path(sys.argv[1])
base = root / 'app/src/main/kotlin/com/rangandale/appthrottler'

def edit(path, replacements):
    s = path.read_text(encoding='utf-8')
    for old, new in replacements:
        if s.count(old) != 1:
            raise SystemExit(f'Upstream changed: {path}: expected one occurrence of {old!r}, found {s.count(old)}')
        s = s.replace(old, new, 1)
    path.write_text(s, encoding='utf-8')

# Keep the existing forwarding engine; only replace its session-wide shaping policy.
edit(base/'vpn/throttle/Shaper.kt', [
    ('private val defaultShaper = Shaper(default)', '@Volatile private var defaultShaper = Shaper(default)\n\n    fun updateDefault(params: ThrottleParams) {\n        defaultShaper = Shaper(params)\n    }'),
])
# A dedicated live update path is valid only when routing and rules have not changed.
edit(base/'vpn/ThrottleVpnService.kt', [
    ('        // Replace any tunnel that is already up (re-applying changed settings).', '''        val previous = _activeConfig.value
        val currentShapers = shapers
        if (previous != null && currentShapers != null && packetProcessor != null &&
            previous.copy(
                downloadSpeedKbps = config.downloadSpeedKbps,
                uploadSpeedKbps = config.uploadSpeedKbps,
                latencyMs = config.latencyMs,
                jitterMs = config.jitterMs,
                packetLossPercent = config.packetLossPercent,
            ) == config
        ) {
            currentShapers.updateDefault(config.params)
            activeProfileName = intent.getStringExtra(EXTRA_PROFILE_NAME).orEmpty()
            _activeConfig.value = config
            updateNotification()
            return Service.START_NOT_STICKY
        }
        // Routing or policy changed: rebuild the tunnel only when necessary.'''),
])
# Throttle UI edits to one update after 120 ms of inactivity; do not restart routing.
edit(base/'presentation/viewmodel/VpnControlViewModel.kt', [
    ('private var startWatchdog: Job? = null', 'private var startWatchdog: Job? = null\n    private var liveEditJob: Job? = null'),
    ('fun stopVpn() {', 'fun stopVpn() {\n        liveEditJob?.cancel()'),
    ('updateState { it.copy(currentConfig = transform(it.currentConfig), profileName = "") }', '''updateState { it.copy(currentConfig = transform(it.currentConfig), profileName = "") }
        scheduleLiveEdit()'''),
    ('    private inline fun updateState(', '''    private fun scheduleLiveEdit() {
        liveEditJob?.cancel()
        if (!uiState.value.isVpnRunning) return
        liveEditJob = viewModelScope.launch {
            kotlinx.coroutines.delay(120)
            val state = uiState.value
            val active = state.activeConfig ?: return@launch
            val edited = state.currentConfig
            // Do not change allowed apps or firewall rules while moving sliders.
            val next = active.copy(
                latencyMs = edited.latencyMs,
                packetLossPercent = edited.packetLossPercent,
                downloadSpeedKbps = edited.downloadSpeedKbps,
                uploadSpeedKbps = edited.uploadSpeedKbps,
                jitterMs = edited.jitterMs,
            )
            if (next != active) controller.start(next)
        }
    }

    private inline fun updateState('''),
])
# Main screen: keep app selection, remove the old power control from its call site,
# add live controls and explicit start/stop buttons.
edit(base/'presentation/ui/screens/HomeScreen.kt', [
    ('import androidx.compose.material3.Surface', 'import androidx.compose.material3.Surface\nimport androidx.compose.material3.Slider\nimport kotlin.math.roundToInt'),
    ('text = "App Throttler"', 'text = "DaLag"'),
    ('''        PowerButton(
            running = running,
            onClick = { if (running) viewModel.stopVpn() else onStartVpn() },
        )''', '''        Text(
            text = "Тестирование сетевых условий",
            style = MaterialTheme.typography.titleMedium,
        )
        OutlinedButton(onClick = onChooseApps, modifier = Modifier.fillMaxWidth()) {
            Text("Выбрать приложения (${uiState.currentConfig.selectedApps.size})")
        }
        Text("Добавленная задержка: +${uiState.currentConfig.latencyMs} мс")
        Slider(
            value = uiState.currentConfig.latencyMs.toFloat().coerceIn(0f, 2000f),
            onValueChange = { viewModel.updateLatency(it.roundToInt()) },
            valueRange = 0f..2000f,
            modifier = Modifier.fillMaxWidth(),
        )
        Text("Потеря пакетов: ${uiState.currentConfig.packetLossPercent.roundToInt()}%")
        Slider(
            value = uiState.currentConfig.packetLossPercent.coerceIn(0f, 100f),
            onValueChange = { viewModel.updatePacketLoss(it.roundToInt().toFloat()) },
            valueRange = 0f..100f,
            modifier = Modifier.fillMaxWidth(),
        )
        Text("Настройки применяются автоматически; выбор приложений — до запуска.",
            style = MaterialTheme.typography.bodySmall)
        Button(onClick = onStartVpn, enabled = !running && uiState.currentConfig.selectedApps.isNotEmpty(),
            modifier = Modifier.fillMaxWidth()) { Text("Начать манипуляции") }
        OutlinedButton(onClick = viewModel::stopVpn, enabled = running,
            modifier = Modifier.fillMaxWidth()) { Text("Остановить лаги") }'''),
    ('running -> "Throttling ${appCount(shownConfig.selectedApps.size)}"', 'running -> "Активно: ${shownConfig.selectedApps.size} прил."'),
    ('"Choose the apps to throttle, then press Start"', '"Сначала выбери приложение"'),
    ('else -> "Stopped"', 'else -> "Лаги выключены"'),
])
edit(base/'presentation/ui/screens/SettingsScreen.kt', [
    ('private const val MAX_PACKET_LOSS_PERCENT = 30f', 'private const val MAX_PACKET_LOSS_PERCENT = 100f'),
    ('label = "Latency"', 'label = "Задержка"'),
    ('label = "Packet loss"', 'label = "Потеря пакетов"'),
    ('"Start throttling"', '"Начать манипуляции"'),
])
edit(root/'app/src/main/res/values/strings.xml', [
    ('<string name="app_name">App Throttler</string>', '<string name="app_name">DaLag</string>'),
    ('<string name="notification_stop">Stop</string>', '<string name="notification_stop">Остановить лаги</string>'),
    ('<string name="notification_title">App Throttler is running</string>', '<string name="notification_title">DaLag: симуляция включена</string>'),
])
edit(root/'app/build.gradle.kts', [
    ('applicationId = "com.rangandale.appthrottler"', 'applicationId = "dev.dalag.nettest"'),
])
# Retain upstream authorship and license, document modifications.
(root/'DALAG-MODIFICATIONS.md').write_text('''# DaLag\nDerived from RAN-GAN/app-throttler under GPL-3.0.\nModifications: Russian main controls, separate application ID, live session parameter updates without VPN rebuild, and GitHub Actions packaging.\nThe original license and copyright notices remain in effect.\n''', encoding='utf-8')
print('DaLag modifications applied.')
