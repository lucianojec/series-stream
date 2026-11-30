package tv.randomtv

/** Authenticated calls with the saved credentials. Blocking: never call from the main thread. */
class Session(private val prefs: Prefs) {
    fun channels(): List<Channel> = authenticated { base, token -> ApiClient.channels(base, token) }

    fun channelNow(channelId: Int): ChannelNow =
        authenticated { base, token -> ApiClient.channelNow(base, token, channelId) }

    private fun <T> authenticated(call: (base: String, token: String) -> T): T {
        val base = prefs.serverUrl
        val token = prefs.token ?: login()
        return try {
            call(base, token)
        } catch (e: ApiException) {
            if (e.status != 401) throw e
            // Token expired: log in again with the saved credentials.
            call(base, login())
        }
    }

    private fun login(): String =
        ApiClient.login(prefs.serverUrl, prefs.username, prefs.password).also { prefs.token = it }
}
