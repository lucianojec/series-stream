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
import android.widget.Button
import android.widget.TextView
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import java.util.concurrent.Executors
import kotlin.math.abs

/**
 * One channel, chosen in [ChannelsActivity]: opens whatever is on air at the right offset
 * and follows the server's schedule of that channel from there.
 */
class PlayerActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private val io = Executors.newSingleThreadExecutor()

    private lateinit var prefs: Prefs
    private lateinit var api: Session
    private lateinit var playerView: PlayerView
    private lateinit var info: View
    private lateinit var infoLabel: TextView
    private lateinit var status: TextView
    private lateinit var errorPanel: View
    private lateinit var errorMessage: TextView
    private lateinit var retry: Button

    private var channelId = NO_CHANNEL
    private var player: ExoPlayer? = null
    private var current: ChannelNow? = null
    // Position the channel is at, relative to SystemClock.elapsedRealtime().
    private var positionBaseMs = 0L
    // Airing that just finished playing; the server may still report it for a moment.
    private var endedKey: String? = null
    private var endedChecks = 0
    // Consecutive failures; past the limit the user decides what to do.
    private var connectionFailures = 0
    private var playbackFailures = 0
    // Bumped on every stop (or error panel) so results of older requests are dropped.
    private var session = 0

    private val syncTick = Runnable { sync() }
    private val hideInfo = Runnable { info.visibility = View.GONE }
    private val playbackIsStable = Runnable { playbackFailures = 0 }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContentView(R.layout.activity_player)
        prefs = Prefs(this)
        api = Session(prefs)
        channelId = intent.getIntExtra(EXTRA_CHANNEL_ID, NO_CHANNEL)
        playerView = findViewById(R.id.player_view)
        info = findViewById(R.id.info)
        infoLabel = findViewById(R.id.info_label)
        status = findViewById(R.id.status)
        errorPanel = findViewById(R.id.error_panel)
        errorMessage = findViewById(R.id.error_message)
        retry = findViewById(R.id.error_retry)
        retry.setOnClickListener { retry() }
        findViewById<Button>(R.id.error_back).setOnClickListener { finish() }
    }

    override fun onStart() {
        super.onStart()
        if (!prefs.isConfigured || channelId == NO_CHANNEL) {
            finish()
            return
        }

        player = ExoPlayer.Builder(this).build().also {
            it.addListener(playerListener)
            playerView.player = it
        }
        retry()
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
        // Opening the app again always goes through the channel selection.
        finish()
    }

    override fun onDestroy() {
        io.shutdownNow()
        super.onDestroy()
    }

    /** Starts over from the live position, forgetting previous failures. */
    private fun retry() {
        errorPanel.visibility = View.GONE
        connectionFailures = 0
        playbackFailures = 0
        current = null
        endedKey = null
        showStatus(getString(R.string.loading))
        sync()
    }

    /** Asks the server what is on air and brings the player in line with it. */
    private fun sync() {
        main.removeCallbacks(syncTick)
        val mySession = session
        io.execute {
            val result = runCatching { api.channelNow(channelId) }
            val fetchedAt = SystemClock.elapsedRealtime()
            main.post {
                if (mySession != session) return@post
                result.onSuccess { onProgram(it, fetchedAt) }.onFailure { onSyncError(it) }
            }
        }
    }

    private fun scheduleSync(delayMs: Long) {
        main.removeCallbacks(syncTick)
        main.postDelayed(syncTick, delayMs)
    }

    private fun onProgram(program: ChannelNow, fetchedAt: Long) {
        val player = player ?: return
        val offsetMs = program.offsetSeconds * 1000
        connectionFailures = 0

        if (program.key == endedKey) {
            // The file ended a little before its slot in the schedule; wait for the next one.
            endedChecks++
            scheduleSync(if (endedChecks <= ENDED_FAST_CHECKS) ENDED_RETRY_MS else ENDED_SLOW_RETRY_MS)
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
        scheduleSync(POLL_MS)
    }

    private fun onSyncError(error: Throwable) {
        if (error is ApiException && error.status < 500) {
            // The server answered: the channel was disabled, removed or has nothing to play.
            showError(
                if (error.status == 401) {
                    getString(R.string.bad_login) + "\n\n" + getString(R.string.settings_hint_menu)
                } else {
                    error.message ?: "HTTP ${error.status}"
                }
            )
            return
        }
        if (player?.isPlaying == true) {
            // A temporary failure does not interrupt what is already playing.
            scheduleSync(POLL_MS)
            return
        }
        connectionFailures++
        val text = if (error is ApiException) {
            error.message ?: "HTTP ${error.status}"
        } else {
            getString(R.string.no_connection, prefs.serverUrl)
        }
        if (connectionFailures > MAX_CONNECTION_FAILURES) {
            showError(text)
        } else {
            showStatus(text)
            scheduleSync(ERROR_RETRY_MS)
        }
    }

    private fun play(program: ChannelNow) {
        val player = player ?: return
        current = program
        endedKey = null
        endedChecks = 0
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
                    if (current == null) return
                    endedKey = current?.key
                    showStatus(getString(R.string.waiting_next))
                    sync()
                }
            }
        }

        override fun onIsPlayingChanged(isPlaying: Boolean) {
            main.removeCallbacks(playbackIsStable)
            if (isPlaying) main.postDelayed(playbackIsStable, STABLE_MS)
        }

        override fun onPlayerError(error: PlaybackException) {
            val label = current?.label.orEmpty()
            main.removeCallbacks(playbackIsStable)
            playbackFailures++
            if (playbackFailures > 1) {
                // The schedule was already refreshed once: let the user decide.
                showError(getString(R.string.playback_error) + "\n" + label + "\n" + error.errorCodeName)
                return
            }
            // Forget the program so the next sync loads it again from the live position. If the
            // file is gone, the server notices it on that request and moves the channel on.
            current = null
            showStatus(getString(R.string.loading))
            scheduleSync(PLAYBACK_RETRY_MS)
        }
    }

    private fun showStatus(text: String) {
        status.text = text
        status.visibility = View.VISIBLE
    }

    /** Stops everything and waits for the user to choose between retrying and leaving. */
    private fun showError(text: String) {
        session++
        main.removeCallbacksAndMessages(null)
        current = null
        player?.stop()
        player?.clearMediaItems()
        info.visibility = View.GONE
        status.visibility = View.GONE
        errorMessage.text = text
        errorPanel.visibility = View.VISIBLE
        retry.requestFocus()
    }

    private val isErrorShown: Boolean get() = errorPanel.visibility == View.VISIBLE

    private fun showInfo() {
        if (current == null) return
        info.visibility = View.VISIBLE
        main.removeCallbacks(hideInfo)
        main.postDelayed(hideInfo, INFO_MS)
    }

    private fun openSetup() {
        startActivity(Intent(this, SetupActivity::class.java))
    }

    // OK shows what is on air; holding OK (or MENU) opens the settings. On the error panel,
    // OK belongs to the focused button.
    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        if (isOkKey(keyCode) && !isErrorShown) {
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
        if (isOkKey(keyCode) && !isErrorShown) {
            openSetup()
            return true
        }
        return super.onKeyLongPress(keyCode, event)
    }

    override fun onKeyUp(keyCode: Int, event: KeyEvent): Boolean {
        if (isOkKey(keyCode) && !isErrorShown) {
            if (event.isTracking && !event.isCanceled) showInfo()
            return true
        }
        return super.onKeyUp(keyCode, event)
    }

    private fun isOkKey(keyCode: Int): Boolean =
        keyCode == KeyEvent.KEYCODE_DPAD_CENTER ||
            keyCode == KeyEvent.KEYCODE_ENTER ||
            keyCode == KeyEvent.KEYCODE_NUMPAD_ENTER

    companion object {
        const val EXTRA_CHANNEL_ID = "tv.randomtv.CHANNEL_ID"

        private const val NO_CHANNEL = -1
        private const val POLL_MS = 30_000L
        private const val ERROR_RETRY_MS = 5_000L
        private const val MAX_CONNECTION_FAILURES = 3
        private const val PLAYBACK_RETRY_MS = 1_000L
        private const val STABLE_MS = 30_000L
        private const val ENDED_RETRY_MS = 2_000L
        private const val ENDED_FAST_CHECKS = 5
        private const val ENDED_SLOW_RETRY_MS = 10_000L
        private const val MAX_DRIFT_MS = 15_000L
        private const val INFO_MS = 6_000L
    }
}
