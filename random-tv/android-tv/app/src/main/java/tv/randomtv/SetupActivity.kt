package tv.randomtv

import android.app.Activity
import android.os.Bundle
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import java.util.concurrent.Executors

/** Asks for the server address and credentials, and saves them once a login succeeds. */
class SetupActivity : Activity() {
    private val io = Executors.newSingleThreadExecutor()

    private lateinit var prefs: Prefs
    private lateinit var server: EditText
    private lateinit var username: EditText
    private lateinit var password: EditText
    private lateinit var connect: Button
    private lateinit var message: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_setup)
        prefs = Prefs(this)

        server = findViewById(R.id.server)
        username = findViewById(R.id.username)
        password = findViewById(R.id.password)
        connect = findViewById(R.id.connect)
        message = findViewById(R.id.message)

        server.setText(prefs.serverUrl)
        username.setText(prefs.username)
        password.setText(prefs.password)

        connect.setOnClickListener { submit() }
        password.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_DONE) submit()
            false
        }
    }

    override fun onDestroy() {
        io.shutdownNow()
        super.onDestroy()
    }

    private fun submit() {
        val url = normalizeUrl(server.text.toString())
        val user = username.text.toString().trim()
        val pass = password.text.toString()
        if (url.isEmpty() || user.isEmpty() || pass.isEmpty()) {
            message.setText(R.string.setup_missing)
            return
        }

        connect.isEnabled = false
        message.setText(R.string.setup_connecting)
        io.execute {
            val result = runCatching { ApiClient.login(url, user, pass) }
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                connect.isEnabled = true
                result.onSuccess { token ->
                    prefs.serverUrl = url
                    prefs.username = user
                    prefs.password = pass
                    prefs.token = token
                    finish()
                }.onFailure { e ->
                    message.text = when {
                        e is ApiException && e.status == 401 -> getString(R.string.bad_login)
                        e is ApiException -> e.message
                        else -> getString(R.string.no_connection, url)
                    }
                }
            }
        }
    }

    private fun normalizeUrl(input: String): String {
        val trimmed = input.trim().trimEnd('/')
        if (trimmed.isEmpty()) return ""
        return if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) trimmed else "http://$trimmed"
    }
}
