/* global require, module */
// MainActivity only. Keep MwaActivity's independent session and lock policy.
const { withMainActivity } = require('expo/config-plugins');

const guard = `
  private val returnTimer = android.os.Handler(android.os.Looper.getMainLooper())
  private var returnDeadline = 0L
  private val expireReturn = Runnable {
    if (returnDeadline != 0L) signalWalletLock("timeout")
  }
  private val screenOff = object : android.content.BroadcastReceiver() {
    override fun onReceive(context: android.content.Context, intent: android.content.Intent) {
      if (intent.action == android.content.Intent.ACTION_SCREEN_OFF) signalWalletLock("screen")
    }
  }

  private fun signalWalletLock(reason: String) {
    val host = (application as com.facebook.react.ReactApplication).reactHost
    val context = host?.currentReactContext ?: return
    if (context.hasActiveReactInstance()) context.emitDeviceEvent("salmonAndroidLock", reason)
  }

  private fun deviceLocked(): Boolean {
    val power = getSystemService(android.os.PowerManager::class.java)
    val guard = getSystemService(android.app.KeyguardManager::class.java)
    return power?.isInteractive != true || guard?.isDeviceLocked != false
  }

  private fun watchScreen() {
    val filter = android.content.IntentFilter(android.content.Intent.ACTION_SCREEN_OFF)
    if (android.os.Build.VERSION.SDK_INT >= 33) {
      setRecentsScreenshotEnabled(false)
      registerReceiver(screenOff, filter, android.content.Context.RECEIVER_NOT_EXPORTED)
    } else {
      registerReceiver(screenOff, filter)
    }
  }

  override fun onPause() {
    if (returnDeadline == 0L) {
      returnDeadline = android.os.SystemClock.elapsedRealtime() + 15_000L
      returnTimer.postDelayed(expireReturn, 15_000L)
    }
    if (deviceLocked()) signalWalletLock("screen")
    super.onPause()
  }

  override fun onResume() {
    returnTimer.removeCallbacks(expireReturn)
    // Check before React Native announces 'active'. Deep sleep can delay both timers.
    if (deviceLocked()) {
      signalWalletLock("screen")
    } else if (returnDeadline != 0L && android.os.SystemClock.elapsedRealtime() >= returnDeadline) {
      signalWalletLock("timeout")
    }
    returnDeadline = 0L
    super.onResume()
  }

  override fun onDestroy() {
    returnTimer.removeCallbacks(expireReturn)
    unregisterReceiver(screenOff)
    signalWalletLock("destroy")
    super.onDestroy()
  }
`;

module.exports = (config) =>
  withMainActivity(config, (mod) => {
    const source = mod.modResults.contents;
    const start = 'class MainActivity : ReactActivity() {';
    const created = 'super.onCreate(null)';
    if (
      mod.modResults.language !== 'kt' ||
      source.split(start).length !== 2 ||
      source.split(created).length !== 2 ||
      /override fun on(Pause|Resume|Destroy)\(/.test(source)
    ) {
      throw new Error('Review MainActivity lifecycle before applying wallet return protection');
    }
    mod.modResults.contents = source
      .replace(start, start + guard)
      .replace(created, created + '\n    watchScreen()');
    return mod;
  });
