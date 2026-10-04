package tv.randomtv

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.widget.TextView
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import java.util.concurrent.Executors
import kotlin.math.abs

/**
 * The channel itself: opens straight into whatever is on air, at the right offset,
 * and follows the server's schedule from there.
 */
class PlayerActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private val io = Executors.newSingleThreadExecutor()

    private lateinit var prefs: Prefs
    private lateinit var playerView: PlayerView
    private lateinit var info: View
    private lateinit var infoLabel: TextView
    private lateinit var status: TextView

    private var player: ExoPlayer? = null
    private var current: ChannelNow? = null
    // Position the channel is at, relative to SystemClock.elapsedRealtime().
    private var positionBaseMs = 0L
    // Airing that just finished playing; the server may still report it for a moment.
    private var endedKey: String? = null
    private var setupShown = false
    // Bumped on every stop so results of older requests are dropped.
    private var session = 0

    private val syncTick = Runnable { sync() }
    private val hideInfo = Runnable { info.visibility = View.GONE }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContentView(R.layout.activity_player)
        prefs = Prefs(this)
        playerView = findViewById(R.id.player_view)
        info = findViewById(R.id.info)
        infoLabel = findViewById(R.id.info_label)
        status = findViewById(R.id.status)
    }

    override fun onStart() {
        super.onStart()
        if (!prefs.isConfigured) {
            // Coming back from setup without a configuration means the user gave up.
            if (setupShown) finish() else openSetup()
            return
        }

        player = ExoPlayer.Builder(this).build().also {
            it.addListener(playerListener)
            playerView.player = it
        }
        showStatus(getString(R.string.loading))
        sync()
    }

    override fun onStop() {
        session++
        main.removeCallbacksAndMessages(null)
        info.visibility = View.GONE
        playerView.player = null
        player?.release()
        player = null
        current = null
        endedKey = null
        super.onStop()
    }

    override fun onDestroy() {
        io.shutdownNow()
        super.onDestroy()
    }

    /** Asks the server what is on air and brings the player in line with it. */
    private fun sync() {
        main.removeCallbacks(syncTick)
        val mySession = session
        io.execute {
            val result = runCatching { fetchNow() }
            val fetchedAt = SystemClock.elapsedRealtime()
            main.post {
                if (mySession != session) return@post
                result.onSuccess { onProgram(it, fetchedAt) }.onFailure { onSyncError(it) }
            }
        }
    }

    private fun fetchNow(): ChannelNow {
        val base = prefs.serverUrl
        val token = prefs.token ?: login()
        return try {
            ApiClient.channelNow(base, token)
        } catch (e: ApiException) {
            if (e.status != 401) throw e
            // Token expired: log in again with the saved credentials.
            ApiClient.channelNow(base, login())
        }
    }

    private fun login(): String =
        ApiClient.login(prefs.serverUrl, prefs.username, prefs.password).also { prefs.token = it }

    private fun onProgram(program: ChannelNow, fetchedAt: Long) {
        val player = player ?: return
        val offsetMs = program.offsetSeconds * 1000

        if (program.key == endedKey) {
            // The file ended a little before its slot in the schedule; wait for the next one.
            main.postDelayed(syncTick, ENDED_RETRY_MS)
            return
        }

        positionBaseMs = offsetMs - fetchedAt
        if (program.key != current?.key) {
            play(program)
        } else if (player.playbackState == Player.STATE_READY) {
            // Same program: pull the player back if it fell behind (or ran ahead of) the channel.
            val expected = expectedPositionMs()
            if (abs(player.currentPosition - expected) > MAX_DRIFT_MS) player.seekTo(expected)
        }
        main.postDelayed(syncTick, POLL_MS)
    }

    private fun onSyncError(error: Throwable) {
        val playing = player?.isPlaying == true
        if (!playing) {
            showStatus(
                when {
                    error is ApiException && error.status == 401 -> getString(R.string.bad_login)
                    error is ApiException -> error.message ?: "HTTP ${error.status}"
                    else -> getString(R.string.no_connection, prefs.serverUrl)
                } + "\n\n" + getString(R.string.settings_hint)
            )
        }
        main.postDelayed(syncTick, if (playing) POLL_MS else ERROR_RETRY_MS)
    }

    private fun play(program: ChannelNow) {
        val player = player ?: return
        current = program
        endedKey = null
        player.setMediaItem(MediaItem.fromUri(mediaUri(program.videoUrl)), expectedPositionMs())
        player.prepare()
        player.playWhenReady = true
        infoLabel.text = program.label
        showInfo()
    }

    private fun expectedPositionMs(): Long = maxOf(0, positionBaseMs + SystemClock.elapsedRealtime())

    private fun mediaUri(videoUrl: String): Uri {
        if (videoUrl.startsWith("http://") || videoUrl.startsWith("https://")) return Uri.parse(videoUrl)
        // The API returns the raw file path; escape spaces and the like.
        return Uri.parse(prefs.serverUrl + Uri.encode(videoUrl, "/"))
    }

    private val playerListener = object : Player.Listener {
        override fun onPlaybackStateChanged(playbackState: Int) {
            when (playbackState) {
                Player.STATE_READY -> status.visibility = View.GONE
                Player.STATE_ENDED -> {
                    endedKey = current?.key
                    sync()
                }
            }
        }

        override fun onPlayerError(error: PlaybackException) {
            showStatus(getString(R.string.playback_error) + "\n" + (current?.label ?: "") + "\n" + error.errorCodeName)
            // Forget the program so the next sync loads it again from the live position.
            current = null
            main.removeCallbacks(syncTick)
            main.postDelayed(syncTick, ERROR_RETRY_MS)
        }
    }

    private fun showStatus(text: String) {
        status.text = text
        status.visibility = View.VISIBLE
    }

    private fun showInfo() {
        if (current == null) return
        info.visibility = View.VISIBLE
        main.removeCallbacks(hideInfo)
        main.postDelayed(hideInfo, INFO_MS)
    }

    private fun openSetup() {
        setupShown = true
        startActivity(Intent(this, SetupActivity::class.java))
    }

    // OK shows what is on air; holding OK (or MENU) opens the settings.
    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        if (isOkKey(keyCode)) {
            event.startTracking()
            return true
        }
        if (keyCode == KeyEvent.KEYCODE_MENU) {
            openSetup()
            return true
        }
        return super.onKeyDown(keyCode, event)
    }

    override fun onKeyLongPress(keyCode: Int, event: KeyEvent): Boolean {
        if (isOkKey(keyCode)) {
            openSetup()
            return true
        }
        return super.onKeyLongPress(keyCode, event)
    }

    override fun onKeyUp(keyCode: Int, event: KeyEvent): Boolean {
        if (isOkKey(keyCode)) {
            if (event.isTracking && !event.isCanceled) showInfo()
            return true
        }
        return super.onKeyUp(keyCode, event)
    }

    private fun isOkKey(keyCode: Int): Boolean =
        keyCode == KeyEvent.KEYCODE_DPAD_CENTER ||
            keyCode == KeyEvent.KEYCODE_ENTER ||
            keyCode == KeyEvent.KEYCODE_NUMPAD_ENTER

    private companion object {
        const val POLL_MS = 30_000L
        const val ERROR_RETRY_MS = 5_000L
        const val ENDED_RETRY_MS = 2_000L
        const val MAX_DRIFT_MS = 15_000L
        const val INFO_MS = 6_000L
    }
}
