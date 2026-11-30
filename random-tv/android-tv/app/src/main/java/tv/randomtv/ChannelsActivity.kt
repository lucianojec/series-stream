package tv.randomtv

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.KeyEvent
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import java.util.concurrent.Executors

/**
 * Home of the app: the user picks what to watch. Nothing plays before that, not even
 * the channel watched last.
 */
class ChannelsActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private val io = Executors.newSingleThreadExecutor()

    private lateinit var prefs: Prefs
    private lateinit var api: Session
    private lateinit var list: LinearLayout
    private lateinit var scroll: View
    private lateinit var messagePanel: View
    private lateinit var message: TextView
    private lateinit var retry: Button

    private var channels: List<Channel> = emptyList()
    // Card that gets the focus back when the user returns from the player.
    private var focusedChannel = NO_CHANNEL
    private var setupShown = false
    // Bumped on every stop so results of older requests are dropped.
    private var generation = 0

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_channels)
        prefs = Prefs(this)
        api = Session(prefs)
        list = findViewById(R.id.channel_list)
        scroll = findViewById(R.id.channel_scroll)
        messagePanel = findViewById(R.id.message_panel)
        message = findViewById(R.id.message)
        retry = findViewById(R.id.retry)
        retry.setOnClickListener { load() }
        findViewById<Button>(R.id.refresh).setOnClickListener { load() }
        findViewById<Button>(R.id.settings).setOnClickListener { openSetup() }
        setupShown = savedInstanceState?.getBoolean(STATE_SETUP_SHOWN) ?: false
        focusedChannel = savedInstanceState?.getInt(STATE_FOCUSED) ?: NO_CHANNEL
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean(STATE_SETUP_SHOWN, setupShown)
        outState.putInt(STATE_FOCUSED, focusedChannel)
    }

    override fun onStart() {
        super.onStart()
        if (!prefs.isConfigured) {
            // Coming back from setup without a configuration means the user gave up.
            if (setupShown) finish() else openSetup()
            return
        }
        setupShown = false
        load()
    }

    override fun onStop() {
        generation++
        main.removeCallbacksAndMessages(null)
        super.onStop()
    }

    override fun onDestroy() {
        io.shutdownNow()
        super.onDestroy()
    }

    private fun load() {
        val mine = ++generation
        // A list already on screen stays there (and keeps the focus) while it refreshes.
        if (scroll.visibility != View.VISIBLE) showMessage(getString(R.string.channels_loading), false)
        io.execute {
            val result = runCatching { api.channels() }
            main.post {
                if (mine != generation) return@post
                result.onSuccess { show(it) }.onFailure { showError(it) }
            }
        }
    }

    private fun show(loaded: List<Channel>) {
        if (loaded.isEmpty()) {
            channels = loaded
            showMessage(getString(R.string.channels_empty), true)
            return
        }
        val alreadyVisible = scroll.visibility == View.VISIBLE
        if (!alreadyVisible || loaded != channels) {
            // Only take the focus if it was on a card that is about to be replaced.
            val takeFocus = !alreadyVisible || list.hasFocus() || currentFocus == null
            channels = loaded
            messagePanel.visibility = View.GONE
            scroll.visibility = View.VISIBLE
            buildCards()
            if (takeFocus) focusCard()
        }
    }

    private fun showError(error: Throwable) {
        val text = when {
            error is ApiException && error.status == 401 -> getString(R.string.bad_login)
            error is ApiException && error.status == 404 -> getString(R.string.server_outdated)
            error is ApiException -> error.message ?: "HTTP ${error.status}"
            else -> getString(R.string.no_connection, prefs.serverUrl)
        }
        showMessage(text, true)
    }

    private fun showMessage(text: String, canRetry: Boolean) {
        scroll.visibility = View.GONE
        messagePanel.visibility = View.VISIBLE
        message.text = text
        retry.visibility = if (canRetry) View.VISIBLE else View.GONE
        if (canRetry) retry.requestFocus()
    }

    private fun buildCards() {
        list.removeAllViews()
        val inflater = LayoutInflater.from(this)
        channels.chunked(COLUMNS).forEach { group ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                clipChildren = false
                clipToPadding = false
            }
            group.forEach { row.addView(card(inflater, row, it)) }
            // Empty cells keep the width of the last row's cards.
            repeat(COLUMNS - group.size) {
                row.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))
            }
            list.addView(row)
        }
    }

    private fun card(inflater: LayoutInflater, parent: ViewGroup, channel: Channel): View {
        val view = inflater.inflate(R.layout.item_channel, parent, false)
        val count = resources.getQuantityString(
            if (channel.isDocumentary) R.plurals.video_count else R.plurals.episode_count,
            channel.episodeCount,
            channel.episodeCount,
        )
        val type = getString(
            if (channel.isDocumentary) R.string.type_documentary else R.string.type_series
        )
        view.findViewById<TextView>(R.id.channel_type).text = type
        view.findViewById<TextView>(R.id.channel_name).text = channel.name
        view.findViewById<TextView>(R.id.channel_count).text = count
        view.findViewById<TextView>(R.id.channel_now).text =
            getString(R.string.channel_now, channel.currentLabel)
        view.contentDescription = "${channel.name}, $type, $count"
        view.tag = channel.id
        view.setOnFocusChangeListener { card, hasFocus ->
            val scale = if (hasFocus) FOCUS_SCALE else 1f
            card.animate().scaleX(scale).scaleY(scale).setDuration(FOCUS_MS).start()
            if (hasFocus) focusedChannel = channel.id
        }
        view.setOnClickListener { openChannel(channel) }
        return view
    }

    private fun focusCard() {
        val target = list.findViewWithTag<View>(focusedChannel)
            ?: list.findViewWithTag<View>(channels.first().id)
        target?.requestFocus()
    }

    private fun openChannel(channel: Channel) {
        focusedChannel = channel.id
        startActivity(
            Intent(this, PlayerActivity::class.java)
                .putExtra(PlayerActivity.EXTRA_CHANNEL_ID, channel.id)
        )
    }

    private fun openSetup() {
        setupShown = true
        startActivity(Intent(this, SetupActivity::class.java))
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        if (keyCode == KeyEvent.KEYCODE_MENU) {
            openSetup()
            return true
        }
        return super.onKeyDown(keyCode, event)
    }

    private companion object {
        const val NO_CHANNEL = -1
        const val COLUMNS = 3
        const val FOCUS_SCALE = 1.06f
        const val FOCUS_MS = 120L
        const val STATE_SETUP_SHOWN = "setup_shown"
        const val STATE_FOCUSED = "focused_channel"
    }
}
