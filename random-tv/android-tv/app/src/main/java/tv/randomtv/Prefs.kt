package tv.randomtv

import android.content.Context

/** Server address and credentials, kept in the app's private storage. */
class Prefs(context: Context) {
    private val prefs = context.getSharedPreferences("randomtv", Context.MODE_PRIVATE)

    var serverUrl: String
        get() = prefs.getString("server_url", "") ?: ""
        set(value) = prefs.edit().putString("server_url", value).apply()

    var username: String
        get() = prefs.getString("username", "") ?: ""
        set(value) = prefs.edit().putString("username", value).apply()

    // Kept so the app can log in again by itself when the JWT expires.
    var password: String
        get() = prefs.getString("password", "") ?: ""
        set(value) = prefs.edit().putString("password", value).apply()

    var token: String?
        get() = prefs.getString("token", null)
        set(value) = prefs.edit().putString("token", value).apply()

    val isConfigured: Boolean
        get() = serverUrl.isNotEmpty() && username.isNotEmpty() && password.isNotEmpty()
}
